// The MCP connector's switch on the site's side (decision Items 154-158). `/api/connector` exists only while the
// backend's MCP_ENABLED is on, so every connector surface (/connect, Settings → Connected apps, the privacy page's
// section) asks it and shows nothing on a 404: with the flag off, production looks exactly as it did.
import { useEffect, useState } from "react";
import { getConnectorStatus, type ConnectorStatus } from "../../lib/api";

/** undefined while asking; null when the connector is off (or the answer couldn't be read). */
export function useConnectorStatus(enabled = true): ConnectorStatus | null | undefined {
  const [status, setStatus] = useState<ConnectorStatus | null | undefined>(undefined);
  useEffect(() => {
    if (!enabled) return;
    let alive = true;
    getConnectorStatus().then((s) => { if (alive) setStatus(s); });
    return () => { alive = false; };
  }, [enabled]);
  return enabled ? status : null;
}

// Each client's own help page (PRD §14), opened in a new tab.
export const CLAUDE_HELP = "https://claude.com/docs/connectors/custom/add-unlisted";
export const OPENAI_HELP = "https://help.openai.com/en/articles/12584461-developer-mode-and-full-mcp-apps-in-chatgpt";

/** "Nov 29, 2026" from epoch seconds, in the reader's language. */
export function connectorDay(epochS: number, locale: string): string {
  return new Intl.DateTimeFormat(locale, { month: "short", day: "numeric", year: "numeric" }).format(new Date(epochS * 1000));
}
