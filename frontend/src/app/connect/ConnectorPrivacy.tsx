// The privacy page's "Connected AI apps" section (PRD §9, decision Items 154-158). Shown only while the backend's
// connector is on: with MCP_ENABLED off /api/connector is a 404 and the policy reads exactly as before. Unlike the
// rest of /privacy (English only), it is in the catalogs, English and Spanish.
import type { ComponentType, ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { useConnectorStatus } from "./useConnector";

export function ConnectorPrivacy({ section: Section, li: Li }: {
  section: ComponentType<{ title: string; children: ReactNode }>;
  li: ComponentType<{ children: ReactNode }>;
}) {
  const { t } = useTranslation("next");
  const status = useConnectorStatus();
  if (!status) return null;
  const rows = ["send", "return", "policy", "log", "disconnect"] as const;
  return (
    <div data-testid="privacy-connector">
      <Section title={t("connect.privacy.title")}>
        <p className="nx-muted leading-relaxed mb-3">{t("connect.privacy.intro")}</p>
        <ul className="list-disc pl-5 space-y-2">
          {rows.map((r) => (
            <Li key={r}>
              <strong className="text-nx-ink">{t(`connect.privacy.${r}Label`)}</strong> {t(`connect.privacy.${r}`)}
            </Li>
          ))}
        </ul>
      </Section>
    </div>
  );
}
