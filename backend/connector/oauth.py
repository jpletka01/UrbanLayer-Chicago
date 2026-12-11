"""The connector's OAuth 2.1 authorization server: metadata, authorize + consent, token, revoke (PRD §7).

Written here rather than on a library (the spike in the PRD, decision Item 141): one grant (authorization code
with PKCE S256 only), refresh rotation, RFC 7009 revocation, RFC 8707 ``resource`` and RFC 9207 ``iss``. Sign-in
itself is the site's own Google / Apple / Microsoft flow (``backend/identity/``).

Rules worth knowing before editing:
- Errors before the client and its redirect URI are checked are shown as a page, never redirected (RFC 6749
  §4.1.2.1). After that, every authorization response, success or error, carries ``iss`` (RFC 9207).
- ``/oauth/token`` and ``/oauth/revoke`` are CSRF-exempt (form posts from a client's server, no cookies read);
  the consent decision keeps the site's double-submit CSRF check.
- Token-endpoint failures say as little as possible: one message for every bad grant.
- A client whose document declares ``private_key_jwt`` (ChatGPT) is checked by its signed assertion
  (``assertion.py``, Item 148): a sent assertion is always verified, a missing one is refused only with
  ``MCP_REQUIRE_CLIENT_AUTH``. Each token request logs ``assertion=verified|absent|refused``.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import re
import secrets
import time
from collections import deque
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from backend import auth, db
from backend.connector import assertion, cimd, config, pages, store
from backend.rate_limit import _ip_bucket, client_ip

log = logging.getLogger(__name__)

router = APIRouter()

_VERIFIER_RE = re.compile(r"^[A-Za-z0-9\-._~]{43,128}$")
_CHALLENGE_RE = re.compile(r"^[A-Za-z0-9\-_]{43}$")  # base64url(SHA-256), unpadded

# --- Per-IP limits (60 a minute on authorize and token, PRD §7) ----------------------------------------------

IP_LIMIT_PER_MIN = 60
_hits: dict[str, deque] = {}


def _ip_limited(request: Request, endpoint: str) -> bool:
    key = f"{endpoint}:{_ip_bucket(client_ip(request))}"
    now = time.monotonic()
    q = _hits.setdefault(key, deque())
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= IP_LIMIT_PER_MIN:
        return True
    q.append(now)
    if len(_hits) > 10_000:  # bound memory: drop idle keys
        for k in [k for k, v in _hits.items() if not v or now - v[-1] > 60]:
            _hits.pop(k, None)
    return False


def clear_limits() -> None:
    _hits.clear()
    _pending.clear()


# --- Parked authorization requests (while the visitor signs in) ---------------------------------------------

_pending: dict[str, dict] = {}


def _park(req: dict) -> str:
    """Park a request for the sign-in. The per-IP limit bounds one network; PENDING_MAX bounds them all, so many
    networks starting sign-ins they never finish can't grow memory without end. Full = the oldest goes (its link
    then says it expired), never a refusal of the newest (Item 177)."""
    now = time.time()
    for k in [k for k, v in _pending.items() if v["expires"] < now]:
        _pending.pop(k, None)
    if len(_pending) >= config.PENDING_MAX:
        log.warning("mcp authorize: %d sign-ins waiting, dropping the oldest", len(_pending))
        while len(_pending) >= config.PENDING_MAX:
            _pending.pop(next(iter(_pending)))
    rid = secrets.token_urlsafe(24)
    _pending[rid] = {**req, "expires": now + config.PENDING_TTL_S}
    return rid


def _parked(rid: str | None) -> dict | None:
    if not rid or not isinstance(rid, str):
        return None
    req = _pending.get(rid)
    if req is None or req["expires"] < time.time():
        _pending.pop(rid, None)
        return None
    return req


# --- Helpers -------------------------------------------------------------------------------------------------


def _no_store(resp: Response) -> Response:
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["Pragma"] = "no-cache"
    return resp


def with_params(uri: str, params: dict[str, str]) -> str:
    """``uri`` with ``params`` added to its query, keeping what was there (RFC 6749 §3.1.2)."""
    parts = urlsplit(uri)
    query = parse_qsl(parts.query, keep_blank_values=True) + [(k, v) for k, v in params.items() if v is not None]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


def _error_redirect(req: dict, error: str, description: str | None = None) -> str:
    params = {"error": error, "state": req.get("state"), "iss": config.issuer()}
    if description:
        params["error_description"] = description
    return with_params(req["redirect_uri"], params)


def s256(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode()


async def effective_user(user_id: str) -> dict | None:
    """The account as every site gate sees it: Stripe-derived Pro and voucher comps applied."""
    if not auth._auth_enabled():
        return auth._DEV_USER if user_id == auth._DEV_USER["id"] else None
    user = await db.get_user_by_id(user_id)
    if user is None:
        return None
    return auth._apply_comp_premium(await auth._with_subscription(user))


def is_pro(user: dict | None) -> bool:
    return bool(user) and user.get("tier") in ("premium", "admin")


def is_allowed(user: dict | None) -> bool:
    return bool(user) and user["id"] in config.allowed_user_ids()


async def _account_label(user: dict) -> str:
    from backend.identity.flow import _mask

    try:
        rows = await db.list_identities(user["id"])
    except Exception:  # noqa: BLE001 — the label is a courtesy
        rows = []
    if rows:
        r = max(rows, key=lambda x: x.get("last_used_at") or 0)
        email = _mask(r.get("email"))
        name = {"google": "Google", "apple": "Apple", "microsoft": "Microsoft"}.get(r["provider"], r["provider"])
        return f"{name}, {email}" if email else f"{name} account"
    return _mask(user.get("email")) or "Your UrbanLayer account"


# --- Metadata ------------------------------------------------------------------------------------------------


def protected_resource_metadata() -> dict:
    return {
        "resource": config.resource_url(),
        "authorization_servers": [config.issuer()],
        "scopes_supported": [config.SCOPE],
        "bearer_methods_supported": ["header"],
        "resource_name": "UrbanLayer Chicago",
    }


def authorization_server_metadata() -> dict:
    origin = config.public_origin()
    return {
        "issuer": config.issuer(),
        "authorization_endpoint": f"{origin}/oauth/authorize",
        "token_endpoint": f"{origin}/oauth/token",
        "revocation_endpoint": f"{origin}/oauth/revoke",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none", "private_key_jwt"],
        "token_endpoint_auth_signing_alg_values_supported": list(assertion.ALGORITHMS),
        "revocation_endpoint_auth_methods_supported": ["none", "private_key_jwt"],
        "revocation_endpoint_auth_signing_alg_values_supported": list(assertion.ALGORITHMS),
        "client_id_metadata_document_supported": True,
        "scopes_supported": list(config.SCOPES_SUPPORTED),
        "authorization_response_iss_parameter_supported": True,
    }


@router.get("/.well-known/oauth-protected-resource")
@router.get("/.well-known/oauth-protected-resource/mcp")
async def _prm() -> Response:
    return _no_store(JSONResponse(protected_resource_metadata()))


@router.get("/.well-known/oauth-authorization-server")
async def _asm() -> Response:
    return _no_store(JSONResponse(authorization_server_metadata()))


# --- Authorize -----------------------------------------------------------------------------------------------


_GENERIC_CLIENT_ERROR = "This app isn't one UrbanLayer can connect to, or its sign-in link is malformed."


async def _validate_authorization_request(q) -> tuple[dict | None, Response | None]:
    """(request, None) when the request is good, (None, page-or-redirect) when it isn't."""
    try:
        client = await cimd.get_client(q.get("client_id"))
    except cimd.ClientRejected as exc:
        log.info("mcp authorize refused: client %s", exc.reason)
        return None, pages.error_page(_GENERIC_CLIENT_ERROR)
    redirect_uri = q.get("redirect_uri")
    if not client.redirect_allowed(redirect_uri):
        log.info("mcp authorize refused: redirect_uri not in the document for %s", client.client_id)
        return None, pages.error_page(_GENERIC_CLIENT_ERROR)
    req = {"client_id": client.client_id, "client_name": client.name, "redirect_uri": redirect_uri,
           "state": q.get("state")}
    # From here on, errors go back to the client, with iss.
    if q.get("response_type") != "code":
        return None, _redirect(_error_redirect(req, "unsupported_response_type"))
    challenge, method = q.get("code_challenge"), q.get("code_challenge_method")
    if method != "S256" or not challenge or not _CHALLENGE_RE.match(challenge):
        return None, _redirect(_error_redirect(req, "invalid_request", "PKCE with S256 is required"))
    resource = q.get("resource")
    if resource is None:
        log.info("mcp authorize: no resource parameter from %s; using the canonical resource", client.client_id)
        resource = config.resource_url()
    elif not config.is_our_resource(resource):
        return None, _redirect(_error_redirect(req, "invalid_target"))
    scopes = (q.get("scope") or config.SCOPE).split()
    if not scopes or any(s not in config.SCOPES_SUPPORTED for s in scopes):
        return None, _redirect(_error_redirect(req, "invalid_scope"))
    req.update(code_challenge=challenge, resource=config.resource_url(), scope=config.SCOPE)
    return req, None


def _redirect(url: str) -> Response:
    return _no_store(Response(status_code=302, headers={"Location": url}))


@router.get("/oauth/authorize")
async def authorize(request: Request) -> Response:
    if _ip_limited(request, "authorize"):
        return pages.error_page("Too many attempts. Wait a minute and try again.", status=429)
    q = request.query_params
    rid = q.get("request")
    if rid is not None:
        req = _parked(rid)
        if req is None:
            return pages.error_page("This sign-in link has expired.")
    else:
        req, refusal = await _validate_authorization_request(q)
        if refusal is not None:
            return refusal
        rid = _park(req)
    user = await auth.get_current_user(request)
    if user is None:
        from backend.identity import providers

        return _no_store(pages.sign_in_page(providers.available(), f"/oauth/authorize?request={rid}",
                                            req["client_name"]))
    if not is_allowed(user):
        log.info("mcp authorize: account not on the allowlist")
        return pages.not_available_page()
    if not is_pro(user):
        return pages.pro_page(req["client_name"], f"{config.public_origin()}/pricing")
    resp = pages.consent_page(request_id=rid, client_name=req["client_name"],
                              redirect_host=urlsplit(req["redirect_uri"]).netloc,
                              account=await _account_label(user))
    if not request.cookies.get("csrf_token"):
        # The double-submit cookie the decision post needs (normally set at sign-in), as /api/auth/me does.
        resp.set_cookie("csrf_token", secrets.token_urlsafe(16), httponly=False,
                        secure=auth.get_settings().auth_cookie_secure, samesite="lax", path="/")
    return resp


@router.get("/oauth/consent.js")
async def consent_js() -> Response:
    return Response(pages.CONSENT_JS, media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@router.post("/oauth/authorize/decision")
async def decision(request: Request) -> Response:
    """The consent page's answer (CSRF-checked by the site's middleware: it is a cookie-authenticated post)."""
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = None
    if not isinstance(body, dict):
        return JSONResponse({"message": "Bad request."}, status_code=400)
    user = await auth.get_current_user(request)
    if user is None:
        return JSONResponse({"message": "Sign in again, then go back to your AI app."}, status_code=401)
    req = _pending.pop(str(body.get("request") or ""), None)
    if req is None or req["expires"] < time.time():
        return JSONResponse({"message": "This sign-in link has expired. Go back to your AI app and try again."},
                            status_code=400)
    if body.get("decision") != "approve":
        return _no_store(JSONResponse({"redirect": _error_redirect(req, "access_denied")}))
    if not is_allowed(user) or not is_pro(user):
        return _no_store(JSONResponse({"redirect": _error_redirect(req, "access_denied")}))
    code = await store.save_code(user_id=user["id"], client_id=req["client_id"], redirect_uri=req["redirect_uri"],
                                 code_challenge=req["code_challenge"], scope=req["scope"],
                                 resource=req["resource"])
    log.info("mcp consent approved client=%s redirect_uri=%s", req["client_id"], req["redirect_uri"])
    return _no_store(JSONResponse({"redirect": with_params(req["redirect_uri"], {
        "code": code, "state": req.get("state"), "iss": config.issuer()})}))


# --- Token ---------------------------------------------------------------------------------------------------


def _token_error(error: str, description: str | None = None, *, status: int = 400) -> Response:
    body = {"error": error}
    if description:
        body["error_description"] = description
    return _no_store(JSONResponse(body, status_code=status))


_BAD_GRANT = "The grant is invalid, expired or already used."


async def _form(request: Request) -> dict | None:
    ctype = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if ctype != "application/x-www-form-urlencoded":
        return None
    form = await request.form()
    out: dict[str, str] = {}
    for key, value in form.multi_items():
        if not isinstance(value, str) or key in out:
            return None  # a repeated parameter is invalid (RFC 6749 §3.1)
        out[key] = value
    return out


class _ClientAuthFailed(Exception):
    pass


async def _authenticate(form: dict, *, endpoint: str, required: bool) -> tuple[str | None, str]:
    """Check the request's client authentication. (client_id, auth method used: "private_key_jwt" or "none").

    - An assertion (or its type) is sent: verify it against the client's document and keys; any failure raises
      _ClientAuthFailed (the caller answers ``invalid_client``).
    - None is sent by a client that declares ``private_key_jwt``: refused when ``required`` (the token endpoint
      with ``MCP_REQUIRE_CLIENT_AUTH`` on), otherwise allowed as a public client.
    One log line either way, ``assertion=verified|absent|refused``, with the client's name and never the
    assertion."""
    client_id = form.get("client_id")
    sent = form.get("client_assertion")
    sent_type = form.get("client_assertion_type")
    if not client_id and sent:
        client_id = assertion.unverified_issuer(sent)  # RFC 7523 §3: client_id may be left out
    names = cimd.allowlist()
    name = names.get(client_id or "", "unlisted")

    def _log(outcome: str, reason: str | None = None) -> None:
        log.info("mcp %s assertion=%s client=%s%s", endpoint, outcome, name, f" reason={reason}" if reason else "")

    if sent or sent_type:
        if not client_id or client_id not in names:
            _log("refused", "client_not_allowlisted")
            raise _ClientAuthFailed
        try:
            client = await cimd.get_client(client_id)
            await assertion.verify(client, sent, sent_type)
        except cimd.ClientRejected as exc:
            _log("refused", f"client_{exc.reason}")
            raise _ClientAuthFailed from exc
        except assertion.AssertionRefused as exc:
            _log("refused", exc.reason)
            raise _ClientAuthFailed from exc
        _log("verified")
        return client_id, store.AUTH_PRIVATE_KEY_JWT
    if client_id and client_id in names:
        try:
            client = await cimd.get_client(client_id)
        except cimd.ClientRejected as exc:
            _log("refused", f"client_{exc.reason}")
            raise _ClientAuthFailed from exc
        if client.auth_method == store.AUTH_PRIVATE_KEY_JWT:
            if required:
                _log("refused", "absent_required")
                raise _ClientAuthFailed
            _log("absent", "declares_private_key_jwt")
            return client_id, store.AUTH_NONE
    _log("absent")
    return client_id, store.AUTH_NONE


@router.post("/oauth/token")
async def token(request: Request) -> Response:
    if _ip_limited(request, "token"):
        return _token_error("invalid_request", "Too many requests", status=429)
    form = await _form(request)
    if form is None:
        return _token_error("invalid_request", "Use application/x-www-form-urlencoded")
    grant = form.get("grant_type")
    try:
        client_id, auth_method = await _authenticate(
            form, endpoint="token", required=auth.get_settings().mcp_require_client_auth)
    except _ClientAuthFailed:
        return _token_error("invalid_client", status=401)
    if not client_id or client_id not in cimd.allowlist():
        return _token_error("invalid_client", status=401)
    resource = form.get("resource")
    if resource is not None and not config.is_our_resource(resource):
        return _token_error("invalid_target")

    if grant == "authorization_code":
        code, verifier, redirect_uri = form.get("code"), form.get("code_verifier"), form.get("redirect_uri")
        if not code or not verifier or not redirect_uri:
            return _token_error("invalid_request")
        row = await store.consume_code(code)  # gone after this, whatever happens next
        if row is None or row["expires_at"] < int(time.time()):
            return _token_error("invalid_grant", _BAD_GRANT)
        if row["client_id"] != client_id or row["redirect_uri"] != redirect_uri:
            return _token_error("invalid_grant", _BAD_GRANT)
        if not _VERIFIER_RE.match(verifier) or not hmac.compare_digest(s256(verifier), row["code_challenge"]):
            return _token_error("invalid_grant", _BAD_GRANT)
        if resource is not None and config.normalize_resource(resource) != config.normalize_resource(
                row["resource"]):
            return _token_error("invalid_target")
        issued = await store.issue_new_family(user_id=row["user_id"], client_id=client_id, scope=row["scope"],
                                              resource=row["resource"], auth_method=auth_method)
        log.info("mcp token issued client=%s auth=%s", client_id, auth_method)
    elif grant == "refresh_token":
        refresh = form.get("refresh_token")
        if not refresh:
            return _token_error("invalid_request")
        try:
            issued = await store.rotate_refresh(refresh, client_id=client_id, resource=config.resource_url(),
                                                auth_method=auth_method)
        except store.RefreshRefused as exc:
            log.info("mcp refresh refused client=%s reason=%s", client_id, exc.reason)
            if exc.reason == "assertion_required":
                return _token_error("invalid_client", status=401)
            return _token_error("invalid_grant", _BAD_GRANT)
    else:
        return _token_error("unsupported_grant_type")
    return _no_store(JSONResponse({
        "access_token": issued.access_token,
        "token_type": "Bearer",
        "expires_in": issued.expires_in,
        "refresh_token": issued.refresh_token,
        "scope": issued.scope,
    }))


# --- Revoke (RFC 7009) ---------------------------------------------------------------------------------------


@router.post("/oauth/revoke")
async def revoke(request: Request) -> Response:
    if _ip_limited(request, "token"):
        return _token_error("invalid_request", "Too many requests", status=429)
    form = await _form(request)
    if form is None or not form.get("token"):
        return _token_error("invalid_request")
    client_id = form.get("client_id")
    if form.get("client_assertion") or form.get("client_assertion_type"):
        # RFC 7009 §2.1: a confidential client authenticates here. Verified when sent, never required
        # (revoking is harmless and must keep working).
        try:
            client_id, _ = await _authenticate(form, endpoint="revoke", required=False)
        except _ClientAuthFailed:
            return _token_error("invalid_client", status=401)
    revoked = await store.revoke_token(form["token"], client_id=client_id)
    if revoked:
        log.info("mcp token family revoked by client=%s", client_id)
    # The same answer whether or not the token existed (RFC 7009 §2.2).
    return _no_store(Response(status_code=200))
