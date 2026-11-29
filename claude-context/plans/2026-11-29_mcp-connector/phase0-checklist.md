# Phase 0 real-client checklist (Jack runs this on production)

Claude and ChatGPT can only reach a public HTTPS URL, so these tests run on https://urbanlayerchicago.com with the flag on for Jack's account only. Nothing here spends Anthropic API credits: the AI apps run on Jack's own Claude and ChatGPT plans, and UrbanLayer makes no model calls. Fill in the table in PRD §11 as you go. Decisions: Items 141-147.

## 0. Before you start

Merging the Phase 0 PR deploys it (with the flag off, nothing changes on the site). Then, on the server:

1. **Find your account id**:

   ```bash
   sudo docker exec $(sudo docker ps -qf name=backend) python -c "import sqlite3; c=sqlite3.connect('/app/backend/data/chicago.db'); print(c.execute(\"SELECT id, tier, email FROM users WHERE email LIKE '%jack%'\").fetchall())"
   ```

   The path is the default `backend/data/chicago.db` on the `backend_data` volume. If the server's `.env` sets `DB_PATH`, use that instead.

2. **Get a new Socrata app token** for MCP only (dev.socrata.com → your profile → Developer Settings → Create New App Token). Don't reuse the site's token.

3. **Add these to `/opt/urbanlayer/.env`**:

   ```
   MCP_ENABLED=true
   MCP_ALLOWED_USERS=<your account id>
   MCP_SOCRATA_APP_TOKEN=<the new token>
   MCP_SIZE_PROBE=true
   ```

   Leave `MCP_PUBLIC_URL` empty (it defaults to `FRONTEND_URL`). Leave `MCP_CLIENT_IDS` empty for now: the defaults are Claude Code's and ChatGPT's published URLs. claude.ai's URL is added in step 2 below.

4. **Restart the backend** so it reads the new settings, using the deploy script or `docker compose up -d backend` in `/opt/urbanlayer`. The startup log should say `MCP connector on: resource https://urbanlayerchicago.com/mcp, 1 allowlisted account(s)`.

5. **Cloudflare:**
   - A Cache Rule that bypasses the cache for `/.well-known/*`, `/oauth/*` and `/mcp`.
   - Make sure Bot Fight Mode and any WAF rule let through Anthropic's `160.79.104.0/21` and OpenAI's published egress range. If you can't make an exception under Bot Fight Mode on our plan, note it: that's a finding.

6. **Check from the Mac:**

   ```bash
   curl -s https://urbanlayerchicago.com/.well-known/oauth-authorization-server
   ```

   ```bash
   curl -si -X POST https://urbanlayerchicago.com/mcp -H 'Content-Type: application/json' -d '{}' | grep -i -E '^HTTP|www-authenticate'
   ```

   Expect JSON with `"issuer":"https://urbanlayerchicago.com"`, then `401` with `WWW-Authenticate: Bearer resource_metadata="https://urbanlayerchicago.com/.well-known/oauth-protected-resource", scope="parcels.read"`.

**Reading the logs.** Every connector line starts with `mcp ` or `MCP`:

```bash
sudo docker logs --since 30m $(sudo docker ps -qf name=backend) 2>&1 | grep -E 'mcp |MCP'
```

The lines that matter:

| Log line | What to record |
|---|---|
| `mcp unlisted client_id refused: '<URL>'` | A client's client_id URL that isn't on the list yet |
| `mcp client metadata fetched client=… redirects=[…]` | That client's redirect URIs, from its own document |
| `mcp consent approved client=… redirect_uri=…` | The redirect URI it actually used |
| `mcp client seen protocol=… user_agent=…` | The protocol version and user agent |
| `mcp token assertion=verified\|absent\|refused client=<name> [reason=…]` | One per token request (Item 148). `verified` = ChatGPT's signed assertion checked out; `absent reason=declares_private_key_jwt` = ChatGPT sent none (allowed while `MCP_REQUIRE_CLIENT_AUTH` is off); `refused reason=…` = why it failed (the client got `invalid_client`). Claude's lines are always `absent` |
| `mcp refresh_reuse …` | A refresh token was reused. Record it: the PRD wants this data |
| `mcp size_probe chars=N` | A size probe the client called |

## 1. Claude Code (first: its client_id is already on the list)

1. Run:

   ```bash
   claude mcp add --transport http urbanlayer https://urbanlayerchicago.com/mcp
   ```

2. In Claude Code, type `/mcp`, choose `urbanlayer`, and authenticate. A browser opens our page. Sign in if asked, check the consent screen (it should say "Claude Code" and "localhost:<port>"), then Approve.
3. Ask: "Use urbanlayer's find_parcel on 1601 N Milwaukee Ave." Expect `status: multiple`, three candidate PINs, the must_say line, and the disclaimer.
4. Ask: "Call urbanlayer's size_probe with chars 20000, then 60000, then 100000, then 200000." Record the largest one that came back whole. Claude Code caps results at 25k tokens, roughly 100,000 characters.
5. **Record:**
   - The client_id: should be `https://claude.ai/oauth/claude-code-client-metadata`.
   - The redirect URI, including the port.
   - The protocol version.
   - The largest result accepted.
   - Whether the OAuth flow needed any manual fix.
6. Optional: wait more than an hour and ask again. A new `mcp token issued` line should not appear, but the call should succeed, because Claude Code refreshed. Check for `refresh_reuse`.

## 2. claude.ai web

1. claude.ai → Customize → Connectors → **Add** → **Add custom connector**.
2. Name it UrbanLayer, URL `https://urbanlayerchicago.com/mcp`. Keep the options marked **Detected**, then **Add** → **Connect**.
3. **Expected the first time:** the authorization page says "This app isn't one UrbanLayer can connect to", and the log shows `mcp unlisted client_id refused: '<URL>'`.
4. **Record that URL**, then add it to `.env`, keeping the two defaults:

   ```
   MCP_CLIENT_IDS={"https://claude.ai/oauth/claude-code-client-metadata": "Claude Code", "https://chatgpt.com/oauth/client.json": "ChatGPT", "<the URL>": "Claude"}
   ```

   Restart the backend and press **Connect** again.
5. If the log instead shows a refusal for the redirect (the page shows the same message, with `redirect_uri not in the document` in the log), record the redirect URI from the log line. Do not loosen anything: tell the next session.
6. Approve on our consent page. It should name "Claude" and the host `claude.ai` (or `claude.com`).
7. In a new chat, ask: "Using UrbanLayer, find the parcel at 1601 N Milwaukee Ave."
8. Ask for size probes: 20000, 60000, 100000, 150000.
9. **Record:**
   - The client_id URL.
   - The redirect URI (`claude.ai/api/mcp/auth_callback` or `claude.com/...`).
   - The protocol version.
   - The largest result accepted.
   - Whether the flow needed manual fixes.

## 3. Claude Desktop

Claude Desktop shares claude.ai's connectors, so the connector added in step 2 should already be there.

1. Open a chat and ask the same find_parcel question.
2. If it asks you to connect again, do it, and record whether the client_id or redirect URI differs from claude.ai web (check the log).
3. Run a size probe at the largest size that worked on the web, and one step above.
4. **Record:** the same fields as step 2, or "same as web".

## 4. ChatGPT Plus: normal chat

ChatGPT gives full custom MCP to Business and Enterprise/Edu only. Plus isn't mentioned, so this may simply not be offered. That is a result worth recording.

1. ChatGPT → Settings → Apps / Connectors (or Plugins) → **Add custom MCP server** (developer mode may be required). URL `https://urbanlayerchicago.com/mcp`, auth OAuth.
2. If the option isn't there on Plus, record exactly what you see (screenshot) and stop here.
3. Connect.
   - If our page says "This app isn't one UrbanLayer can connect to", check the log. A `refused` line naming a `chatgpt.com/oauth/<id>/client.json` URL means ChatGPT uses a **callback-ID client**: record it (the PRD's open question), add it to `MCP_CLIENT_IDS` with the name "ChatGPT", restart, and try again.
   - A `client metadata fetched client=https://chatgpt.com/oauth/client.json` line means the **stable client**.
4. Approve. Ask the find_parcel question and run the size probes.
5. **Record:**
   - Stable vs callback-ID client.
   - The redirect URI (`connector_platform_oauth_redirect` or `connector/oauth/<id>`).
   - Whether a `client_assertion` was sent: the `mcp token assertion=` line on the first token request and on a refresh (an hour later, or after reconnecting).
   - **Turning `MCP_REQUIRE_CLIENT_AUTH` on:** only after a real ChatGPT connect AND one refresh both log `assertion=verified client=ChatGPT`. Then set `MCP_REQUIRE_CLIENT_AUTH=true` in the server's `.env`, restart, and connect once more to see `verified` again. If ChatGPT logs `absent` instead, leave it off and record it: we now advertise `private_key_jwt`, so check whether ChatGPT switches to it before requiring it (plan `private-key-jwt-plan.md`, Order).
   - The protocol version.
   - The largest result accepted.
   - Anything ChatGPT showed about the tool's read-only status.

## 5. ChatGPT Plus: deep research

1. Start a deep research task that names the connector, for example: "Research the parcel at 1601 N Milwaukee Ave in Chicago using the UrbanLayer connector."
2. **Record:**
   - Whether deep research offered the connector at all.
   - Whether it called `find_parcel`.
   - Whether it asked for `search`/`fetch` tools instead. Deep research has historically wanted tools with those names. If so, the PRD's `search`/`fetch` wrappers become an MVP item.

## 6. Afterwards

1. Revoke each connection in its client (Claude: Customize → Connectors → Disconnect; ChatGPT: the app's settings).
   - Our `/oauth/revoke` gets a call only if the client sends one: look for `mcp token family revoked`. Record which clients do.
2. Set `MCP_SIZE_PROBE=false` (or remove it) and restart. Keep `MCP_ENABLED=true` only if you want to keep using it.
3. Give the next session your table and the log lines above. It updates PRD §11 (the table), §7 (the expected callbacks and the allowlist defaults) and the decisions file.

**Phase 0 passes when:**
- OAuth completes with no manual fixes on claude.ai web, Claude Desktop and Claude Code. Adding claude.ai's client_id to the allowlist once is expected, not a fix.
- ChatGPT Plus has been tried in both modes and the outcome is written down.
- Every row of the table is filled in.
