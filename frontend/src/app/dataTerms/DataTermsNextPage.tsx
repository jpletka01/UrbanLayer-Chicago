// /data-terms (decision Item 179): the City of Chicago's required notice for applications built on its data.
import { useTranslation } from "react-i18next";
import { AppFrame } from "../frame/AppFrame";
import { CityDisclaimer } from "./CityDisclaimer";
import { CITY_TERMS_URL } from "./disclaimerText";

export default function DataTermsNextPage() {
  const { t } = useTranslation("next");
  return (
    <AppFrame crumbs={[t("dataTerms.title")]}>
      <article className="mx-auto w-full max-w-[760px] px-4 pb-32 pt-10 sm:px-7" data-testid="data-terms">
        <h1 className="mb-6 text-[1.875rem] font-semibold tracking-[-0.02em]">{t("dataTerms.title")}</h1>
        <CityDisclaimer className="mb-6 leading-relaxed" />
        <a href={CITY_TERMS_URL} target="_blank" rel="noopener noreferrer" className="underline underline-offset-2 touch-target">
          {t("dataTerms.source")}
        </a>
      </article>
    </AppFrame>
  );
}
