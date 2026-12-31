"""Single-owner model selection. Never serialize credentials into dashboard responses."""
import base64
import hashlib
import json
import secrets
import time
from dataclasses import replace
from threading import RLock
from urllib.parse import urlencode
from uuid import uuid4

import httpx
import jwt

from backend.keychain import MacKeychain, KeychainUnavailable
from backend.chat_workflow import ChatWorkflow
from backend.resume_store import _atomic_write

AUTH = "https://auth.openai.com"
API = "https://api.openai.com/v1"
CLAUDE = "https://api.anthropic.com/v1"
PLAN = "chatgpt.tokens.use.direct"


def check_identity(token, client, nonce):
    keys = httpx.get(AUTH + "/.well-known/jwks.json", timeout=10).raise_for_status().json()
    kid = jwt.get_unverified_header(token)["kid"]
    key = next(k for k in keys["keys"] if k["kid"] == kid and k["kty"] == "RSA")
    claims = jwt.decode(token, jwt.PyJWK.from_dict(key).key, algorithms=["RS256"],
                        issuer=AUTH, audience=client, options={"require": ["exp", "sub", "nonce"]})
    if claims["nonce"] != nonce or claims.get("azp", client) != client:
        raise ValueError
    return claims["sub"]


def catalog(provider, key):
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        raise ValueError
    if provider == "openai" and key.startswith("sk-ant-"):
        raise ValueError
    if provider == "anthropic" and key.startswith("sk-") and not key.startswith("sk-ant-"):
        raise ValueError
    if provider == "anthropic":
        url = CLAUDE + "/models"
        headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
    else:
        url = API + "/models"
        headers = {"Authorization": "Bearer " + key}
    data = httpx.get(url, headers=headers, timeout=12).raise_for_status().json()
    if provider == "chatgpt":
        models = {m["slug"]: m["display_name"] for m in data["models"] if m["visibility"] == "list"}
    else:
        models = {m["id"]: m.get("display_name", m["id"]) for m in data["data"]
                  if provider == "anthropic" or (m["id"].startswith("gpt-") and
                  not any(x in m["id"] for x in ("audio", "image", "realtime", "tts", "transcribe", "codex")))}
    if not models:
        raise ValueError
    return models


class ModelSetup:
    def __init__(self, config, store, responder, trace_sink):
        self.lock = RLock()
        self.store = store
        self.trace_sink = trace_sink
        self.workflow = ChatWorkflow(config, store, responder, trace_sink)
        self.session = uuid4().hex
        self.pending = self.attempt = None
        self.connected = False
        self.registration = config.private_dir / "chatgpt-registration.json"

        self.vault = MacKeychain(config.private_dir)
        self.account = store.setting("model_keychain")
        self.issue = ""
        if self.account:
            self.workflow = self._workflow("offline", "", "", 0)
            self.restore()

    def status(self):
        with self.lock:
            c = self.workflow.settings
            if self.account and not self.issue and c.expires and time.time() + 90 >= c.expires:
                self.restore()
                c = self.workflow.settings
            ready = c.provider == "offline" or bool(not self.issue and c.model and
                    (c.anthropic_key if c.provider == "anthropic" else c.openai_key)
                    and (not c.expires or time.time() < c.expires))
            return dict(keychain_available=self.vault.available, remembered=bool(self.account),
                        connection_issue=self.issue, connected=ready and self.connected, provider=c.provider, model=c.model if c.provider != "offline" else "",
                        session=self.session, chat_ready=ready, database=self.store.backend,
                        phase="Agent foundation", share_profile=c.provider != "offline" and c.share_profile,
                        share_chat_history=c.provider != "offline" and c.share_chat_history,
                        metadata_tracing=bool(c.trace_enabled and c.langsmith_key))

    def stage(self, provider, key, expires=0, oauth=None):
        with self.lock:
            models = catalog(provider, key)
            public = dict(connection=uuid4().hex, provider=provider, models=models)
            self.pending = (public, key, expires, time.monotonic() + 600, oauth or {})
            self.attempt = None
            return public

    def choices(self):
        with self.lock:
            if self.pending and time.monotonic() < self.pending[3]:
                return self.pending[0]
            self.pending = None
            return None

    def _workflow(self, provider, model, key, expires):
        config = replace(self.workflow.settings, provider=provider, model=model, expires=expires,
                         openai_key=key if provider in ("openai", "chatgpt") else "",
                         anthropic_key=key if provider == "anthropic" else "",
                         share_profile=False, share_chat_history=False)
        return ChatWorkflow(config, self.store, trace_sink=self.trace_sink)

    def _refresh(self, entry):
        if entry["provider"] != "chatgpt":
            return
        registration = json.loads(self.registration.read_text())
        if (entry["client"] != registration["client"] or entry["subject"] != registration["subject"]
                or entry["host"] != registration["host"]):
            raise ValueError
        if time.time() + 90 < entry["expires"]:
            return
        if not entry.get("refresh"):
            raise ValueError
        data = dict(grant_type="refresh_token", client_id=entry["client"],
                    refresh_token=entry["refresh"], resource=API)
        tokens = httpx.post(AUTH + "/api/accounts/oauth/token", data=data,
                            timeout=12, follow_redirects=False).raise_for_status().json()
        if PLAN not in tokens.get("scope", PLAN).split() or tokens["expires_in"] <= 0:
            raise ValueError
        entry.update(key=tokens["access_token"], expires=time.time() + tokens["expires_in"],
                     refresh=tokens.get("refresh_token") or entry["refresh"])
        # Commit the rotated token before any subsequent network operation.
        self.vault.write(self.account, entry)

    def restore(self, retry=False):
        with self.lock:
            if not self.account:
                return
            try:
                with self.vault.transaction():
                    entry = self.vault.read(self.account)
                    if not entry or entry["provider"] not in {"openai", "anthropic", "chatgpt"}:
                        raise ValueError
                    if (entry["provider"] != self.store.setting("model_choice")
                            or entry["model"] != self.store.setting("last_model")):
                        raise ValueError
                    self._refresh(entry)
                    if entry["model"] not in catalog(entry["provider"], entry["key"]):
                        raise ValueError
                    self.workflow = self._workflow(entry["provider"], entry["model"], entry["key"], entry["expires"])
                if retry:
                    self.session = uuid4().hex
                self.connected = True
                self.issue = ""
            except (KeychainUnavailable, OSError):
                self.issue = "Cannot access macOS Keychain. Unlock your login keychain and retry the connection."
            except httpx.RequestError:
                self.issue = "Cannot reach the model provider. Check your network and retry the connection."
            except Exception:
                self.issue = "Saved connection unavailable. Reconnect in Model setup and select an available model."
            if self.issue:
                self.connected = False

    def activate(self, choice=None):
        with self.lock:
            provider, key, model, expires = "offline", "", "", 0
            if choice:
                p = self.choices()
                if not p or choice.connection != p["connection"] or choice.model not in p["models"]:
                    raise ValueError
                provider, model = p["provider"], choice.model
                _, key, expires, _, oauth = self.pending
                if expires and expires <= time.time():
                    raise ValueError
            workflow = self._workflow(provider, model, key, expires)
            remember = choice and choice.remember
            if remember or self.account:
                try:
                    with self.vault.transaction():
                        account = self.account or uuid4().hex
                        if remember:
                            entry = dict(provider=provider, model=model, key=key, expires=expires, **oauth)
                            self.vault.write(account, entry)
                        else:
                            self.vault.delete(account)
                        self.store.save_setting("model_keychain", account if remember else None)
                        self.account = account if remember else None
                except Exception:
                    raise KeychainUnavailable from None
            self.store.save_setting("model_choice", provider)
            self.store.save_setting("last_model", model)
            self.workflow = workflow
            self.issue = ""
            self.connected = provider != "offline"
            self.session = uuid4().hex
            self.pending = self.attempt = None
            return self.status()

    def begin(self, port):
        with self.lock:
            if self.registration.exists():
                reg = json.loads(self.registration.read_text())
            else:
                reg = {"host": uuid4().urn}
                _atomic_write(self.registration, json.dumps(reg).encode())
            state, nonce, verifier = (secrets.token_urlsafe(48) for _ in range(3))
            redirect = f"http://127.0.0.1:{port}/auth/callback"
            self.pending = None
            self.attempt = (state, nonce, verifier, redirect, reg, time.monotonic() + 300)
            digest = hashlib.sha256(verifier.encode()).digest()
            params = dict(client_id=reg.get("client", "dynamic_agent_client"), ext_agent_host_id=reg["host"],
                          response_type="code", redirect_uri=redirect, resource=API, state=state, nonce=nonce,
                          scope="openid profile email offline_access resource.invoke " + PLAN,
                          code_challenge_method="S256",
                          code_challenge=base64.urlsafe_b64encode(digest).decode().rstrip("="))
            if "client" not in reg:
                params["agent_name_hint"] = "HireQianLiMa"
            return AUTH + "/api/accounts/authorize?" + urlencode(params)

    def finish(self, query):
        with self.lock:
            if not self.attempt or not secrets.compare_digest(self.attempt[0], query.get("state", "")):
                raise ValueError
            _, nonce, verifier, redirect, reg, deadline = self.attempt
            self.attempt = None
            client = query.get("client_id", reg.get("client"))
            if (time.monotonic() >= deadline or "error" in query or not query.get("code")
                    or not client or client == "dynamic_agent_client" or client != reg.get("client", client)):
                raise ValueError
            data = dict(grant_type="authorization_code", client_id=client, code=query["code"],
                        code_verifier=verifier, redirect_uri=redirect, resource=API)
            tokens = httpx.post(AUTH + "/api/accounts/oauth/token", data=data, timeout=12).raise_for_status().json()
            subject = check_identity(tokens["id_token"], client, nonce)
            if not subject or subject != reg.get("subject", subject):
                raise ValueError
            reg.update(client=client, subject=subject)
            _atomic_write(self.registration, json.dumps(reg).encode())
            if PLAN not in tokens["scope"].split() or tokens["expires_in"] <= 0:
                raise ValueError
            self.stage("chatgpt", tokens["access_token"], time.time() + tokens["expires_in"],
                       dict(client=client, subject=subject, host=reg["host"], refresh=tokens.get("refresh_token")))
