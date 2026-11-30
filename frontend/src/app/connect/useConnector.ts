// The MCP connector's switch on the site's side (decision Items 154-158). `/api/connector` exists only while the
// backend's MCP_ENABLED is on, and `/api/auth/me` then carries `connector: true` (`useAuth().connectorOn`). Every
// connector surface (/connect, Settings → Connected apps, the privacy page's section) asks /api/connector only when
// that key is there, so with the flag off no request is made, nothing logs a 404, and production is unchanged.
import { useEffect, useState } from "react";
import { useAuthContext } from "../../contexts/AuthContext";
import { getConnectorStatus, type ConnectorStatus } from "../../lib/api";

/** undefined while asking (or while the auth check hasn't answered); null when the connector is off. */
export function useConnectorStatus(want = true): ConnectorStatus | null | undefined {
  const { connectorOn, loading } = useAuthContext();
  const enabled = want && connectorOn;
  const [status, setStatus] = useState<ConnectorStatus | null | undefined>(undefined);
  useEffect(() => {
    if (!enabled) return;
    let alive = true;
    getConnectorStatus().then((s) => { if (alive) setStatus(s); });
    return () => { alive = false; };
  }, [enabled]);
  if (want && !connectorOn && loading) return undefined; // /api/auth/me hasn't answered yet
  return enabled ? status : null;
}

// Each client's own help page (PRD §14), opened in a new tab.
export const CLAUDE_HELP = "https://claude.com/docs/connectors/custom/add-unlisted";
export const OPENAI_HELP = "https://help.openai.com/en/articles/12584461-developer-mode-and-full-mcp-apps-in-chatgpt";

/** "Nov 29, 2026" from epoch seconds, in the reader's language. */
export function connectorDay(epochS: number, locale: string): string {
  return new Intl.DateTimeFormat(locale, { month: "short", day: "numeric", year: "numeric" }).format(new Date(epochS * 1000));
}
