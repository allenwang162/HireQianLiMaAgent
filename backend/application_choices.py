"""APP-022. Exact posting-scoped answers for Ashby controls."""
import re

from playwright.async_api import TimeoutError as BrowserTimeout

AUTH = "Are you currently authorized to work in the country where this role is located, for any employer?"
SPONSOR = re.compile(r"Will you now or in the future need .{1,100} to sponsor you for an employment visa to work in the country where this role is located\?")
LOCATION = "Location"
NETWORK = "There was a problem with the network connection."


def approved(store, job):
    scope = "Posting " + job["board"] + "/" + job["id"]
    answers = {}
    for row in store.records("answer"):
        data = row["payload"]
        if data.get("applicability") == scope and row["status"] != "pending":
            answers.setdefault(data["question"], data["answer"] if row["status"] == "approved" else "")
    return answers


async def choose_location(group, gate, location):
    box = group.get_by_role("combobox")
    if await box.count() != 1 or not re.fullmatch(r"[^,\n]{1,60}, [^,\n]{1,60}, United States", location):
        return False
    if not await box.input_value():
        gate.city = location.rsplit(", ", 1)[0]
        try:
            await box.fill(gate.city, timeout=2500)
            await group.page.get_by_role("option", name=location, exact=True).first.wait_for(timeout=4000)
            owner = await box.get_attribute("aria-controls")
            if not owner or not re.fullmatch(r"[a-zA-Z0-9:_-]+", owner):
                return False
            option = group.page.locator(f'[id="{owner}"]').get_by_role("option", name=location, exact=True)
            await option.first.wait_for(timeout=4000)
            if await option.count() != 1:
                return False
            await option.click(timeout=2500)
            await group.locator("input[role=combobox][aria-expanded=false]").wait_for(timeout=2500)
        except BrowserTimeout:
            return False
        finally:
            gate.city = None
    return await box.input_value() == location and await box.get_attribute("aria-expanded") == "false"


async def choose_binary(group, answer, radio):
    if answer not in ("Yes", "No"):
        return False
    if radio:
        labels = {"Yes": "Yes, I will need sponsorship", "No": "No, I won't need sponsorship"}
        options = group.locator('input[type=radio]')
        target = group.get_by_text(labels[answer], exact=True)
        if await options.count() != 2 or await target.count() != 1:
            return False
        choice = group.get_by_role("radio", name=labels[answer], exact=True)
        if await choice.count() != 1:
            return False
        if not await group.locator("input:checked").count():
            await target.click(timeout=2500)
        return await choice.is_checked()
    options = group.locator('button[type=button][aria-pressed]')
    if await options.all_inner_texts() != ["Yes", "No"]:
        return False
    target = options.nth(int(answer == "No"))
    if not await group.locator('[aria-pressed=true]').count():
        await target.click(timeout=2500)
    return await target.get_attribute("aria-pressed") == "true"


async def fill_choices(page, gate, answers, check):
    done, missing = [], []
    for label, pattern in (("location", LOCATION), ("work authorization", AUTH), ("visa sponsorship", SPONSOR)):
        await check()
        title = page.locator(".ashby-application-form-question-title").filter(
            has_text=pattern if pattern == SPONSOR else re.compile("^" + re.escape(pattern) + "$"))
        if not await title.count():
            continue
        if await title.count() != 1:
            missing.append(label)
            continue
        question = (await title.inner_text()).strip()
        group = title.locator("..")
        value = answers.get(question, "")
        path = await title.get_attribute("for")
        if value and path and pattern == LOCATION and path == "_systemfield_location":
            gate.location = value
        elif value in ("Yes", "No") and path and re.fullmatch(r"[a-f0-9-]{36}", path):
            if pattern == AUTH:
                gate.expected[path] = value == "Yes"
            elif SPONSOR.fullmatch(question):
                gate.expected[path] = "Yes, I will need sponsorship" if value == "Yes" else "No, I won't need sponsorship"
        ok = False
        try:
            if pattern == LOCATION:
                ok = await choose_location(group, gate, value)
            elif pattern == AUTH or SPONSOR.fullmatch(question):
                ok = await choose_binary(group, value, pattern == SPONSOR)
        except BrowserTimeout:
            pass
        (done if ok else missing).append(label)
    return done, missing
