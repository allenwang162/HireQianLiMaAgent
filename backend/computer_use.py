"""APP-026. Observe rendered forms, propose mappings, enforce local capabilities."""

import asyncio
import base64
import json
import re
import socket
import time
from collections import Counter
from types import SimpleNamespace
from urllib.parse import urlsplit

from langsmith import tracing_context
from playwright.async_api import Error as BrowserError, TimeoutError as BrowserTimeout
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from backend import form_answers
from backend.application_choices import approved as posting_answers
from backend.job_browser import Stop, public_host, same
from backend.job_url import public_url
from backend.workday import approved, FileTransfer

# No page-supplied strings, form values, pictures, credentials or document text
# are allowed in the visual planning request. Render known labels on a blank page.
VISION_V1 = """You review a blank form layout. Match numbered controls to the nearest
unambiguous label. Return only JSON {"pairs":[{"control":0,"label":0}]} with integer
indices printed beside the controls and labels. Omit ambiguous or conflicting pairs.
Never issue actions or supply values."""
LABELS = {
    "first name": "first",
    "legal first name": "first",
    "last name": "last",
    "legal last name": "last",
    "given name": "first",
    "surname": "last",
    "full name": "name",
    "legal name": "name",
    "email": "email",
    "email address": "email",
    "e-mail address": "email",
    "e-mail": "email",
    "phone number": "phone",
    "phone": "phone",
    "mobile phone": "phone",
    "telephone": "phone",
    "linkedin profile": "linkedin",
    "linkedin url": "linkedin",
    "github profile": "github",
    "portfolio website": "portfolio",
    "expected annual base salary (usd)": "salary",
    "resume": "resume",
    "upload resume": "resume",
    "resume/cv": "resume",
    "upload resume/cv": "resume",
}
TYPES = {
    "email": {"email", "text"},
    "phone": {"tel", "text"},
    "resume": {"file"},
    "linkedin": {"url", "text"},
    "github": {"url", "text"},
    "portfolio": {"url", "text"},
}


class Pair(BaseModel):
    model_config = ConfigDict(extra="forbid")
    control: StrictInt
    label: StrictInt


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pairs: list[Pair] = Field(max_length=40)


def vision(settings, image):
    from openai import OpenAI

    with (
        tracing_context(enabled=False),
        OpenAI(
            api_key=settings.openai_key,
            timeout=20,
            max_retries=0,
            base_url="https://api.openai.com/v1",
        ) as client,
    ):
        content = [
            dict(type="input_text", text="Match the blank fields."),
            dict(
                type="input_image",
                image_url="data:image/png;base64," + base64.b64encode(image).decode(),
            ),
        ]
        with client.responses.create(
            model=settings.model,
            instructions=VISION_V1,
            input=[dict(role="user", content=content)],
            stream=True,
            store=False,
        ) as stream:
            for event in stream:
                if event.type == "response.completed":
                    return Plan.model_validate_json(event.response.output_text)
    raise ValueError


def label(text):
    return " ".join(text.casefold().strip(" *:\n").split())


OBSERVE = r"""()=> {
 const visible=e=>e.getClientRects().length&&getComputedStyle(e).visibility==='visible'&&
    !e.closest('[hidden],[inert],[aria-hidden=true]')&&+getComputedStyle(e).opacity>0;
 const rect=e=>{const r=e.getBoundingClientRect();return [Math.round(r.x),Math.round(r.y)]};
 const labels=Array.from(document.querySelectorAll('label')).filter(visible);
 return {labels:labels.map(e=>({name:e.innerText,pos:rect(e),free:!e.control})),
 controls:Array.from(document.querySelectorAll('input')).map((e,i)=>({
  i,type:e.type,pos:rect(e),names:[...Array.from(e.labels||[]).filter(visible).map(l=>l.innerText),
    e.getAttribute('aria-label')||'',... (e.getAttribute('aria-labelledby')||'').split(' ').map(id=>document.getElementById(id)?.innerText||'')].filter(Boolean),
  auto:e.autocomplete,usable:visible(e)&&!e.disabled&&!e.readOnly&&!e.closest('[role=button]'),
  blank:!e.value
 })).filter(e=>e.usable&&!['button','reset','submit','hidden'].includes(e.type)),
 others:Array.from(document.querySelectorAll('select,textarea,[contenteditable=true]')).filter(visible).length};
}"""


def candidates(snapshot):
    """Local geometry bounds the model's choices to nearby unattached labels."""
    direct, near = {}, {}
    for box in snapshot["controls"]:
        i = box["i"]
        keys = {LABELS.get(label(s)) for s in box["names"]}
        if keys:
            if len(keys) == 1 and None not in keys:
                direct[i] = keys.pop()
            continue
        key = {
            "given-name": "first",
            "family-name": "last",
            "email": "email",
            "tel": "phone",
        }.get(box["auto"])
        if not key:
            continue
        for n, l in enumerate(snapshot["labels"]):
            dx, dy = [a - b for a, b in zip(box["pos"], l["pos"])]
            if (
                l["free"]
                and LABELS.get(label(l["name"])) == key
                and -5 <= dx <= 240
                and -5 <= dy <= 55
            ):
                near[i, n] = key
    return direct, near


async def mappings(flow, snapshot):
    direct, near = candidates(snapshot)
    model = flow.state.models
    settings = model.workflow.settings
    if (
        not near
        or not flow.current.get("visual")
        or settings.provider not in {"openai", "chatgpt"}
        or not model.status()["connected"]
    ):
        return direct
    controls = [
        (c["i"], c["pos"])
        for c in snapshot["controls"]
        if any(k == c["i"] for k, _ in near)
    ]
    labels = [
        (n, l["pos"], label(l["name"]))
        for n, l in enumerate(snapshot["labels"])
        if any(k == n for _, k in near)
    ]
    if len(controls) > 20 or len(labels) > 20:
        return direct
    canvas = await flow.browser.context.new_page()
    try:
        await canvas.set_viewport_size(dict(width=1600, height=1200))
        await canvas.evaluate(
            """([boxes,labels])=>{
          for(const [i,[x,y],name] of [...labels,...boxes]){
           const node=document.createElement('div');
           node.style.cssText='position:absolute;font:14px sans-serif;left:'+x+'px;top:'+y+'px';
           node.textContent=name?'Label '+i+' '+name:'Control '+i;
           if(!name)node.style.border='1px solid black';
           document.body.append(node);
          }}""",
            [controls, labels],
        )
        image = await canvas.screenshot()
        decision = await asyncio.to_thread(vision, settings, image)
        for pair in decision.pairs:
            key = near.get((pair.control, pair.label))
            if (
                key
                and sum(
                    p.control == pair.control or p.label == pair.label
                    for p in decision.pairs
                )
                == 1
            ):
                direct[pair.control] = key
    except Exception:
        pass  # An unavailable visual model cannot expand the local permission set.
    finally:
        await canvas.close()
    return direct


def target(f):
    job = f["posting"]
    url = public_url(f["ats_url"])
    match = re.fullmatch(r"/jobs/(\d+)/[^/]+/job/login/?", url.path)
    if (
        url.hostname != "careers-peraton.icims.com"
        or not match
        or match[1] != job["id"]
        or not job["req"].endswith("-" + match[1])
        or job["company"].lower() != "peraton"
        or job.get("application_link") != f["ats_url"]
    ):
        raise Stop("IDENTITY_MISMATCH")
    return url


async def inspect_frame(page, f):
    origin = target(f)
    if public_url(page.url).hostname != origin.hostname or not urlsplit(
        page.url
    ).path.startswith("/jobs/" + f["posting"]["id"] + "/"):
        raise Stop("IDENTITY_MISMATCH")
    frames = []
    for frame in page.frames:
        if urlsplit(frame.url).netloc != origin.netloc:
            continue
        if frame.parent_frame and not await (await frame.frame_element()).is_visible():
            continue
        text = await frame.locator("body").inner_text(timeout=2000)
        if (
            re.search(
                r"verify you are human|security check|complete the captcha", text, re.I
            )
            or await frame.locator(
                'iframe[title*="challenge" i]:visible,.g-recaptcha:visible'
            ).count()
        ):
            raise Stop("CAPTCHA_REQUIRED")
        if re.search(r"already applied|application submitted", text, re.I):
            raise Stop("ALREADY_APPLIED")
        if re.search(
            r"no longer available|position is closed|job has expired", text, re.I
        ):
            raise Stop("CLOSED")
        if await frame.locator(
            "input[type=password]:visible,input[autocomplete=one-time-code]:visible"
        ).count():
            raise Stop("LOGIN_REQUIRED")
        if await frame.locator("input:visible").count():
            if not urlsplit(frame.url).path.startswith(
                "/jobs/" + f["posting"]["id"] + "/"
            ):
                raise Stop("IDENTITY_MISMATCH")
            if not re.search(r"\bPeraton\b", text, re.I) or not any(
                same(line, f["posting"]["title"]) for line in text.splitlines()
            ):
                raise Stop("IDENTITY_MISMATCH")
            refs = re.findall(r"\b20\d\d-\d{4,}\b", text)
            if refs and set(refs) != {f["requisition"]}:
                raise Stop("IDENTITY_MISMATCH")
            frames.append(frame)
    if len(frames) != 1:
        raise Stop("IDENTITY_MISMATCH")
    return frames[0]


async def open_form(flow):
    f, b = flow.current, flow.browser
    approved(flow.state, f)
    origin = target(f)
    page = await b.acquire(f["thread"], f["ats_url"])
    start = time.monotonic()
    try:
        if urlsplit(page.url).hostname != origin.hostname:
            try:
                if not await public_host(origin.hostname):
                    raise Stop("IDENTITY_MISMATCH")
            except socket.gaierror:
                raise Stop("HOST_UNAVAILABLE") from None
            await page.goto(
                f["ats_url"], wait_until="domcontentloaded", timeout=b.timeout
            )
        await page.locator(
            "input:visible,iframe:visible,form:visible,[role=alert]:visible"
        ).first.wait_for(timeout=b.timeout)
        await inspect_frame(page, f)
        flow.trace(page.url, await page.title(), "FORM_VISIBLE", start)
    except Stop as exc:
        if exc.status in {"CAPTCHA_REQUIRED", "LOGIN_REQUIRED"}:
            b.human.add(page)
            b.login_pages[page] = f["ats_url"]
        raise
    except BrowserTimeout:
        raise
    except BrowserError:
        raise Stop("ACCESS_BLOCKED") from None


async def fill_form(flow):
    f = flow.current
    page = flow.browser.pages[f["thread"]]
    frame = await inspect_frame(page, f)
    pdf, contact = approved(flow.state, f)
    job = f["posting"]
    values = form_answers.answers(flow.state, SimpleNamespace(contact=contact, job=job))
    values.update(
        name=contact.get("name"), email=contact.get("email"), phone=contact.get("phone")
    )
    values["salary"] = posting_answers(flow.store, job).get(
        "Expected annual base salary (USD)"
    )
    snapshot = await frame.evaluate(OBSERVE)
    plan = await mappings(flow, snapshot)
    await page.bring_to_front()
    counts = Counter(plan.values())
    fields = []
    # Do not let a parser redraw the form halfway through earlier actions.
    for box in sorted(snapshot["controls"], key=lambda c: c["type"] == "file"):
        key = plan.get(box["i"])
        if (
            not key
            or counts[key] != 1
            or not box["blank"]
            or box["type"] not in TYPES.get(key, {"text"})
        ):
            continue
        if await inspect_frame(page, f) != frame:
            raise Stop("IDENTITY_MISMATCH")
        current = await frame.evaluate(OBSERVE)

        def unchanged(observation):
            live = next(
                (c for c in observation["controls"] if c["i"] == box["i"]), None
            )
            if not live or any(live[k] != box[k] for k in box if k != "pos"):
                return False
            if box["names"]:
                return True
            return candidates(observation)[1] == candidates(snapshot)[1]

        if not unchanged(current):
            break
        control = frame.locator("input").nth(box["i"])
        if not await control.is_editable() or await control.input_value():
            continue
        if key == "resume":
            if f.get("transfer_started"):
                raise Stop("CHECK_TRANSFER")
            if approved(flow.state, f) != (pdf, contact):
                raise Stop("IDENTITY_MISMATCH")
            gate = FileTransfer(page, pdf)
            f["transfer_started"] = True
            flow.save()
            flow.browser.upload = gate
            try:
                async with page.expect_response(
                    lambda r: r.request == gate.request, timeout=8000
                ) as response:
                    await control.set_input_files(
                        dict(name="Resume.pdf", mimeType="application/pdf", buffer=pdf),
                        timeout=3000,
                    )
                if not (await response.value).ok:
                    raise Stop("CHECK_TRANSFER")
                await frame.get_by_text("Resume.pdf", exact=True).first.wait_for(
                    timeout=4000
                )
            finally:
                flow.browser.upload = None
            fields.append("resume")
            break
        value = values.get(key)
        if not value or value == form_answers.BLANK:
            continue
        await control.scroll_into_view_if_needed(timeout=2000)
        bounds = await control.bounding_box()
        if not bounds:
            continue
        await page.mouse.move(
            bounds["x"] + bounds["width"] / 2,
            bounds["y"] + bounds["height"] / 2,
            steps=5,
        )
        if await inspect_frame(page, f) != frame or await control.input_value():
            raise Stop("IDENTITY_MISMATCH")
        if not unchanged(await frame.evaluate(OBSERVE)):
            raise Stop("IDENTITY_MISMATCH")
        await control.fill(value, timeout=2000)
        if await control.input_value() == value:
            fields.append(key)
    await inspect_frame(page, f)
    remaining = []
    if "resume" not in fields:
        remaining.append("Check the resume attachment manually.")
    if snapshot["others"] or len(fields) < len(snapshot["controls"]):
        remaining.append(
            "Review unanswered or prefilled fields in the employer browser."
        )
    if set(plan.values()) == {"email"}:
        flow.browser.human.add(page)
        flow.browser.login_pages[page] = f["ats_url"]
        raise Stop("LOGIN_REQUIRED")
    return dict(fields=fields, remaining=remaining)
