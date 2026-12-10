// What the Profile shows when the site's limit refuses a lookup (decision Items 164, 166): one quiet line in place
// of the page, never a blurred page or an upgrade pitch ("free tier never punished"). Signed out, a second line says
// that signing in raises the limit, with the site's own sign-in. Only a script walking the city meets this.
import { useTranslation } from "react-i18next";
import { LogIn } from "lucide-react";
import { useAuthContext } from "../../contexts/AuthContext";
import type { ProfileLimit } from "../../lib/api";
import { STROKE } from "../icons";

export function ProfileLimited({ limit }: { limit: ProfileLimit }) {
  const { t } = useTranslation("next");
  const { authRequired, signIn } = useAuthContext();
  const offerSignIn = limit.kind === "day" && !limit.signedIn && authRequired;
  return (
    <div className="flex flex-col gap-2" data-testid="profile-limited" role="status">
      <p className="nx-muted">{t(limit.kind === "day" ? "profile.limited.day" : "profile.limited.burst")}</p>
      {offerSignIn && (
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-caption nx-muted" data-testid="profile-limited-signin">
          {t("profile.limited.signIn")}
          <button type="button" onClick={signIn} className="inline-flex items-center gap-1.5 font-semibold text-nx-ink underline underline-offset-2 touch-target">
            <LogIn aria-hidden className="h-4 w-4" strokeWidth={STROKE} />{t("frame.signIn")}
          </button>
        </p>
      )}
    </div>
  );
}
