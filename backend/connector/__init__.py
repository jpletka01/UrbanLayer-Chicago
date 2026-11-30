"""The MCP connector: UrbanLayer Pro users connect their own Claude (or ChatGPT) to read-only parcel tools.

Spec: ``claude-context/plans/2026-11-29_mcp-connector/prd.md``; decisions Items 139 and 141+ in
``claude-context/decisions/2026-11_mcp-connector.md``.

``install(app)`` is the only entry point. With ``MCP_ENABLED`` off (the default) it returns at once: the ``mcp``
package is never imported and ``/mcp``, ``/oauth/*``, ``/.well-known/oauth-*`` and ``/api/connector*`` don't exist
(404).
"""

from __future__ import annotations

import logging

from backend.config import get_settings

log = logging.getLogger(__name__)

# Paths that carry no cookie-authenticated state: bearer tokens or a client's own form posts (PRD §7).
CSRF_EXEMPT_PATHS = frozenset({"/mcp", "/oauth/token", "/oauth/revoke"})


def install(app) -> bool:
    """Register the connector's routes on ``app`` when the flag is on. True when installed."""
    settings = get_settings()
    if not settings.mcp_enabled:
        return False

    from starlette.routing import Route

    from backend.connector import accounts, config, oauth, server, store

    mcp_asgi, session_manager = server.build_app()
    app.include_router(oauth.router)
    app.include_router(accounts.router)  # the site's own pages: /connect, Settings → Connected apps (Items 154+)
    app.router.routes.append(Route("/mcp", endpoint=mcp_asgi, methods=["GET", "POST", "DELETE"]))

    state: dict = {}

    async def _start() -> None:
        state["cm"] = server.running(session_manager)
        await state["cm"].__aenter__()
        try:
            pruned = await store.prune_calls()
            if pruned:
                log.info("MCP call log: %d rows past 90 days deleted", pruned)
        except Exception as exc:  # noqa: BLE001 — the log's upkeep never stops the connector
            log.warning("MCP call log prune failed: %s", type(exc).__name__)
        allowed = config.allowed_user_ids()
        log.info("MCP connector on: resource %s, %d allowlisted account(s)", config.resource_url(), len(allowed))
        if not allowed:
            log.warning("MCP_ENABLED is on but MCP_ALLOWED_USERS is empty: nobody can connect")
        if not settings.mcp_socrata_app_token:
            log.warning("MCP_SOCRATA_APP_TOKEN is not set: MCP calls use the site's Socrata tokens")

    async def _stop() -> None:
        cm = state.pop("cm", None)
        if cm is not None:
            await cm.__aexit__(None, None, None)

    app.router.add_event_handler("startup", _start)
    app.router.add_event_handler("shutdown", _stop)
    return True
