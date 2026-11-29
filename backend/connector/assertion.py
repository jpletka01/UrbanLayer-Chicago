"""Signed client assertions at the token and revocation endpoints (``private_key_jwt``, RFC 7523 §2.2 and §3;
OpenID Connect Core §9; decision Item 148, which supersedes Item 143).

A client whose Client ID Metadata Document declares ``token_endpoint_auth_method: private_key_jwt`` (ChatGPT)
proves who it is by signing a short JWT with its private key. We check it against the public keys at the
document's ``jwks_uri`` (``cimd.get_jwks``: the restricted fetch, the client_id's own host only). The rules:

- ``client_assertion_type`` is exactly ``urn:ietf:params:oauth:client-assertion-type:jwt-bearer``.
- 8 KB at most, refused unread above that.
- ``alg`` RS256 or ES256 only, equal to the document's ``token_endpoint_auth_signing_alg`` when it names one, and
  the key's type must match it (RSA for RS256, EC P-256 for ES256), so a public key can never act as an HMAC
  secret. ``none`` and every HS* are refused before any key is looked at.
- The key comes only from the fetched key set, chosen by ``kid``. Headers that carry or point to a key (``jku``,
  ``jwk``, ``x5u``, ``x5c``) are never read.
- ``iss`` = ``sub`` = the client_id; ``aud`` names our issuer or our token endpoint (nothing else); ``exp``
  required and at most 5 minutes ahead; ``iat`` / ``nbf`` honored with 30 s leeway; ``jti`` required and single
  use until ``exp`` (SQLite, so a restart doesn't reopen a replay window).
- No key set to check against (fetch failed, nothing cached in the last 24 h) is a refusal: fail closed.

``AssertionRefused.reason`` goes to the log, never the assertion itself; the client sees ``invalid_client``.
"""

from __future__ import annotations

import time

import httpx
import jwt

from backend.connector import cimd, config, store

ASSERTION_TYPE = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"
# alg -> the JWK key type that may verify it.
ALGORITHMS: dict[str, str] = {"RS256": "RSA", "ES256": "EC"}
MAX_ASSERTION_BYTES = 8 * 1024
MAX_LIFETIME_S = 300
LEEWAY_S = 30
MAX_JTI_CHARS = 256


class AssertionRefused(Exception):
    """invalid_client. ``reason`` is a short code for the log."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def unverified_issuer(assertion: str | None) -> str | None:
    """The ``iss`` an assertion claims, unverified: only to find which client to check it against when a request
    names no client_id (RFC 7523 §3 makes client_id optional). The check itself requires ``iss`` = client_id."""
    if not assertion or len(assertion) > MAX_ASSERTION_BYTES:
        return None
    try:
        iss = jwt.decode(assertion, options={"verify_signature": False}).get("iss")
    except jwt.InvalidTokenError:
        return None
    return iss if isinstance(iss, str) else None


async def verify(client: cimd.Client, assertion: str | None, assertion_type: str | None, *,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
    """Return when the assertion proves the request comes from ``client``; raise AssertionRefused otherwise."""
    if assertion_type != ASSERTION_TYPE:
        raise AssertionRefused("wrong_assertion_type")
    if not assertion or not isinstance(assertion, str):
        raise AssertionRefused("missing")
    if len(assertion.encode("utf-8", "replace")) > MAX_ASSERTION_BYTES:
        raise AssertionRefused("too_large")
    if client.auth_method != store.AUTH_PRIVATE_KEY_JWT:
        raise AssertionRefused("client_not_private_key_jwt")
    try:
        header = jwt.get_unverified_header(assertion)
    except jwt.InvalidTokenError as exc:
        raise AssertionRefused("malformed") from exc
    alg = header.get("alg")
    if not isinstance(alg, str) or alg not in ALGORITHMS:
        raise AssertionRefused("alg_not_allowed")
    if client.signing_alg is not None and alg != client.signing_alg:
        raise AssertionRefused("alg_not_declared")
    kid = header.get("kid")
    if kid is not None and not isinstance(kid, str):
        raise AssertionRefused("malformed")

    try:
        keys = await cimd.get_jwks(client, kid=kid, transport=transport)
    except cimd.ClientRejected as exc:
        raise AssertionRefused(f"jwks_unavailable:{exc.reason}") from exc
    kty = ALGORITHMS[alg]
    candidates = [k for k in keys if k.kty == kty and (k.alg is None or k.alg == alg)
                  and (kty != "EC" or k.crv == "P-256") and (kid is None or k.kid == kid)]
    if not candidates:
        raise AssertionRefused("unknown_kid")

    claims = None
    last: Exception | None = None
    for key in candidates:
        try:
            claims = jwt.decode(
                assertion,
                key=key.key,
                algorithms=[alg],
                audience=[config.issuer(), config.token_endpoint()],
                issuer=client.client_id,
                leeway=LEEWAY_S,
                options={"require": ["iss", "sub", "aud", "exp", "jti"], "verify_signature": True,
                         "verify_exp": True, "verify_nbf": True, "verify_iat": True, "verify_aud": True,
                         "verify_iss": True},
            )
            break
        except jwt.InvalidSignatureError as exc:
            last = exc
            continue  # another key with no kid may match
        except jwt.ExpiredSignatureError as exc:
            raise AssertionRefused("expired") from exc
        except jwt.ImmatureSignatureError as exc:
            raise AssertionRefused("not_yet_valid") from exc
        except jwt.InvalidAudienceError as exc:
            raise AssertionRefused("wrong_aud") from exc
        except jwt.InvalidIssuerError as exc:
            raise AssertionRefused("wrong_iss") from exc
        except jwt.MissingRequiredClaimError as exc:
            raise AssertionRefused(f"missing_{exc.claim}") from exc
        except jwt.InvalidTokenError as exc:
            raise AssertionRefused(f"invalid:{type(exc).__name__}") from exc
    if claims is None:
        raise AssertionRefused("bad_signature") from last

    if claims.get("sub") != client.client_id:
        raise AssertionRefused("wrong_sub")
    exp = claims["exp"]
    if not isinstance(exp, (int, float)) or exp > time.time() + MAX_LIFETIME_S + LEEWAY_S:
        raise AssertionRefused("exp_too_far")
    jti = claims["jti"]
    if not isinstance(jti, str) or not jti or len(jti) > MAX_JTI_CHARS:
        raise AssertionRefused("bad_jti")
    if not await store.use_jti(client.client_id, jti, int(exp) + LEEWAY_S):
        raise AssertionRefused("jti_replayed")
