"""The connector's few server-rendered pages: sign in, consent, "part of Pro", not available, and errors.

Plain HTML from the backend (Phase 0; the SPA gets a designed page with the MVP). No inline script: the consent
decision is posted by ``/oauth/consent.js`` (same origin, so the site's CSP allows it) with the double-submit CSRF
header the site's middleware checks. Every value shown is escaped.
"""

from __future__ import annotations

from html import escape
from urllib.parse import quote

from fastapi.responses import HTMLResponse

_STYLE = """
body{font:16px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;margin:0;background:#f6f7f9;color:#1c1c1c}
main{max-width:520px;margin:48px auto;padding:32px;background:#fff;border-radius:16px;
box-shadow:0 1px 3px rgba(0,0,0,.08)}
h1{font-size:22px;margin:0 0 16px}p{margin:0 0 12px}dl{margin:16px 0;display:grid;grid-template-columns:auto 1fr;
gap:6px 16px}dt{color:#666}dd{margin:0}.row{display:flex;gap:12px;margin-top:24px;flex-wrap:wrap}
a.btn,button{font:inherit;padding:10px 18px;border-radius:10px;border:1px solid #ccc;background:#fff;
cursor:pointer;color:#1c1c1c;text-decoration:none}button.primary,a.primary{background:#1c1c1c;color:#fff;
border-color:#1c1c1c}.note{color:#555;font-size:14px}@media (prefers-color-scheme:dark){body{background:#111;
color:#eee}main{background:#1c1c1c}a.btn,button{background:#1c1c1c;color:#eee;border-color:#444}
button.primary,a.primary{background:#eee;color:#111}.note,dt{color:#aaa}}
"""

_PROVIDER_NAMES = {"google": "Google", "apple": "Apple", "microsoft": "Microsoft"}


def _page(title: str, body: str, *, status: int = 200, script: bool = False) -> HTMLResponse:
    tag = '<script src="/oauth/consent.js" defer></script>' if script else ""
    html = (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(title)} · UrbanLayer</title><style>{_STYLE}</style>{tag}</head>"
        f"<body><main>{body}</main></body></html>"
    )
    return HTMLResponse(html, status_code=status, headers={"Cache-Control": "no-store",
                                                          "X-Frame-Options": "DENY",
                                                          "Referrer-Policy": "no-referrer"})


def error_page(message: str, *, status: int = 400) -> HTMLResponse:
    return _page("Can't connect", f"<h1>Can't connect</h1><p>{escape(message)}</p>"
                 '<p class="note">Go back to your AI app and try adding the connector again.</p>', status=status)


def sign_in_page(providers: list[dict], next_path: str, client_name: str) -> HTMLResponse:
    links = "".join(
        f'<a class="btn" href="/api/auth/{quote(p["id"])}?next={quote(next_path, safe="")}">'
        f'Continue with {escape(_PROVIDER_NAMES.get(p["id"], p["id"]))}</a>'
        for p in providers
    )
    if not links:
        links = '<p class="note">Sign-in isn\'t available right now.</p>'
    return _page("Sign in", f"<h1>Sign in to connect {escape(client_name)}</h1>"
                 "<p>Sign in to your UrbanLayer account to connect it.</p>"
                 f'<div class="row">{links}</div>')


def consent_page(*, request_id: str, client_name: str, redirect_host: str, account: str) -> HTMLResponse:
    body = (
        f"<h1>Connect {escape(client_name)} to UrbanLayer?</h1>"
        f"<p>{escape(client_name)} will be able to look up Chicago parcels, zoning and the Municipal Code through "
        "UrbanLayer using your Pro plan. The addresses and PINs you ask about are sent to UrbanLayer, and what we "
        "return goes into your conversation with the AI company, where their privacy policy applies. We don't "
        "share your saved lots, notes or chats. We keep a count of calls, not the addresses you ask about. You "
        "can disconnect at any time in Settings.</p>"
        f"<dl><dt>App</dt><dd>{escape(client_name)}</dd><dt>Sends you back to</dt><dd>{escape(redirect_host)}</dd>"
        f"<dt>Account</dt><dd>{escape(account)}</dd></dl>"
        f'<div class="row" data-request="{escape(request_id)}">'
        '<button class="primary" type="button" data-decision="approve">Approve</button>'
        '<button type="button" data-decision="cancel">Cancel</button></div>'
        '<p class="note" id="status" role="status"></p>'
    )
    return _page("Connect", body, script=True)


def pro_page(client_name: str, plan_url: str) -> HTMLResponse:
    return _page("Part of Pro", f"<h1>The connector is part of Pro</h1>"
                 f"<p>Connecting {escape(client_name)} to UrbanLayer comes with UrbanLayer Pro.</p>"
                 f'<div class="row"><a class="btn primary" href="{escape(plan_url)}">See Pro</a></div>', status=403)


def not_available_page() -> HTMLResponse:
    return _page("Not available yet", "<h1>Not available yet</h1>"
                 "<p>Connecting an AI app to UrbanLayer isn't open to your account yet.</p>", status=403)


CONSENT_JS = """
(function () {
  function cookie(name) {
    var m = document.cookie.match(new RegExp('(?:^|; )' + name + '=([^;]*)'));
    return m ? decodeURIComponent(m[1]) : '';
  }
  document.addEventListener('click', function (ev) {
    var btn = ev.target.closest('button[data-decision]');
    if (!btn) return;
    var row = btn.closest('[data-request]');
    var buttons = row.querySelectorAll('button');
    for (var i = 0; i < buttons.length; i++) buttons[i].disabled = true;
    fetch('/oauth/authorize/decision', {
      method: 'POST',
      credentials: 'same-origin',
      headers: {'Content-Type': 'application/json', 'X-CSRF-Token': cookie('csrf_token')},
      body: JSON.stringify({request: row.getAttribute('data-request'), decision: btn.getAttribute('data-decision')})
    }).then(function (r) { return r.json().then(function (b) { return {ok: r.ok, body: b}; }); })
      .then(function (res) {
        if (res.ok && res.body.redirect) { window.location.assign(res.body.redirect); return; }
        document.getElementById('status').textContent = (res.body && res.body.message) ||
          'Something went wrong. Go back to your AI app and try again.';
      })
      .catch(function () {
        document.getElementById('status').textContent = 'Something went wrong. Go back to your AI app and try again.';
      });
  });
})();
"""
