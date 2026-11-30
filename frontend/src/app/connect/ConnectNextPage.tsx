// /connect (PRD §4, decision Items 154-158): the URL to paste into Claude or ChatGPT and the steps for each. It exists
// only while the backend's connector is on AND this account is on the private rollout's allowlist; anyone else (and
// everyone while MCP_ENABLED is off) gets the ordinary 404 page, so production shows nothing new.
import { useState } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { Check, Copy, ShieldCheck, SquareArrowOutUpRight } from "lucide-react";
import { AppFrame } from "../frame/AppFrame";
import { ICON, STROKE } from "../icons";
import { Block, Pill } from "../ui/Blocks";
import NotFoundNextPage from "../notfound/NotFoundNextPage";
import { CLAUDE_HELP, OPENAI_HELP, useConnectorStatus } from "./useConnector";

const LINK = "inline-flex items-center gap-1 font-medium underline underline-offset-2";

export default function ConnectNextPage() {
  const { t } = useTranslation("next");
  const status = useConnectorStatus();
  if (status === undefined) {
    return <AppFrame crumbs={[""]}><div className="min-h-[50vh]" data-testid="connect-loading" /></AppFrame>;
  }
  if (!status || !status.allowed) return <NotFoundNextPage />;
  const Plug = ICON.connector;

  return (
    <AppFrame crumbs={[t("connect.crumb")]}>
      <div className="mx-auto flex max-w-[760px] flex-col gap-4 px-4 py-6 sm:px-8 sm:py-10" data-testid="connect">
        <h1 className="text-[1.875rem] font-semibold tracking-[-0.02em]">{t("connect.title")}</h1>
        <p className="nx-muted">{t("connect.lead")}</p>
        <h2 className="sr-only">{t("connect.apps.howTo")}</h2>

        <Block title={t("connect.urlTitle")} icon={Plug} labelledBy="connect-url">
          <UrlBox url={status.url} />
          {!status.pro && (
            <p className="flex flex-wrap items-center gap-2" data-testid="connect-pro-only">
              <Pill tone="purple">{t("settings.plan.pro")}</Pill>
              <span>{t("connect.proOnly")}</span>
              <Link to="/pricing" className={LINK}>{t("connect.seePlans")}</Link>
            </p>
          )}
        </Block>

        <Block title={t("connect.claude.title")} labelledBy="connect-claude">
          <Steps keys={["step1", "step2", "step3", "step4", "step5"].map((k) => `connect.claude.${k}`)} />
          <p className="text-caption nx-muted">{t("connect.claude.plans")}</p>
          <a href={CLAUDE_HELP} target="_blank" rel="noopener noreferrer" className={`${LINK} self-start text-caption`}>
            {t("connect.claude.help")}<SquareArrowOutUpRight aria-hidden className="h-3.5 w-3.5" strokeWidth={STROKE} />
          </a>
        </Block>

        <Block title={t("connect.chatgpt.title")} labelledBy="connect-chatgpt" aside={<Pill tone="yellow">{t("connect.chatgpt.untested")}</Pill>}>
          <Steps keys={["step1", "step2", "step3", "step4"].map((k) => `connect.chatgpt.${k}`)} />
          <p className="text-caption nx-muted">{t("connect.chatgpt.plans")}</p>
          <a href={OPENAI_HELP} target="_blank" rel="noopener noreferrer" className={`${LINK} self-start text-caption`}>
            {t("connect.chatgpt.help")}<SquareArrowOutUpRight aria-hidden className="h-3.5 w-3.5" strokeWidth={STROKE} />
          </a>
        </Block>

        <Block title={t("connect.shares.title")} icon={ShieldCheck} labelledBy="connect-shares">
          <p>{t("connect.shares.body")}</p>
          <p className="text-caption nx-muted">{t("connect.shares.screening")}</p>
          <div className="flex flex-wrap gap-x-5 gap-y-2 text-caption">
            <Link to="/settings/apps" className={LINK}>{t("connect.shares.manage")}</Link>
            <Link to="/privacy" className={LINK}>{t("connect.shares.privacy")}</Link>
          </div>
        </Block>
      </div>
    </AppFrame>
  );
}

function Steps({ keys }: { keys: string[] }) {
  const { t } = useTranslation("next");
  return (
    <ol className="flex flex-col gap-2">
      {keys.map((k, i) => (
        <li key={k} className="flex gap-3">
          <span aria-hidden className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-nx-ink/5 text-caption font-semibold tabular-nums">{i + 1}</span>
          <span className="min-w-0 pt-0.5">{t(k)}</span>
        </li>
      ))}
    </ol>
  );
}

function UrlBox({ url }: { url: string }) {
  const { t } = useTranslation("next");
  const [copied, setCopied] = useState(false);
  return (
    <div className="flex flex-wrap items-center gap-2">
      <label htmlFor="connect-url-field" className="sr-only">{t("connect.urlLabel")}</label>
      <input id="connect-url-field" readOnly value={url} onFocus={(e) => e.currentTarget.select()} data-testid="connect-url"
        className="min-w-0 flex-[1_1_240px] rounded-xl bg-nx-page px-3 py-2 font-mono text-caption ring-1 ring-inset ring-nx-ink/15 focus:outline-none focus:ring-2 focus:ring-nx-ink/40 touch-field" />
      <button type="button" data-testid="connect-copy"
        onClick={() => { void navigator.clipboard?.writeText(url); setCopied(true); window.setTimeout(() => setCopied(false), 1500); }}
        className="inline-flex items-center gap-2 rounded-full bg-nx-primary px-4 py-2 font-semibold text-nx-primary-fg touch-target">
        {copied ? <Check aria-hidden className="h-4 w-4" strokeWidth={STROKE} /> : <Copy aria-hidden className="h-4 w-4" strokeWidth={STROKE} />}
        {copied ? t("connect.copied") : t("connect.copy")}
      </button>
    </div>
  );
}
