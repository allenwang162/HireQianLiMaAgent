"""Local-only owner API. Production/network access needs separate hardening."""
from contextlib import asynccontextmanager
from time import monotonic
from backend.activity import Activity
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.middleware.trustedhost import TrustedHostMiddleware
from sqlalchemy.exc import SQLAlchemyError

from backend.model_setup import ModelSetup
from backend.preparation import Sessions
from backend.job_flow import JobFlow
from backend.career_profile import Clarification, clarify, index_upload, master_profile, propose_chat, remaining
from backend.daily import Morning
from backend.queue_scan import Scanner, Options, Decision
from backend.config import Settings
from backend.database import CareerStore, Conflict
from backend.dashboard import DASHBOARD, LOGO, SIDEBAR_LOGO
from backend.workspace import Discovery, contact_draft, get_setup, mark_target_titles
from backend.keychain import KeychainUnavailable
from backend.schemas import AnalysisConsent, Board, OnboardingReview, RecommendationRequest
from backend.recommendations import Recommendations, SuggestionError
from backend.extraction import candidates
from backend.resume_store import MAX_BYTES, ResumeStore
from backend.schemas import AnswerInput, ChatInput, FactInput, FactReview, Profile, ReviewInput, KeySetup, ModelChoice


def create_app(settings: Settings | None = None, responder=None, trace_sink=None):
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        config = settings or Settings.from_env()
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
            audit = app.state.activity = Activity(career, (route.name for r in (app, router, assistant_router) for route in r.routes if hasattr(route, "name")))
            audit.record("system", "dashboard", "started")
            app.state.preparations = Sessions()
            app.state.job_flow = JobFlow(app.state)
            app.state.discovery = Discovery(career)
            app.state.models = ModelSetup(config, career, responder, trace_sink)
            app.state.scanner = Scanner(career, app.state.resume_store, app.state.models)
            app.state.recommendations = Recommendations(app.state)
            app.state.recommendations.resume()
            timer = Morning(app.state.scanner)
            timer.thread.start()
            try:
                yield
            finally:
                timer.close()
                await app.state.job_flow.close()
                await app.state.preparations.close()
        finally:
            if hasattr(app.state, "activity"):
                app.state.activity.record("system", "dashboard", "stopped")
            career.close()

    app = FastAPI(title="HireQianLiMa", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    from backend.apply import router
    from backend.assistant import router as assistant_router
    app.include_router(assistant_router)
    app.include_router(router)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])

    @app.get("/api/activity")
    def activity(request: Request):
        audit = request.app.state.activity
        return {"events": audit.recent(), "missed": audit.missed, "available": audit.engine is not None}

    @app.middleware("http")
    async def local_boundary(request: Request, call_next):
        started = monotonic()
        try:
            response = await guarded(request, call_next)
        except Exception:
            log_request(request, 500, started)
            raise
        log_request(request, response.status_code, started)
        return response

    def log_request(request, code, started):
        route = request.scope.get("route")
        name = getattr(route, "name", "request")
        if code < 400 and (request.method in {"GET", "HEAD", "OPTIONS"} or
                           name in {"login_status", "agent_browser", "posting_view"}):
            return
        level = "error" if code >= 500 else "warning" if code >= 400 else "info"
        request.app.state.activity.record("system", name, code, request.path_params.get("thread"), started, level)

    async def guarded(request, call_next):
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin")
            if request.url.path.startswith(("/api/apply", "/api/chat/career", "/api/model/", "/api/discovery", "/api/contact", "/api/recommendations")) and origin != str(request.base_url).rstrip("/"):
                return JSONResponse({"detail": "Open setup from the local dashboard."}, 403)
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
        response.headers["Referrer-Policy"] = "no-referrer"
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

    @app.exception_handler(KeychainUnavailable)
    async def keychain_error(request, exc):
        return JSONResponse({"detail": "Keychain update failed. Unlock your login keychain and allow access, then retry. Your connection change was not confirmed."}, 503)

    @app.get("/sidebar.png")
    def sidebar_logo():
        return Response(SIDEBAR_LOGO, media_type="image/png")

    @app.get("/logo.svg")
    def app_logo():
        return Response(LOGO, media_type="image/svg+xml")

    @app.get("/", response_class=HTMLResponse)
    def home():
        return DASHBOARD

    @app.get("/api/setup")
    def setup(request: Request):
        state = request.app.state
        data = get_setup(state.career, state.resume_store, state.models)
        active = data["resume"]
        data["analysis"] = state.recommendations.pending()
        data["last_model"] = state.career.setting("last_model")
        data["local_only"] = bool(active and state.career.setting("local_only") == active["id"])
        data["can_analyze"] = bool(active and
                                   not state.career.setting("suggestions:" + active["id"]))
        return data

    @app.get("/api/contact")
    def contact(request: Request):
        state = request.app.state
        active = state.resume_store.active()
        if not active:
            raise HTTPException(409, "Upload a resume first.")
        profile = state.career.setting("career:v1:" + active["id"]) or {}
        summary = dict(question_count=len(remaining(state, profile)), role_count=len(profile.get("roles", [])),
                       index_warning=profile.get("warning"))
        saved = state.career.setting("contact:" + active["id"])
        draft = state.career.setting("suggestions:" + active["id"])
        if saved and saved["resume_id"] == active["id"]:
            return dict(saved, preferred_name=saved.get("preferred_name", ""), reviewed=True, suggestions=draft, **summary)
        return dict(contact_draft(state.resume_store, active), reviewed=False, suggestions=draft, **summary)

    @app.post("/api/recommendations/cancel")
    def cancel_analysis(request: Request):
        request.app.state.career.save_setting("analysis", None)
        return {"cancelled": True}

    @app.post("/api/recommendations")
    def recommendations(request: Request, value: RecommendationRequest):
        try:
            return request.app.state.recommendations.suggest(value)
        except SuggestionError as exc:
            raise HTTPException(409, str(exc)) from None

    @app.put("/api/contact")
    def confirm_contact(request: Request, value: OnboardingReview):
        state = request.app.state
        active = state.resume_store.active()
        if not active or active["id"] != value.resume_id:
            raise HTTPException(409, "Active resume changed. Refresh before reviewing.")
        try:
            state.career.confirm_onboarding(value)
        except Conflict:
            raise HTTPException(409, "Preferences changed. Reopen Resume import before saving.") from None
        return setup(request)

    @app.get("/api/discovery/queue")
    def queue(request: Request):
        return request.app.state.scanner.view()

    @app.get("/api/discovery/progress")
    def discovery_progress(request: Request):
        return request.app.state.scanner.progress

    @app.post("/api/discovery/scan")
    def scan(request: Request, value: Options, opening: bool = False):
        try:
            return request.app.state.scanner.scan(value, opening)
        except BlockingIOError:
            raise HTTPException(409, "Another scan is running. Check again shortly.") from None

    @app.put("/api/discovery/decision")
    def decision(request: Request, value: Decision):
        try:
            return request.app.state.scanner.decide(value)
        except ValueError:
            raise HTTPException(409, "Only archived jobs can be restored. Reload to check the latest tracker status.") from None

    @app.put("/api/discovery/board")
    def configure_board(request: Request, value: Board):
        request.app.state.discovery.configure(value)
        return {"board": value.token}

    @app.post("/api/discovery")
    def discover(request: Request):
        try:
            result = request.app.state.discovery.refresh()
            return mark_target_titles(result, request.app.state.career.get_profile().target_roles)
        except Exception:
            raise HTTPException(503, "Could not refresh openings. Check the board token and retry in a minute.") from None

    @app.get("/api/status")
    def status(request: Request):
        return request.app.state.models.status()

    @app.post("/api/model/key")
    def connect(request: Request, value: KeySetup):
        try:
            return request.app.state.models.stage(value.provider, value.key.get_secret_value().strip())
        except Exception:
            raise HTTPException(400, "Could not list models. Check your API key, permissions and network.") from None

    @app.post("/api/model/login")
    def login(request: Request):
        try:
            return {"url": request.app.state.models.begin(request.url.port or 80)}
        except Exception:
            raise HTTPException(503, "Cannot start ChatGPT sign-in. Check private storage.") from None

    @app.get("/auth/callback")
    def callback(request: Request):
        try:
            request.app.state.models.finish(request.query_params)
        except Exception:
            return RedirectResponse("/?setup=failed", status_code=303)
        return RedirectResponse("/?setup=choose", status_code=303)

    @app.get("/api/model/choices")
    def choices(request: Request):
        return request.app.state.models.choices()

    @app.post("/api/model/select")
    def select_model(request: Request, value: ModelChoice):
        try:
            state = request.app.state
            selected = state.models.activate(value)
            if value.analysis:
                if value.analysis.provider != selected["provider"] or value.analysis.model != selected["model"]:
                    raise HTTPException(409, "Selected model changed. Review your resume before requesting suggestions.")
                try:
                    state.recommendations.queue(value.analysis)
                except SuggestionError as exc:
                    raise HTTPException(409, str(exc)) from None
            state.recommendations.resume()
            return state.models.status()
        except ValueError:
            raise HTTPException(409, "Selection expired or unavailable. Reconnect and choose a model.") from None

    @app.post("/api/model/restore")
    def restore_model(request: Request):
        state = request.app.state
        state.models.restore(retry=True)
        state.recommendations.resume()
        return state.models.status()

    @app.post("/api/model/offline")
    def offline(request: Request):
        status = request.app.state.models.activate()
        request.app.state.career.save_setting("analysis", None)
        return status

    @app.get("/api/resumes/active")
    def active_resume(request: Request):
        return request.app.state.resume_store.active()

    def extract_version(resume, record, career):
        # Pin immutable path to the metadata version read above; no race with new uploads.
        path = resume.versions / record["id"] / ("resume." + record["format"])
        try:
            extracted = candidates(path)
        except Exception:
            raise HTTPException(400, "Cannot extract text from this resume. Add facts manually.") from None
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

    @app.post("/api/resumes/base", status_code=201)
    def upload_resume(request: Request, file: UploadFile = File(...),
                      analysis_session: str = Form(""), queue_offline: bool = Form(False)):
        state = request.app.state
        consent = None
        if analysis_session or queue_offline:
            if request.headers.get("origin") != str(request.base_url).rstrip("/"):
                raise HTTPException(403, "Import from the local dashboard.")
            status = state.models.status()
            if analysis_session != status["session"]:
                raise HTTPException(409, "Model changed. Reload before importing.")
            if queue_offline:
                consent = (state.career.setting("model_choice"), state.career.setting("last_model"))
            else:
                consent = (status["provider"], status["model"])
            if consent[0] not in {"chatgpt", "openai", "anthropic"} or not consent[1]:
                raise HTTPException(409, "Choose a model before requesting analysis.")
        try:
            content = file.file.read(MAX_BYTES + 1)
            resume = request.app.state.resume_store
            record = resume.upload(file.filename or "resume", content)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        finally:
            file.file.close()
        index_upload(state, record)
        if not consent:
            state.career.save_setting("local_only", record["id"])
        if consent:
            state.recommendations.queue(AnalysisConsent(resume_id=record["id"], provider=consent[0],
                                                       model=consent[1], share_excerpts=True))
        if record["replacement"]:
            try:
                result = extract_version(resume, record, request.app.state.career)
                return dict(record, evidence_count=result["created"])
            except (HTTPException, SQLAlchemyError):
                # The immutable upload already succeeded. Allow a local retry without reupload.
                return dict(record, evidence_count=None)
        return record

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
        return extract_version(resume, record, request.app.state.career)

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
    def review_fact(request: Request, record_id: str, value: FactReview):
        if value.role_link:
            profile = master_profile(request.app.state)
            if (value.decision != "approved" or value.role_link.base != profile["base"]
                    or not any(role["index"] == value.role_link.index for role in profile["roles"])):
                raise HTTPException(409, "Check the employer and dates on your current résumé.")
        return review_record(request, "fact", record_id, value)

    @app.post("/api/answers/{record_id}/review")
    def review_answer(request: Request, record_id: str, value: ReviewInput):
        return review_record(request, "answer", record_id, value)

    @app.post("/api/chat/career/clarify")
    def answer_question(request: Request, value: Clarification):
        return clarify(request.app.state, value)

    @app.get("/api/chat/career")
    def career_profile(request: Request):
        return master_profile(request.app.state)

    @app.post("/api/chat/career")
    def chat_fact(request: Request, value: FactInput):
        return propose_chat(request.app.state.career, value)

    @app.get("/api/chat")
    def history(request: Request):
        return request.app.state.career.history()

    @app.post("/api/chat")
    def chat(request: Request, value: ChatInput):
        models = request.app.state.models
        with models.lock:
            status = models.status()
            if not status["chat_ready"]:
                raise HTTPException(503, "Model unavailable or expired. Reconnect in Model setup.")
            if value.session != models.session and (value.session or status["provider"] != "offline"):
                raise HTTPException(409, "Model changed. Reload before sending.")
            workflow = models.workflow
        try:
            result = workflow.run(value.message)
            with models.lock:
                if models.workflow is workflow:
                    models.connected = status["provider"] != "offline"
            return result
        except Exception as exc:
            with models.lock:
                if models.workflow is workflow:
                    models.connected = False
                    code = getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status_code", None)
                    if code in (401, 403):
                        models.issue = "Provider denied access. Reconnect and check model permissions."
            raise HTTPException(503, "Chat could not complete. No completed turn was recorded. Check configuration or retry.") from None

    return app


app = create_app()
