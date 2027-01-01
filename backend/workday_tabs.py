"""APP-037. Resolve application tabs only inside the agent's dedicated context."""
from uuid import uuid4
from urllib.parse import urlsplit

from playwright.async_api import Error
from backend.job_browser import Stop


async def select_application(browser, f, choice=None):
    from backend.workday import FORM, confirm_identity
    from backend.workday_steps import STEP

    thread = f["thread"]
    current = browser.pages.get(thread)
    context = browser.context
    choices = browser.tab_choices.pop(thread, {})

    def record(code):
        if browser.activity:
            browser.activity.record("browser", "TAB_SELECTION", code, thread)
        return code

    if not context:
        return record("TAB_UNAVAILABLE")
    origin = urlsplit(f["ats_url"])[:2]
    owned = {p for key, p in browser.pages.items() if key != thread}
    matches = []
    for page in list(context.pages):
        if page in owned or page.is_closed() or urlsplit(page.url)[:2] != origin:
            continue
        if "/apply" not in urlsplit(page.url).path:
            continue
        try:
            state = await page.evaluate(FORM)
            if state in {"LOGIN_REQUIRED", "CAPTCHA_REQUIRED", "PAGE_ERROR", "CLOSED", "ALREADY_APPLIED"}:
                if page is current and state != "LOGIN_REQUIRED":
                    return record("TAB_PAUSED")
                continue
            info = await page.evaluate(STEP)
            if info["ambiguous"] or not (info["step"] or state in {"UPLOAD", "CONTACT"}):
                continue
            await confirm_identity(page, f)
            matches.append(page)
        except (Stop, Error, ValueError):
            if page is current:
                return record("TAB_RECHECK")
            continue
    if not matches:
        return record("TAB_RECHECK")
    pinned = f.get("transfer_started") or f.get("review")
    if current and not current.is_closed() and urlsplit(current.url)[:2] != origin:
        return record("TAB_RECHECK")
    if pinned:
        return record("TAB_SAME" if matches == [current] else "TAB_PINNED")
    if choice and choices.get(choice) in matches:
        page = choices[choice]
    elif (len(matches) > 1 or choice or
          (matches[0] is not current and
           (not current or current.is_closed() or await matches[0].opener() is not current))):
        browser.tab_choices[thread] = {uuid4().hex: p for p in matches}
        return record("TAB_MULTIPLE")
    else:
        page = matches[0]
    if page is current:
        return record("TAB_SAME")
    # Never carry permissions or field handles into another document.
    browser.human.discard(current)
    browser.end_registration(current)
    browser.pages[thread] = page
    return record("TAB_SWITCHED")
