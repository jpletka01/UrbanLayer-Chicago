// The site's anti-scrape limits as a visitor meets them (decision Items 168-170), English and Mexican Spanish:
// the Profile shows one quiet line in place of the page (signed out adds the sign-in nudge, never an upgrade pitch),
// and a Discovery preview refused with 429 says so while the map keeps working. Also the API mapping of a 429.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import i18n from "../../lib/i18n";
import { discoveryOutlineRow, fetchProfileOverview } from "../../lib/api";
import { axeViolations } from "../test/axe";

const auth = vi.hoisted(() => ({ value: { authRequired: true, signIn: () => {} } as Record<string, unknown> }));
vi.mock("../../contexts/AuthContext", () => ({ useAuthContext: () => auth.value }));
vi.mock("maplibre-gl", () => ({ setWorkerUrl: () => {} }));
vi.mock("maplibre-gl/dist/maplibre-gl-worker.mjs?url", () => ({ default: "" }));

const { ProfileLimited } = await import("./ProfileLimited");
const { LotCard } = await import("../discovery/ExploreMap");

afterEach(async () => {
  cleanup();
  vi.unstubAllGlobals();
  auth.value = { authRequired: true, signIn: () => {} };
  await i18n.changeLanguage("en");
});

const LINES = {
  en: {
    day: "You've looked at a lot of lots today. Try again tomorrow.",
    signIn: "Signing in raises the limit.",
    preview: "Too many previews for now. Try again in a few minutes.",
  },
  es: {
    day: "Ha consultado muchos terrenos hoy. Inténtelo de nuevo mañana.",
    signIn: "Al iniciar sesión, el límite es más alto.",
    preview: "Demasiadas vistas previas por ahora. Inténtelo de nuevo en unos minutos.",
  },
} as const;

describe.each(["en", "es"] as const)("the limit messages (%s)", (lang) => {
  it("signed out: the day's line plus the sign-in nudge with the site's sign-in, no upgrade words", async () => {
    await i18n.changeLanguage(lang);
    const signIn = vi.fn();
    auth.value = { authRequired: true, signIn };
    const { container } = render(<div className="ui-next"><ProfileLimited limit={{ kind: "day", signedIn: false }} /></div>);
    expect(screen.getByText(LINES[lang].day)).toBeTruthy();
    expect(screen.getByTestId("profile-limited-signin").textContent).toContain(LINES[lang].signIn);
    screen.getByRole("button").click();
    expect(signIn).toHaveBeenCalled();
    expect(container.textContent).not.toMatch(/Pro|upgrade|\$/i);
    expect(await axeViolations(container)).toEqual([]);
  });

  it("signed in: the day's line only", async () => {
    await i18n.changeLanguage(lang);
    render(<ProfileLimited limit={{ kind: "day", signedIn: true }} />);
    expect(screen.getByText(LINES[lang].day)).toBeTruthy();
    expect(screen.queryByTestId("profile-limited-signin")).toBeNull();
  });

  it("a Discovery preview refused for now says so", async () => {
    await i18n.changeLanguage(lang);
    render(<div className="ui-next"><LotCard onClose={() => {}} picked={{
      pin10: "1431325001", at: [180, 300], size: [360, 700], ll: [-87.677, 41.91], roads: [], lookup: { status: "limited" },
    }} /></div>);
    expect(screen.getByText(LINES[lang].preview)).toBeTruthy();
  });
});

describe("the API reads a 429 as a limit, not a failure", () => {
  const reply = (status: number, body: unknown) =>
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status })));

  it("the Overview's lots_per_day carries whether the visitor is signed in", async () => {
    reply(429, { detail: { error: "lots_per_day", limit: 100, resets_at: "2026-12-11T00:00:00-06:00", signed_in: false } });
    expect(await fetchProfileOverview({ address: "1601 N Milwaukee Ave" })).toEqual({ limited: { kind: "day", signedIn: false } });
  });

  it("a burst refusal is its own kind", async () => {
    reply(429, { detail: { error: "too_many_requests", retry_after_s: 30 } });
    expect(await fetchProfileOverview({ address: "1601 N Milwaukee Ave" })).toEqual({ limited: { kind: "burst", signedIn: false } });
  });

  it("a dot preview's 429 is `limited`, a 500 still `failed`", async () => {
    reply(429, { detail: { error: "too_many_previews", retry_after_s: 40 } });
    expect(await discoveryOutlineRow("1431325001", "lot_size")).toEqual({ status: "limited" });
    reply(500, {});
    expect(await discoveryOutlineRow("1431325001", "lot_size")).toEqual({ status: "failed" });
  });
});
