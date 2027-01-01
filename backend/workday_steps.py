"""APP-030. Bounded, review-only Workday page transitions."""
import time
import re

from playwright.async_api import Error as BrowserError

from backend import workday
from backend.job_browser import Stop

# Return only known step names and flags. No raw page or form text enters the graph.
STEP = r"""() => {
 const visible=e=>e.getClientRects().length && getComputedStyle(e).visibility!=='hidden';
 const all=s=>[...document.querySelectorAll(s)].filter(visible);
 const labels=['Autofill with Resume','My Information','My Experience','Application Questions',
   'Voluntary Disclosures','Self Identify','Review'];
 const clean=s=>s.replace(/\s+/g,' ').replace(/self-identify/i,'Self Identify').trim().toLowerCase();
 const known=e=>{
   const text=clean(e.innerText||'');
   const part=text.match(/^application questions (\d{1,2}) of (\d{1,2})$/);
   if(part&&Number(part[1])>0&&Number(part[1])<=Number(part[2]))
     return 'Application Questions '+part[1]+' of '+part[2];
   return labels.find(l=>text===clean(l));
 };
 const active=all('[aria-current=step], [data-automation-id=activeStep]');
 const heads=all('h1,h2,h3,[role=heading],[data-automation-id=pageTitle]');
 const names=[...new Set([...active,...heads].map(known).filter(Boolean))];
 if(names.length===2&&names.includes('Application Questions')&&names.some(n=>n.startsWith('Application Questions ')))
   names.splice(names.indexOf('Application Questions'),1);
 const next=all('button[data-automation-id=pageFooterNextButton],footer button,[role=contentinfo] button')
   .filter(e=>e.dataset.automationId==='pageFooterNextButton'||/^(next|continue|save and continue)$/i.test(e.innerText.trim()));
 const final=all('button,[role=button],input[type=submit]').some(e=>
    /\bsubmit\b|finish application/i.test([e.innerText,e.value,e.getAttribute('aria-label'),e.id,e.name].join(' ')));
 const issue=all('[aria-invalid=true],[aria-busy=true],[data-automation-id=errorMessage], [role=alert]').some(
    e=>e.getAttribute('role')!=='alert'||e.innerText.trim());
 const protectedStep=/\b(certify|attest|signature|agree to the terms|consent to|voluntary self.identification)\b/i.test(document.body.innerText);
 const step=names.length===1?names[0]:'';
 return {step,final,issue,protectedStep,hasNext:next.length>0,
   ambiguous:names.length>1||(!step && (active.length>0||next.length>0))};
}"""

SAFE_NEXT = r"""e=>e.isConnected && (e.type==='button'||(!e.hasAttribute('type')&&!e.form&&!e.closest('form'))) && !e.disabled &&
  !e.matches('[form],[formaction],[aria-disabled=true],[aria-haspopup]') &&
  !e.closest('[role=dialog]') &&
  /^(next|continue|save and continue)$/i.test(e.innerText.trim()) &&
  (!e.hasAttribute('aria-label')||e.getAttribute('aria-label').trim()===e.innerText.trim()) &&
  !/submit|finish|finalize/i.test([e.id,e.name,e.value,e.title,e.getAttribute('onclick')].join(' '))"""


async def advance(flow):
    f = flow.current
    page = flow.browser.pages.get(f["thread"])
    if not page or page.is_closed():
        raise Stop("CHECK_TRANSFER")
    for _ in range(9):
        if getattr(flow.browser, "write_blocks", {}).get(f["thread"]):
            f["handoff_hint"] = ("I blocked a Workday draft or attachment request. Saving is unconfirmed. "
                                 "Check the existing draft in Candidate Home before any retry.")
            raise Stop("CHECK_TRANSFER")
        _, contact = workday.approved(flow.state, f)
        observed = await page.evaluate(workday.FORM)
        if observed in {"CAPTCHA_REQUIRED", "LOGIN_REQUIRED", "CLOSED", "ALREADY_APPLIED"}:
            if observed in {"CAPTCHA_REQUIRED", "LOGIN_REQUIRED"}:
                flow.browser.human.add(page)
            raise Stop(observed)
        if observed == "PAGE_ERROR":
            f["review"]["remaining"] = ["Workday reported an error. Check the existing draft before continuing."]
            raise Stop("FIELD_HELP")
        await workday.confirm_identity(page, f)
        from backend.workday_control import bind, contacts
        bind(flow, page)
        flow.browser.human.discard(page)
        info = await page.evaluate(STEP)
        step = info["step"]
        review = f["review"]
        review.pop("retry_empty", None)
        if (getattr(flow, "event", None) or {}).pop("retry_empty", False):
            if (step != "Autofill with Resume" or info["ambiguous"] or info["issue"] or
                    info["protectedStep"] or info["final"] or not await workday.empty_upload(page)):
                f["handoff_hint"] = "I couldn’t verify an empty upload field. No file was sent."
                raise Stop("FIELD_HELP")
            upload = await workday.fill_form(flow, retry_empty=True)
            review["fields"].extend(upload["fields"])
            continue
        if info["ambiguous"] or (info["final"] and step and step != "Review"):
            raise Stop("FIELD_HELP")
        if step != review.get("step", ""):
            review.update(step=step, remaining=[])
            review.setdefault("visited", []).append(step)
            review["visited"] = review["visited"][-10:]
            f["handled"] = []
            flow.save()
        if review.get("attachment_pending") and step != "My Information":
            if step == "My Experience" and observed == "UPLOAD" and not f.get("transfer_started"):
                upload = await workday.fill_form(flow)
                review["fields"].extend(upload["fields"])
                review.pop("attachment_pending", None)
            else:
                review["remaining"] = ["I haven’t verified a résumé attachment. Check the résumé field manually before proceeding."]
                raise Stop("FIELD_HELP")
        if step == "Autofill with Resume" and f.get("transfer_started"):
            area = page.locator("[data-automation-id=resumeUpload], [data-automation-id=fileUploadDropZone], [data-resume-upload]").first
            if not await area.get_by_text("Resume.pdf", exact=True).is_visible():
                blocker = await workday.upload_blocker(page)
                if not f.get("retry_used") and not blocker:
                    review["retry_empty"] = True
                    f["handoff_hint"] = "The verified upload field is empty. The earlier scan may still be retained. Upload the approved PDF once more?"
                    raise Stop("FIELD_HELP")
                f["handoff_hint"] = (blocker or "The single upload retry has already been used.") + " No file was sent this time."
                raise Stop("FIELD_HELP")
        if step == "Review":
            if info["issue"]:
                raise Stop("FIELD_HELP")
            return
        if step in {"Voluntary Disclosures", "Self Identify"} or info["protectedStep"]:
            review["remaining"] = ["Complete this personal step yourself and move to the next screen before returning."]
            raise Stop("FIELD_HELP")
        if step == "My Information":
            fields = await contacts(flow, page, contact)
            fields += await workday.fill_contacts(page, f, contact, preserve=True)
            review["fields"] = list(dict.fromkeys(review["fields"] + fields))
        await workday.review_fields(flow)
        if review.get("question") or review["remaining"]:
            return
        info = await page.evaluate(STEP)
        if info["step"] != step or info["ambiguous"] or info["protectedStep"]:
            raise Stop("FIELD_HELP")
        if not step and not info["hasNext"] and not f.get("advance_attempts"):
            # Existing single-page review. Never click an unclassified control.
            return
        if not step or info["issue"] or info["final"] or not info["hasNext"]:
            raise Stop("FIELD_HELP")
        attempts = f.setdefault("advance_attempts", [])
        if step in attempts or len(attempts) >= 8:
            review["remaining"] = ["I already tried to advance this step. Check validation messages and move forward manually."]
            raise Stop("FIELD_HELP")
        button = page.locator("button[data-automation-id=pageFooterNextButton]:visible").or_(
            page.locator("footer button:visible,[role=contentinfo] button:visible").filter(
                has_text=re.compile(r"^\s*(?:next|continue|save and continue)\s*$", re.I)))
        if await button.count() != 1 or not await button.evaluate(SAFE_NEXT):
            raise Stop("FIELD_HELP")
        await workday.confirm_identity(page, f)
        if await page.evaluate(STEP) != info:
            raise Stop("FIELD_HELP")
        handle = await button.element_handle(timeout=1500)
        if not handle or not await handle.evaluate(SAFE_NEXT):
            raise Stop("FIELD_HELP")
        attempts.append(step)
        flow.save()
        start = time.monotonic()
        try:
            await handle.hover(timeout=2500)
            if not await handle.evaluate(SAFE_NEXT) or await page.evaluate(STEP) != info:
                raise Stop("FIELD_HELP")
            await handle.click(timeout=3500)
            await page.wait_for_function(
                "old=>{const n=(" + STEP + ")();const s=(" + workday.FORM + ")();"
                "return ['CLOSED','ALREADY_APPLIED','LOGIN_REQUIRED','CAPTCHA_REQUIRED'].includes(s)"
                "||(n.step&&n.step!==old&&!n.issue&&!n.ambiguous)}",
                arg=step, timeout=10000,
            )
        except BrowserError:
            raise Stop("FIELD_HELP") from None
        flow.trace(f["ats_url"], "", "STEP_CHANGED", start)
    raise Stop("FIELD_HELP")
