"""Local conversation checkpoints. No checkpoint or preference confers authority."""
import asyncio
import re
from base64 import b64encode

from fastapi import APIRouter, HTTPException, Request

from backend.apply import Layout, load
from backend.job_sources import board_from_link
from backend.preparation import Gate, Packet, check_page, open_page
from backend.salary import annual_range
from backend.schemas import Input, OptionalText, ShortText

router = APIRouter(prefix="/api/apply/agent")


class Preference(Input):
    expected: OptionalText
    value: ShortText


@router.put("/compensation")
def remember(value: Preference, request: Request):
    salary = annual_range(value.value)
    if not salary:
        raise HTTPException(422, "Enter an annual USD base range such as $100k to $125k.")
    if not request.app.state.career.change_salary(value.expected, salary):
        raise HTTPException(409, "Your preference changed elsewhere. Reload to see the latest range.")
    return {"salary": salary}


class Focus(Input):
    base: ShortText
    key: ShortText = ""
    layout: Layout | None = None
    original: bool = False
    checksum: OptionalText = ""
    version: OptionalText = ""
    skipped: bool = False
    prepare_requested: bool = False  # UI hint only, never transfer authority
    offer: OptionalText | None = None


@router.put("/state")
def checkpoint(value: Focus, request: Request):
    state = request.app.state
    if (state.resume_store.active() or {}).get("id") != value.base:
        raise HTTPException(409, "Resume changed. Reload the workspace.")
    if value.key:
        with state.career.engine.connect() as conn:
            load(conn, value.key)
    state.career.save_setting("resolution:pending", None)
    state.career.save_setting("agent:focus", value.model_dump())
    return {"saved": True}


@router.get("/state")
def resume(request: Request):
    state = request.app.state
    saved = state.career.setting("agent:focus") or {}
    active = (state.resume_store.active() or {}).get("id")
    pending=state.job_flow.read(state.career.setting("resolution:pending") or "")
    return dict(pending=state.job_flow.output(pending) if pending else None,
                salary=state.career.get_profile().compensation,
                focus=saved if saved.get("base") == active and saved.get("key") else None)


@router.post("/{key}/inspect")
async def inspect(key: str, request: Request):
    state = request.app.state
    with state.career.engine.connect() as conn:
        job = load(conn, key)
    if not job["verified"] or job["history"]:
        raise HTTPException(409, "This posting is unavailable for inspection.")
    pay = job.get("pay") or ""
    us = re.search(r"\b(?:US|USA|United States|U\.S)\b", job.get("location") or "", re.I)
    usd = isinstance(pay, str) and ("USD" in pay.upper() or ("$" in pay and us))
    result = dict(salary=annual_range(pay) if usd else None)
    if job.get("thread"):
        return result
    if (not job["board"].startswith(("ashby:", "greenhouse:"))
            or board_from_link(job["url"]) != (job["board"], job["id"])):
        return result
    browser = None
    try:
        async with asyncio.timeout(22):
            browser = await state.preparations.launch(headless=True)
            page = await open_page(browser, Gate(Packet(job, "", {}, b"")), inspect_only=True)
            await page.locator("h1").wait_for()
            await check_page(page, job)
            result["image"] = b64encode(await page.screenshot(type="jpeg", quality=75)).decode()
    except Exception:
        # Official feed text remains available even if the browser is inaccessible.
        pass
    finally:
        if browser:
            await browser.close()
    return result
