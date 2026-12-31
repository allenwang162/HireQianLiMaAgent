"""Owner-edited annual base range. Never use page defaults as career memory."""
import re


AMOUNT = r"\$?\s*(\d{2,4}[kK]|\d{2,3},\d{3}|\d{5,6})"


def annual_range(text):
    match = re.fullmatch(r"(?:USD\s*)?" + AMOUNT + r"\s*(?:[-–—]|to)\s*" + AMOUNT +
                         r"(?:\s*USD)?(?:\s*(?:/year|year|annually|per year|base))?", text.strip(), re.I)
    if match:
        low, high = (int(n.lower().replace('k', '000').replace(',', '')) for n in match.groups())
        if 10000 <= low < high < 1000000:
            return f"${low:,} to ${high:,}"


async def watch_salary(page, store):
    """Only observe trusted edits in the initial, verified main document.

    Isolate the binding from employer scripts. Never expose the profile to the page.
    """
    url = page.url
    previous = store.get_profile().compensation
    client = await page.context.new_cdp_session(page)
    frame = (await client.send("Page.getFrameTree"))["frameTree"]["frame"]["id"]
    world = await client.send("Page.createIsolatedWorld", {"frameId": frame, "worldName": "career"})
    context = world["executionContextId"]

    def changed(event):
        nonlocal previous
        if (event.get("executionContextId") != context or event.get("name") != "ownerRange"
                or page.url != url or len(event["payload"]) > 80):
            return
        salary = annual_range(event["payload"])
        if salary and store.change_salary(previous, salary):
            previous = salary

    await client.send("Runtime.enable")
    client.on("Runtime.bindingCalled", changed)
    await client.send("Runtime.addBinding", {"name": "ownerRange", "executionContextId": context})
    await client.send("Runtime.evaluate", {"contextId": context, "expression": r"""
    (()=>{
      const typed=new WeakMap();
      function eligible(field){
        if(!field.matches?.('input[type=text],input:not([type]),textarea') ||
           !field.checkVisibility({checkOpacity:true,checkVisibilityCSS:true}))return false;
        const label=field.labels?.[0]?.innerText||field.getAttribute('aria-label')||'';
        return /^(?:your |desired |expected |preferred )?annual base (?:salary|pay) range (?:\(USD\)|in USD|USD)[ *:?]*$/i.test(label.trim());
      }
      document.addEventListener('input',e=>{
        const f=e.target;
        if(!e.isTrusted||!eligible(f)||document.activeElement!==f)return;
        if(['insertText','insertFromPaste','deleteContentBackward','deleteContentForward'].includes(e.inputType))
          typed.set(f,f.value);
      },true);
      document.addEventListener('change',e=>{
        const f=e.target;
        if(e.isTrusted&&typed.has(f)&&typed.get(f)===f.value&&eligible(f)){
          typed.delete(f);ownerRange(f.value);
        }
      },true);
    })()
    """})
    return client
