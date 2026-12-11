import { useTranslation } from "react-i18next";
import { CITY_DISCLAIMER } from "./disclaimerText";

/** The City's mandated notice, in English in both languages (`lang` says so to screen readers). */
export function CityDisclaimer({ className = "" }: { className?: string }) {
  const { t } = useTranslation("next");
  return (
    <figure className={className} data-testid="city-disclaimer">
      <figcaption className="mb-1">{t("dataTerms.required")}</figcaption>
      <blockquote lang="en" className="border-l-2 border-nx-ink/15 pl-3">{CITY_DISCLAIMER}</blockquote>
    </figure>
  );
}
