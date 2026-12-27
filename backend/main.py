"""Local-only development API. Production requires authentication and HTTPS."""
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.resume_store import MAX_BYTES, ResumeStore

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
store = ResumeStore(Path(os.environ.get("PRIVATE_DATA_DIR") or ROOT / ".private"))
app = FastAPI(title="HireQianLiMa", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])


@app.get("/", response_class=HTMLResponse)
def home():
    return """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>HireQianLiMa — Base resume</title>
<style>
body{font:16px system-ui;color:#172b3a;background:#f5f7f9;margin:0;padding:32px}
main{max-width:640px;margin:48px auto;background:white;padding:36px;border:1px solid #d6dce2;border-radius:14px}
h1{font-size:28px;margin:0 0 28px}h2{font-size:20px}p{line-height:1.55;color:#425668}
input{display:block;margin:20px 0;max-width:100%}button{background:#164d69;color:white;border:0;border-radius:6px;padding:12px 20px;font:inherit;cursor:pointer}button:disabled{opacity:.5}
#status{overflow-wrap:anywhere}label{font-weight:600}
</style>
<main><h1>HireQianLiMa</h1><h2>Base resume</h2>
<p>Upload your current PDF or DOCX resume (up to 10 MiB). The active version will be used for future job-specific tailoring. Earlier versions are retained privately.</p>
<form id="upload"><label for="resume">Choose resume</label><input id="resume" name="file" type="file" accept=".pdf,.docx" required><button type="submit">Upload resume</button></form>
<p id="status" role="status" aria-live="polite">Checking active resume…</p></main>
<script>
const statusBox = document.getElementById('status');
const form = document.getElementById('upload');
async function refresh(){
  const r=await fetch('/api/resumes/active');
  if(!r.ok) throw Error('Unable to load active resume.');
  const data=await r.json();
  statusBox.textContent=data ? 'Active resume: '+data.original_filename : 'No resume uploaded yet.';
}
refresh().catch(e=>statusBox.textContent=e.message);
form.addEventListener('submit',async e=>{
  e.preventDefault(); const button=form.querySelector('button');button.disabled=true;
  try{
    const r=await fetch('/api/resumes/base',{method:'POST',body:new FormData(form)});
    const data=await r.json();
    if(!r.ok) throw Error(typeof data.detail==='string'?data.detail:'Upload failed.');
    form.reset(); await refresh();
  }catch(err){statusBox.textContent=err.message}finally{button.disabled=false}
});
</script></html>"""


@app.get("/api/resumes/active")
def active_resume():
    return store.active()


@app.post("/api/resumes/base", status_code=201)
async def upload_resume(request: Request, file: UploadFile = File(...)):
    origin = request.headers.get("origin")
    if origin and origin != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "Cross-origin uploads are not allowed.")
    try:
        content = await file.read(MAX_BYTES + 1)
        return store.upload(file.filename or "resume", content)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    finally:
        await file.close()
