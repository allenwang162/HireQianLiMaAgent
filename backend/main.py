"""Local-only owner API. Production/network access needs separate hardening."""
from contextlib import asynccontextmanager
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from sqlalchemy.exc import SQLAlchemyError

from backend.chat_workflow import ChatWorkflow
from backend.config import Settings
from backend.database import CareerStore, Conflict
from backend.dashboard import DASHBOARD
from backend.extraction import candidates
from backend.resume_store import MAX_BYTES, ResumeStore
from backend.schemas import AnswerInput, ChatInput, FactInput, Profile, ReviewInput


def create_app(settings: Settings | None = None, responder=None, trace_sink=None):
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        config = settings or Settings.from_env()
        app.state.settings = config
        app.state.resume_store = ResumeStore(config.private_dir)
        try:
            career = CareerStore(config.private_dir, config.database_url)
        except Exception:
            raise RuntimeError("Unable to configure private database. Check DATABASE_URL and private storage.") from None
        try:
            try:
                career.initialize()
            except Exception:
                raise RuntimeError("Unable to initialize private database. Check connectivity or schema version.") from None
            app.state.career = career
            app.state.chat = ChatWorkflow(config, career, responder, trace_sink)
            yield
        finally:
            career.close()

    app = FastAPI(title="HireQianLiMa", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])

    @app.middleware("http")
    async def local_boundary(request: Request, call_next):
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin")
            if (origin and origin != str(request.base_url).rstrip("/")) or request.headers.get("sec-fetch-site") == "cross-site":
                return JSONResponse({"detail": "Cross-origin changes are not allowed."}, 403)
            # All JSON/multipart requests in this phase are bounded; the file itself has a separate check.
            length = request.headers.get("content-length")
            if length:
                try:
                    if int(length) < 0 or int(length) > MAX_BYTES + 65536:
                        return JSONResponse({"detail": "Request too large."}, 413)
                except ValueError:
                    return JSONResponse({"detail": "Invalid request length."}, 400)
            elif request.method in {"POST", "PUT", "PATCH"} and request.headers.get("transfer-encoding"):
                return JSONResponse({"detail": "Content-Length required."}, 411)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"detail": "Invalid input. Check required fields and length limits."}, 422)

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request, exc):
        return JSONResponse({"detail": "Local database operation failed. Check configuration and try again."}, 503)

    @app.get("/", response_class=HTMLResponse)
    def home():
        return DASHBOARD

    @app.get("/api/status")
    def status(request: Request):
        config = request.app.state.settings
        return {"phase": "Agent foundation", "database": request.app.state.career.backend,
                "provider": config.provider,
                "chat_ready": config.provider == "offline" or bool(config.openai_key and config.model),
                "share_profile": config.share_profile and config.provider == "openai",
                "share_chat_history": config.share_chat_history and config.provider == "openai",
                "metadata_tracing": bool(config.trace_enabled and config.langsmith_key)}

    @app.get("/api/resumes/active")
    def active_resume(request: Request):
        return request.app.state.resume_store.active()

    @app.post("/api/resumes/base", status_code=201)
    async def upload_resume(request: Request, file: UploadFile = File(...)):
        try:
            content = await file.read(MAX_BYTES + 1)
            return request.app.state.resume_store.upload(file.filename or "resume", content)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        finally:
            await file.close()

    @app.get("/api/profile")
    def get_profile(request: Request):
        return request.app.state.career.get_profile()

    @app.put("/api/profile")
    def put_profile(request: Request, value: Profile):
        return request.app.state.career.put_profile(value)

    @app.get("/api/facts")
    def facts(request: Request, history: bool = False):
        return request.app.state.career.records("fact", history)

    @app.post("/api/facts", status_code=201)
    def create_fact(request: Request, value: FactInput):
        return request.app.state.career.add_record("fact", value.model_dump(), {"type": "owner_entry"})

    @app.post("/api/facts/extract")
    def extract(request: Request):
        resume = request.app.state.resume_store
        record = resume.active()
        if not record:
            raise HTTPException(409, "Upload a base resume first.")
        # Pin immutable path to the metadata version read above; no race with new uploads.
        path = resume.versions / record["id"] / ("resume." + record["format"])
        try:
            extracted = candidates(path)
        except Exception:
            raise HTTPException(400, "Cannot extract text from this resume. Add facts manually.") from None
        career = request.app.state.career
        existing = {(v["source"].get("resume_id"), v["source"].get("locator"), v["source"].get("original_text"))
                    for v in career.records("fact", history=True)}
        created = []
        for text, locator in extracted:
            if (record["id"], locator, text) not in existing:
                created.append(career.add_record("fact", {"category": "other", "text": text},
                                                  {"type": "resume", "resume_id": record["id"],
                                                   "locator": locator, "original_text": text}))
                existing.add((record["id"], locator, text))
        return {"created": len(created), "candidates": created}

    @app.get("/api/answers")
    def answers(request: Request, history: bool = False):
        return request.app.state.career.records("answer", history)

    @app.post("/api/answers", status_code=201)
    def create_answer(request: Request, value: AnswerInput):
        return request.app.state.career.add_record("answer", value.model_dump(), {"type": "owner_entry"})

    def review_record(request: Request, kind: str, record_id: str, value: ReviewInput):
        try:
            return request.app.state.career.review(kind, record_id, value)
        except LookupError:
            raise HTTPException(404, "Record not found.") from None
        except Conflict:
            raise HTTPException(409, "Record has changed. Refresh and review again.") from None

    @app.post("/api/facts/{record_id}/review")
    def review_fact(request: Request, record_id: str, value: ReviewInput):
        return review_record(request, "fact", record_id, value)

    @app.post("/api/answers/{record_id}/review")
    def review_answer(request: Request, record_id: str, value: ReviewInput):
        return review_record(request, "answer", record_id, value)

    @app.get("/api/chat")
    def history(request: Request):
        return request.app.state.career.history()

    @app.post("/api/chat")
    def chat(request: Request, value: ChatInput):
        config = request.app.state.settings
        if config.provider == "openai" and not (config.openai_key and config.model):
            raise HTTPException(503, "OpenAI chat is not configured. Set credentials and model or select offline mode.")
        try:
            return request.app.state.chat.run(value.message)
        except Exception:
            raise HTTPException(503, "Chat could not complete. No completed turn was recorded. Check configuration or retry.") from None

    return app


app = create_app()
