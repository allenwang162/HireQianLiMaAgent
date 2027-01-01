"""APP-032. Only recognized, unambiguous questions enter chat or answer memory."""
import re
from uuid import uuid4

from fastapi import HTTPException

from backend import workday
from backend.job_browser import Stop
from backend.schemas import ReviewInput

# Literal questions prevent a changed qualifier or polarity from inheriting an answer.
REUSABLE = {
    "Are you willing to travel?", "Are you willing to relocate?",
    "Are you willing to work overtime?", "Are you willing to travel up to 20%?",
}
ONCE = {
    "Are you willing to undergo a background check?",
    "Are you willing to undergo a criminal record check?",
    "Are you willing to undergo a drug screening?",
    "Are you willing to undergo a medical exam?",
    "Are you willing to undergo random drug testing if employed?",
    "Are you currently authorized to work in the United States?",
    "Will you now or in the future require sponsorship?",
    "Do you have a non-compete agreement?",
}
OPTIONS = ("Yes", "No")


async def controls(page):
    """Only empty native binary selects and radio groups with exact labels."""
    found = {}
    # Only a bounded percentage can vary. Never inherit a general travel answer.
    percentages = await page.evaluate(r"""()=> {
      const values = new Set();
      for(const e of document.querySelectorAll('label,legend,[aria-label]')){
        if(!e.getClientRects().length) continue;
        const text=e.getAttribute('aria-label') || [...e.childNodes].filter(
          n=>n.nodeType===3).map(n=>n.textContent).join(' ');
        const m=text.trim().match(/^Are you willing to travel up to ([1-9]\d?|100)%\?\s*\*?$/i);
        if(m) values.add(Number(m[1]));
      }
      return [...values].slice(0,4);
    }""")
    travel = {f"Are you willing to travel up to {n}%?" for n in percentages}
    for label in sorted(REUSABLE | ONCE | travel):
        pattern = re.compile(r"^" + re.escape(label) + r"\s*\*?$", re.I)
        select = page.get_by_role("combobox", name=pattern)
        groups = page.get_by_role("group", name=pattern).or_(page.get_by_role("radiogroup", name=pattern))
        if await select.count() + await groups.count() != 1:
            continue
        if await select.count():
            if await select.evaluate("""e=>e.tagName==='SELECT'&&!e.multiple&&!e.disabled&&!e.value&&
                [...e.options].filter(o=>o.value&&!o.disabled).map(o=>o.label.trim()).sort().join('|')==='No|Yes'"""):
                found[label] = ("select", await select.element_handle(timeout=1200))
        else:
            group = await groups.element_handle(timeout=1200)
            radios = [groups.get_by_role("radio", name=name, exact=True) for name in OPTIONS]
            if (await groups.get_by_role("radio").count() == 2 and
                    all([await r.count() == 1 and await r.is_enabled() and not await r.is_checked()
                         and await r.evaluate("e=>e.tagName==='INPUT'&&e.type==='radio'") for r in radios])):
                found[label] = ("radio", group)
    return found


async def fill(page, f, label, expected, value):
    from backend.workday_steps import STEP
    await workday.confirm_identity(page, f)
    info = await page.evaluate(STEP)
    if (info["step"] != f["review"]["step"] or info["final"] or info["protectedStep"]
            or info["ambiguous"] or await page.evaluate(workday.FORM) in
            {"LOGIN_REQUIRED", "CAPTCHA_REQUIRED", "CLOSED", "ALREADY_APPLIED", "PAGE_ERROR"}):
        raise Stop("FIELD_HELP")
    current = (await controls(page)).get(label)
    if not current or not await current[1].evaluate("(e,old)=>e===old", expected[1]):
        raise Stop("FIELD_HELP")
    kind, handle = current
    if kind == "select":
        await handle.select_option(label=value, timeout=2000)
        ok = await handle.evaluate("(e,v)=>e.isConnected&&e.selectedOptions[0]?.label===v&&e.validity.valid", value)
    else:
        option = await handle.query_selector_all("input[type=radio]")
        if len(option) != 2:
            raise Stop("FIELD_HELP")
        matches = [r for r in option if await r.evaluate(
            "(e,v)=>e.labels?.length===1&&e.labels[0].innerText.trim()===v", value)]
        if len(matches) != 1:
            raise Stop("FIELD_HELP")
        await matches[0].check(timeout=2000)
        ok = await matches[0].evaluate("e=>e.isConnected&&e.checked&&e.validity.valid")
    await workday.confirm_identity(page, f)
    if not ok:
        raise Stop("FIELD_HELP")
    f["review"]["fields"].append(label)


async def collect(flow, page):
    f = flow.current
    review = f["review"]
    if not review.get("step", "").startswith("Application Questions"):
        return
    available = await controls(page)
    if not available:
        return
    saved = {}
    for row in flow.store.records("answer"):
        data = row["payload"]
        if data.get("applicability") == "Workday preference" and row["status"] != "pending":
            saved.setdefault(data["question"], data["answer"] if row["status"] == "approved" else "")
    pending = {}
    for label, handle in available.items():
        if label in f.get("handled", []):
            continue
        if label in REUSABLE and saved.get(label) in OPTIONS:
            await fill(page, f, label, handle, saved[label])
            review.setdefault("reused", []).append(label)
        elif len(pending) < 4:
            pending[label] = handle
    if pending:
        token = uuid4().hex
        flow.waiting_field = (token, pending, None)
        review["question"] = dict(token=token, label="Application questions",
                                  items=[dict(label=k, reusable=k in REUSABLE) for k in pending])


async def answer(flow, page, f, reply):
    pending = flow.waiting_field[1]
    if reply.action not in {"once", "remember", "skip", "checked"}:
        raise HTTPException(422, "Choose how to use these answers.")
    if reply.action in {"once", "remember"}:
        values = [v.strip().capitalize() for v in reply.answer.split(",")]
        if len(values) != len(pending) or any(v not in OPTIONS for v in values):
            raise HTTPException(422, "Answer each question with Yes or No in order.")
        for (label, handle), value in zip(pending.items(), values):
            await fill(page, f, label, handle, value)
            if reply.action == "remember" and label in REUSABLE:
                record = flow.store.add_record("answer", dict(
                    question=label, answer=value, applicability="Workday preference"),
                    {"type":"application_chat", "field":"preference"})
                flow.store.review("answer", record["record_id"], ReviewInput(expected_revision=1, decision="approved"))
    if reply.action != "checked":
        f.setdefault("handled", []).extend(pending)
