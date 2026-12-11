import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

/**
 * The site's local release gates (decision Items 75–76; the only UI since Phase 10), beside the overflow audit:
 *   - Playwright axe (WCAG 2 A/AA, color contrast included) on every route, light and dark;
 *   - Spanish at 360 px: no horizontal overflow and the Spanish strings on screen;
 *   - a keyboard walkthrough: Tab reaches the side panel, the tools, the tabs; the Ask drawer opens and
 *     closes from the keyboard and focus returns to Ask.
 * Needs the dev stack (vite :5173 + backend :8001). No question is ever sent to the analyst.
 */

const ROUTES = [
  { id: "search", path: "/scorecard" },
  { id: "profile", path: "/scorecard?address=1601%20N%20Milwaukee%20Ave", ready: "answer-sentence" },
  { id: "discovery", path: "/discovery" },
  // Phase 8: the landing, the signed-in home (sign-in is off locally, so "/" is the home), the full chat page.
  { id: "landing", path: "/?landing=1", ready: "landing" },
  { id: "home", path: "/", ready: "home" },
  { id: "chat", path: "/chat", ready: "chat-page" },
  // Phase 9: Saved (sign-in is off locally, so these are the account's lots).
  { id: "saved", path: "/saved", ready: "saved" },
  // Settings (design B): two sections, with sign-in off locally (no sign-in methods or delete there).
  { id: "settings-plan", path: "/settings/plan", ready: "settings-plan" },
  { id: "settings-preferences", path: "/settings/preferences", ready: "settings-preferences" },
  // Billing (Item 123): the new Pricing page.
  { id: "pricing", path: "/pricing", ready: "pricing" },
  // Phase 10: the pages that were old-UI only.
  { id: "about", path: "/about", ready: "about" },
  { id: "privacy", path: "/privacy", ready: "privacy" },
  { id: "data-terms", path: "/data-terms", ready: "data-terms" },
  { id: "not-found", path: "/no-such-page", ready: "not-found" },
  // /admin redesigned (owner's review 2026-11-17): sign-in is off locally, so the stand-in account is an admin.
  { id: "admin", path: "/admin", ready: "admin-overview-tiles" },
  { id: "admin-code", path: "/admin/code", ready: "code-currency" },
  { id: "admin-corrections", path: "/admin/corrections", ready: "corrections-section" },
  { id: "admin-access", path: "/admin/access", ready: "early-access" },
];

async function open(page: Page, path: string, ready?: string) {
  await page.goto(path, { waitUntil: "domcontentloaded" });
  if (ready) await page.getByTestId(ready).waitFor({ timeout: 90_000 });
  // The first `.ui-next` can be the sign-in overlay's empty wrapper (Item 121), zero height on a phone: wait for a
  // visible one.
  else await page.locator(".ui-next:visible").first().waitFor();
  await page.waitForTimeout(800);
}

async function axe(page: Page) {
  const result = await new AxeBuilder({ page })
    .include(".ui-next")
    .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
    // The map canvas and Mapbox's own controls are third-party.
    .exclude(".mapboxgl-map")
    .exclude(".maplibregl-map")
    .analyze();
  return result.violations.map((v) => `${v.id} (${v.impact}): ${v.nodes.slice(0, 3).map((n) => n.target.join(" ")).join(" | ")}`);
}

for (const scheme of ["light", "dark"] as const) {
  for (const route of ROUTES) {
    test(`axe ${scheme}: ${route.id}`, async ({ page }, testInfo) => {
      test.skip(testInfo.project.name !== "Pixel 3", "axe runs once, on one device");
      await page.emulateMedia({ colorScheme: scheme });
      await open(page, route.path, route.ready);
      expect(await axe(page)).toEqual([]);
      if (route.id === "profile") {
        await page.getByRole("tab", { name: "Build" }).click();
        await page.waitForTimeout(300);
        expect(await axe(page)).toEqual([]);
      }
    });
  }
}

test("Spanish at 360 px: no overflow, Spanish on screen", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "Galaxy S24", "the 360 px device");
  await page.addInitScript(() => localStorage.setItem("urbanlayer-language", "es"));
  for (const route of ROUTES) {
    await open(page, route.path, route.ready);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, `${route.id} overflow`).toBeLessThanOrEqual(1);
    await expect(page.getByRole("button", { name: "Abrir menú" }).first()).toBeVisible();
    if (route.id === "profile") {
      await page.getByRole("tab", { name: "Construir" }).click();
      await page.waitForTimeout(300);
      const after = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect(after, "Build tab overflow (es)").toBeLessThanOrEqual(1);
    }
  }
});

test("keyboard walkthrough of the Profile", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "Pixel 3", "once");
  await page.setViewportSize({ width: 1280, height: 800 });
  await open(page, ROUTES[1].path, ROUTES[1].ready);
  const ask = page.getByTestId("tool-ask-top");
  // Ask reads the whole Profile, so it turns on once every part has answered (Item 89).
  await expect(ask).toBeEnabled({ timeout: 90_000 });
  await ask.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("ask-drawer")).toBeVisible();
  await expect(page.getByLabel("Your question")).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("ask-drawer")).toBeHidden();
  await expect(ask).toBeFocused();
  await page.getByRole("tab", { name: "Overview" }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: "Build" })).toHaveAttribute("aria-selected", "true");
  // Tab from the top of a fresh load reaches the side panel's destinations before the page.
  await open(page, "/scorecard");
  const seen: string[] = [];
  for (let i = 0; i < 8; i++) {
    await page.keyboard.press("Tab");
    seen.push(await page.evaluate(() => document.activeElement?.getAttribute("aria-label") || document.activeElement?.textContent?.trim() || ""));
  }
  expect(seen.join(" | ")).toMatch(/Home.*Search.*Discovery.*Chat/);
});

// Progressive loading (decision Items 82, 89): the Overview part is held back so the first screen can be checked,
// then released; a late part is held so its waiting line can be checked. The map must survive every swap (same
// canvas), the figures must not jump, and the tools that read the whole Profile turn on once every part is in.
test("first screen, then the Overview, then the late parts: axe, no overflow, one map", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "Galaxy S24", "the 360 px device");
  let release: () => void = () => {};
  const held = new Promise<void>((r) => { release = r; });
  let releaseLate: () => void = () => {};
  const heldLate = new Promise<void>((r) => { releaseLate = r; });
  await page.route(/\/api\/profile\/overview\?/, async (route) => { await held; await route.continue(); });
  await page.route(/\/api\/profile\/part\/activity\?/, async (route) => { await heldLate; await route.continue(); });
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.goto(ROUTES[1].path, { waitUntil: "domcontentloaded" });
    await page.getByTestId("first-sentence").waitFor({ timeout: 60_000 });
    await page.waitForTimeout(500);
    expect(await axe(page), `axe ${scheme}`).toEqual([]);
  }
  await expect(page.getByTestId("still-checking")).toBeVisible();
  await expect(page.getByTestId("tool-ask-top")).toBeDisabled();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, "first screen overflow").toBeLessThanOrEqual(1);
  const floor = (await page.getByTestId("first-sentence").textContent())?.match(/up to ([\d,]+) sq ft of floor area/)?.[1];
  await page.evaluate(() => { const c = document.querySelector<HTMLCanvasElement>('[data-testid="map-band"] canvas'); if (c) c.dataset.probe = "first"; });
  release();
  await page.getByTestId("answer-sentence").waitFor({ timeout: 90_000 });
  expect(await page.evaluate(() => document.querySelector<HTMLCanvasElement>('[data-testid="map-band"] canvas')?.dataset.probe)).toBe("first");
  // The Overview is in; the held part is named while it waits, and the whole-Profile tools wait with it.
  await expect(page.getByTestId("parts-waiting")).toContainText("crime, 311 and building violations");
  await expect(page.getByTestId("tool-ask-top")).toBeDisabled();
  expect(await axe(page), "axe with parts waiting").toEqual([]);
  releaseLate();
  await expect(page.getByTestId("tool-ask-top")).toBeEnabled({ timeout: 90_000 });
  await expect(page.getByTestId("parts-waiting")).toHaveCount(0);
  expect(await page.evaluate(() => document.querySelector<HTMLCanvasElement>('[data-testid="map-band"] canvas')?.dataset.probe)).toBe("first");
  const after = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(after, "complete profile overflow").toBeLessThanOrEqual(1);
  await page.getByRole("tab", { name: "Build" }).click();
  if (floor) await expect(page.getByText(`${floor} sq ft allowed`, { exact: false }).first()).toBeVisible();
});

// The Money tab (decision Item 99): its late block waits in its own outline while `money` is held, the map is the
// same canvas after the switch (one persistent map), and the tab passes axe in both themes with nothing overflowing.
test("Money tab: late sales outline, same map, axe light and dark, no overflow", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "Galaxy S24", "the 360 px device");
  let releaseMoney: () => void = () => {};
  const heldMoney = new Promise<void>((r) => { releaseMoney = r; });
  await page.route(/\/api\/profile\/part\/money\?/, async (route) => { await heldMoney; await route.continue(); });
  await open(page, ROUTES[1].path, ROUTES[1].ready);
  await page.evaluate(() => { const c = document.querySelector<HTMLCanvasElement>('[data-testid="map-band"] canvas'); if (c) c.dataset.probe = "overview"; });
  await page.getByRole("tab", { name: "Money" }).click();
  await expect(page.getByTestId("money-sentence")).toBeVisible();
  await expect(page.getByText("Checking nearby sales…").first()).toBeVisible();
  releaseMoney();
  await expect(page.getByText("Checking nearby sales…")).toHaveCount(0, { timeout: 90_000 });
  expect(await page.evaluate(() => document.querySelector<HTMLCanvasElement>('[data-testid="map-band"] canvas')?.dataset.probe)).toBe("overview");
  await expect(page.getByTestId("search-again")).toBeVisible();
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.waitForTimeout(400);
    expect(await axe(page), `axe ${scheme}`).toEqual([]);
  }
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, "money overflow").toBeLessThanOrEqual(1);
});

// The Neighborhood tab (decision Item 102): its late blocks wait in their own outline while `activity` is held, the
// map is the same canvas after the switch, the phone jump links stick under the tab bar and jump to a block, and
// the tab passes axe in both themes with nothing overflowing.
test("Neighborhood tab: late outlines, same map, jump links, axe light and dark, no overflow", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "Galaxy S24", "the 360 px device");
  let release: () => void = () => {};
  const held = new Promise<void>((r) => { release = r; });
  await page.route(/\/api\/profile\/part\/activity\?/, async (route) => { await held; await route.continue(); });
  await open(page, ROUTES[1].path, ROUTES[1].ready);
  await page.evaluate(() => { const c = document.querySelector<HTMLCanvasElement>('[data-testid="map-band"] canvas'); if (c) c.dataset.probe = "overview"; });
  await page.getByRole("tab", { name: "Neighborhood" }).click();
  await expect(page.getByTestId("nb-sentence")).toBeVisible();
  await expect(page.getByText("Checking building permits…").first()).toBeVisible();
  await expect(page.getByText("Checking schools…").first()).toBeVisible();
  release();
  await expect(page.getByText("Checking building permits…")).toHaveCount(0, { timeout: 90_000 });
  expect(await page.evaluate(() => document.querySelector<HTMLCanvasElement>('[data-testid="map-band"] canvas')?.dataset.probe)).toBe("overview");
  const jump = page.getByTestId("nb-jump");
  await expect(jump).toBeVisible();
  await jump.getByRole("button", { name: "Schools" }).click();
  await expect.poll(async () => page.evaluate(() => {
    const s = document.getElementById("nb-schools")!.getBoundingClientRect().top;
    const nav = document.querySelector('[data-testid="nb-jump"]')!.getBoundingClientRect().bottom;
    return s >= nav - 8 && s < window.innerHeight / 2;
  }), { timeout: 5000 }).toBe(true);
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.waitForTimeout(400);
    expect(await axe(page), `axe ${scheme}`).toEqual([]);
  }
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, "neighborhood overflow").toBeLessThanOrEqual(1);
});

// The History tab (decision Item 103): the City's permits and violations wait in their own place while `history` is
// held (the Overview's sales show at once), the map is the same canvas after the switch, the kind chips filter the
// list, and the tab passes axe in both themes with nothing overflowing.
test("History tab: late sources in place, same map, kind chips, axe light and dark, no overflow", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "Galaxy S24", "the 360 px device");
  let release: () => void = () => {};
  const held = new Promise<void>((r) => { release = r; });
  await page.route(/\/api\/profile\/part\/history\?/, async (route) => { await held; await route.continue(); });
  await open(page, ROUTES[1].path, ROUTES[1].ready);
  await page.evaluate(() => { const c = document.querySelector<HTMLCanvasElement>('[data-testid="map-band"] canvas'); if (c) c.dataset.probe = "overview"; });
  await page.getByRole("tab", { name: "History" }).click();
  await expect(page.getByTestId("history-sentence")).toBeVisible();
  await expect(page.getByText("Checking City permits…").first()).toBeVisible();
  release();
  await expect(page.getByText("Checking City permits…")).toHaveCount(0, { timeout: 90_000 });
  expect(await page.evaluate(() => document.querySelector<HTMLCanvasElement>('[data-testid="map-band"] canvas')?.dataset.probe)).toBe("overview");
  const appeals = page.getByTestId("history-kinds").getByRole("button", { name: /Tax appeals/ });
  await expect(appeals).toHaveAttribute("aria-pressed", "false");
  await appeals.click();
  await expect(appeals).toHaveAttribute("aria-pressed", "true");
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.waitForTimeout(400);
    expect(await axe(page), `axe ${scheme}`).toEqual([]);
  }
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, "history overflow").toBeLessThanOrEqual(1);
});

test("Discovery: a search, matches on the map as outlines, the list, axe light and dark, no overflow", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "Galaxy S24", "the 360 px device");
  await open(page, ROUTES[2].path);
  const canvas = page.locator('[data-testid="explore-map"] canvas');
  await canvas.waitFor({ timeout: 30_000 });
  await canvas.evaluate((c) => { (c as HTMLCanvasElement).dataset.probe = "explore"; });
  // A quick filter in Explore asks the server about the view; nothing is evaluated in the page.
  const search = page.waitForRequest((r) => r.url().includes("/api/discovery/search") && r.method() === "POST");
  // The first quick filter is physically empty land since Item 110, not the tax class.
  await page.getByTestId("quick-filters").getByRole("button", { name: "Empty land" }).click();
  expect((await search).postDataJSON().userFilters.empty_land).toEqual({ kind: "flag", value: true });
  await page.getByTestId("quick-filters").getByRole("button", { name: "Empty land" }).click();
  // A goal: the list in the sheet over the map, the same canvas, matches handed to the map as outlines.
  const goal = page.waitForResponse((r) => r.url().includes("/api/discovery/search") && r.request().postDataJSON()?.includeAreaCounts === true);
  // On a phone the goals are in the sheet over the map: open it, pick the first goal.
  await page.getByTestId("phone-sheet").getByRole("button", { name: "Show more of the list" }).click();
  await page.getByTestId("goals").getByRole("button").first().click();
  const body = await (await goal).json();
  expect(body.areaCounts).toBeTruthy();
  await expect(page.getByTestId("next-results").getByRole("button").first()).toBeVisible({ timeout: 30_000 });
  expect(await canvas.evaluate((c) => (c as HTMLCanvasElement).dataset.probe)).toBe("explore");
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.waitForTimeout(400);
    expect(await axe(page), `axe ${scheme}`).toEqual([]);
  }
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, "discovery overflow").toBeLessThanOrEqual(1);
  // A filter group opens as a sheet of plain choices with a live count.
  await page.getByTestId("filter-bar").getByRole("button", { name: /Zoning/ }).click();
  await expect(page.getByTestId("group-panel").getByText("How big it can be")).toBeVisible();
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.waitForTimeout(300);
    expect(await axe(page), `axe ${scheme}, zoning panel`).toEqual([]);
  }
});

// The lot in the phone sheet (decision Item 129 §1, PR 2): at 360 px a tapped lot opens in Discovery's own bottom sheet
// (the address, ×, figures, 44 px buttons), not the floating card; dragging the handle down closes it and the sheet goes
// back to its peek. 1601 N Milwaukee Ave, framed at its index point, sits in the middle of the map.
test("Discovery: a tapped lot opens in the phone sheet, drag down closes it, axe light and dark", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "Galaxy S24", "the 360 px device");
  await open(page, "/discovery?at=41.91085,-87.67777,18.00z");
  const canvas = page.locator('[data-testid="explore-map"] canvas');
  await canvas.waitFor({ timeout: 30_000 });
  await page.waitForTimeout(2500); // the lot tiles
  const sheet = page.getByTestId("phone-sheet");
  await expect(sheet).toHaveAttribute("data-state", "peek");
  const box = (await canvas.boundingBox())!;
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  await expect(sheet).toHaveAttribute("data-state", "lot");
  await expect(page.getByTestId("lot-sheet-title")).toHaveText("1601 N Milwaukee Ave", { timeout: 15_000 });
  await expect(page.getByTestId("lot-card")).toHaveCount(0);
  for (const id of ["lot-card-open", "lot-card-street-view", "lot-card-google-maps"]) {
    expect((await page.getByTestId(id).boundingBox())!.height, id).toBeGreaterThanOrEqual(44);
  }
  // The sheet sits at the height of its content, below the lot it opened for.
  const sheetBox = (await sheet.boundingBox())!;
  expect(sheetBox.height).toBeLessThan(box.height * 0.6);
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.waitForTimeout(300);
    expect(await axe(page), `axe ${scheme}, lot sheet`).toEqual([]);
  }
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, "lot sheet overflow").toBeLessThanOrEqual(1);
  // Drag the handle down past 30 px: the lot closes and the peek is back.
  const handle = (await page.getByTestId("lot-sheet-handle").boundingBox())!;
  await page.mouse.move(handle.x + handle.width / 2, handle.y + handle.height / 2);
  await page.mouse.down();
  await page.mouse.move(handle.x + handle.width / 2, handle.y + 80, { steps: 5 });
  await page.mouse.up();
  await expect(sheet).toHaveAttribute("data-state", "peek");
  // × closes it too.
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  await expect(sheet).toHaveAttribute("data-state", "lot");
  await page.getByTestId("lot-sheet-close").click();
  await expect(sheet).toHaveAttribute("data-state", "peek");
});

// Suggest a correction (decision Item 129 §1, PR 3): the pencil beside the lot sheet's × opens the form over the whole
// screen; Stories focuses a number field; Send posts the report (CSRF like every POST), the sheet closes, a toast says
// thanks at the top and the pencil is a check. axe on the open form in both themes, no overflow.
test("Discovery: suggest a correction from the phone's lot sheet, axe light and dark", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "Galaxy S24", "the 360 px device");
  await open(page, "/discovery?at=41.91085,-87.67777,18.00z");
  const canvas = page.locator('[data-testid="explore-map"] canvas');
  await canvas.waitFor({ timeout: 30_000 });
  await page.waitForTimeout(2500);
  const box = (await canvas.boundingBox())!;
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  await expect(page.getByTestId("lot-sheet-title")).toHaveText("1601 N Milwaukee Ave", { timeout: 15_000 });
  await page.getByTestId("correction-open").click();
  const form = page.getByTestId("correction-dialog");
  await expect(form.getByText("What's wrong with this building?")).toBeVisible();
  await expect(form.getByTestId("correction-send")).toBeDisabled();
  await form.getByRole("button", { name: "Stories" }).click();
  await expect(form.getByTestId("correction-stories")).toBeFocused();
  await page.keyboard.type("3");
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.waitForTimeout(400);
    expect(await axe(page), `axe ${scheme}, correction form`).toEqual([]);
  }
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, "correction form overflow").toBeLessThanOrEqual(1);
  const sent = page.waitForResponse((r) => r.url().includes("/api/discovery/corrections") && r.request().method() === "POST");
  await form.getByTestId("correction-send").click();
  const resp = await sent;
  expect(resp.status()).toBe(201);
  expect(resp.request().postDataJSON()).toEqual({ pin: "1431332018", kinds: ["stories"], stories: 3 });
  await expect(form).toHaveCount(0);
  await expect(page.getByTestId("toast")).toContainText("Thanks, we'll review it.");
  await expect(page.getByTestId("correction-sent")).toBeVisible();
});

// Land in use (M5, decision Item 112): the Lot group offers surface parking beside empty land; turning it on asks the
// server (never evaluated here) and the panel passes axe in both themes.
test("Discovery: the Lot group's surface parking toggle, axe light and dark", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "Galaxy S24", "the 360 px device");
  await open(page, ROUTES[2].path);
  await page.getByTestId("filter-bar").getByRole("button", { name: /^Lot/ }).click();
  const panel = page.getByTestId("group-panel");
  await expect(panel.getByText("Surface parking", { exact: true })).toBeVisible();
  const count = page.waitForRequest((r) => r.url().includes("/api/discovery/search") && r.method() === "POST"
    && !!r.postDataJSON()?.userFilters?.surface_parking);
  await panel.getByText("Only surface parking").click();
  expect((await count).postDataJSON().userFilters.surface_parking).toEqual({ kind: "flag", value: true });
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.waitForTimeout(300);
    expect(await axe(page), `axe ${scheme}, lot panel`).toEqual([]);
  }
});

// Phone layout (owner's review of M5, 2026-11-12): the filter groups are one scrolling row, and the key has a visible
// close and folds when the map is touched.
test("Discovery on a phone: one row of filter groups, a key that folds", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "Galaxy S24", "the 360 px device");
  await open(page, ROUTES[2].path);
  const tops = await page.getByTestId("filter-groups").getByRole("button").evaluateAll((els) => [...new Set(els.map((e) => Math.round(e.getBoundingClientRect().top)))]);
  expect(tops.length, "filter groups on one row").toBe(1);
  const key = page.getByTestId("measure-key");
  // The key sits below the quick filters, not over them.
  const chips = (await page.getByTestId("quick-filters").boundingBox())!;
  const keyBox = (await key.boundingBox())!;
  expect(keyBox.y).toBeGreaterThanOrEqual(chips.y + chips.height);
  expect(keyBox.x + keyBox.width, "key at the right").toBeGreaterThan(chips.x + chips.width - 24);
  await key.getByRole("button", { name: "Color lots by" }).click();
  await expect(key.getByRole("button", { name: "Hide the key" })).toBeVisible();
  await expect(page.locator("#nx-measure")).toBeVisible();
  // A tap on open map (below the key, above the sheet).
  const box = (await page.locator('[data-testid="explore-map"]').boundingBox())!;
  await page.mouse.click(box.x + 40, box.y + box.height * 0.6);
  await expect(page.locator("#nx-measure")).toBeHidden();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, "discovery overflow").toBeLessThanOrEqual(1);
});

// 3D (M6, decision Item 106): the phone's map band has no 3D button; the expanded map does, and its controls are
// labeled and pass axe in both themes. Build opens in 3D. Skipped when the server has no building tiles.
test("3D: phone band flat, expanded map 3D with turn, tilt and reset, axe light and dark", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "Galaxy S24", "the 360 px device");
  await open(page, ROUTES[1].path, ROUTES[1].ready);
  await page.getByRole("tab", { name: "Build" }).click();
  await expect(page.getByTestId("map-3d-toggle")).toHaveCount(0);
  await page.getByTestId("map-focus").click();
  const toggle = page.getByTestId("map-3d-toggle");
  test.skip((await toggle.count()) === 0, "no building tiles on this server");
  await expect(toggle).toHaveAttribute("aria-pressed", "true");
  for (const key of ["turnLeft", "turnRight", "tiltMore", "tiltLess", "reset"]) await expect(page.getByTestId(`map-3d-${key}`)).toBeVisible();
  // Build raises the illustrative zoning mass and labels it (1601 N Milwaukee: B3-2, FAR 2.2).
  await expect(page.getByTestId("map-mass-label")).toBeVisible();
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.waitForTimeout(400);
    expect(await axe(page), `axe ${scheme}`).toEqual([]);
  }
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-pressed", "false");
  await expect(page.getByTestId("map-3d-reset")).toHaveCount(0);
  await expect(page.getByTestId("map-mass-label")).toHaveCount(0);
});

test("Phase 8: chat doors from / open the new chat page; the landing's bar stays pinned; the home saves a lot", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "Pixel 3", "runs once, on one device");
  // A chat door keeps its parameters on the way to /chat. No question is sent.
  await open(page, "/?ask=1", "chat-page");
  expect(new URL(page.url()).pathname).toBe("/chat");
  await expect(page.getByRole("heading", { name: "What do you want to know?" })).toBeVisible();

  // The landing's address bar is on screen at the top and after scrolling to the footer.
  await open(page, "/?landing=1", "landing");
  const bar = page.getByTestId("landing-bar");
  await expect(bar).toBeInViewport();
  await page.locator("footer").scrollIntoViewIfNeeded();
  await expect(bar).toBeInViewport();

  // The home: a recent lot saved with its bookmark appears under Saved lots.
  await page.evaluate(() => localStorage.setItem("urbanlayer-next-recent-lots:v1", JSON.stringify([
    { key: "pin:13264210060000", address: "2541 N Spaulding Ave", pin: "13264210060000", zone: "RS-3", area: "Logan Square", outline: null, at: Date.now(), lat: 41.92776, lon: -87.71049 },
  ])));
  await open(page, "/", "home");
  // Saved lives in the account now (Item 119, sign-in off locally): a lot saved by an earlier run is unsaved first.
  const recentCard = page.getByTestId("home-recent");
  const already = recentCard.getByRole("button", { name: "Remove 2541 N Spaulding Ave from saved" });
  if (await already.count()) {
    await already.click();
    await expect(recentCard.getByRole("button", { name: "Save 2541 N Spaulding Ave" })).toBeVisible();
  }
  await recentCard.getByRole("button", { name: "Save 2541 N Spaulding Ave" }).click();
  await expect(page.getByTestId("home-saved").getByText("2541 N Spaulding Ave")).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(1);
});

test("Phase 9: Saved lists the lot saved on the home, keeps a note, and a Discovery search saves and reopens", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "Pixel 3", "runs once, on one device");
  // Sign-in is off locally: the account is the development user's, so a lot saved on the home is in Saved.
  await page.goto("/", { waitUntil: "domcontentloaded" });
  await page.evaluate(() => localStorage.setItem("urbanlayer-next-recent-lots:v1", JSON.stringify([
    { key: "pin:13264150210000", address: "2611 N Sawyer Ave", pin: "13264150210000", zone: "RS-3", area: "Logan Square", outline: null, at: Date.now(), lat: 41.92879, lon: -87.70916 },
  ])));
  await open(page, "/", "home");
  const save = page.getByTestId("home-recent").getByRole("button", { name: "Save 2611 N Sawyer Ave" });
  if (await save.count()) await save.click();
  await open(page, "/saved", "saved");
  const card = page.getByTestId("saved-lot").filter({ hasText: "2611 N Sawyer Ave" });
  await expect(card).toBeVisible();
  // A private note, kept after a reload.
  const note = `Ask about the coach house ${Date.now() % 1000}`;
  await card.getByTestId("saved-note").click();
  await card.getByTestId("saved-note-input").fill(note);
  await card.getByTestId("saved-note-save").click();
  await expect(card.getByTestId("saved-note")).toContainText(note);
  await open(page, "/saved", "saved");
  await expect(page.getByTestId("saved-lot").filter({ hasText: "2611 N Sawyer Ave" }).getByTestId("saved-note")).toContainText(note);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(1);

  // Discovery: run a goal, save the search, find it under Searches, open it again.
  await open(page, "/discovery");
  // On a phone the goals are in the sheet over the map: open it, pick the first goal.
  await page.getByTestId("phone-sheet").getByRole("button", { name: "Show more of the list" }).click();
  await page.getByTestId("goals").getByRole("button").first().click();
  await page.getByTestId("save-search").click();
  await page.getByTestId("save-search-form").getByRole("button", { name: "Save" }).click();
  await expect(page.getByTestId("search-saved")).toBeVisible();
  await open(page, "/saved?tab=searches", "saved");
  const search = page.getByTestId("saved-search").first();
  await expect(search.getByTestId("saved-search-news")).not.toHaveText("Checking what changed…");
  await search.getByTestId("saved-search-open").click();
  await expect(page.getByTestId("search-summary")).toBeVisible({ timeout: 30_000 });
  expect(new URL(page.url()).pathname).toBe("/discovery");
});

test("Phase 9 quotas: the count near the end, and the refusal's words, with the server's replies stubbed", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "Pixel 3", "runs once, on one device");
  // No model runs: /api/usage and /chat answer from here, the way the server does (Item 120).
  await page.route("**/api/usage", (r) => r.fulfill({ json: { plan: "free", used: 46, limit: 50, resets_on: "2026-12-01", pro_limit: 200 } }));
  await page.route("**/chat", (r) => r.request().method() === "POST"
    ? r.fulfill({ status: 429, json: { detail: { error: "quota", plan: "free", limit: 50, used: 50, resets_on: "2026-12-01", pro_limit: 200 } } })
    : r.continue());
  await open(page, "/chat", "chat-page");
  const box = page.getByTestId("chat-box");
  await box.fill("Can I build a 3-flat at 2541 N Spaulding Ave?");
  await box.press("Enter");
  // The refused question leaves no empty chat behind: the page is a new chat again, saying why.
  await expect(page.getByTestId("chat-limit-empty")).toContainText("They come back on December 1");
  await expect(page.getByTestId("chat-box")).toBeDisabled();
  await expect(page.getByText("Can I build a 3-flat at 2541 N Spaulding Ave?")).toHaveCount(0);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(1);
});

// Phase 9 identity (Item 121): the chooser offers Google, Apple and Microsoft with their own marks, passes axe in
// both themes and fits a phone; a round trip's result shows once and leaves the address bar. The server's replies
// about who is signed in and which methods exist are stubbed, so this runs on any local stack.
test("Phase 9 identity: the sign-in chooser and the result notice, axe light and dark, no overflow", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "Pixel 3", "runs once, on one device");
  await page.route("**/api/auth/me", (r) => r.fulfill({ json: { authenticated: false, auth_required: true, user: null, can_refresh: false } }));
  await page.route("**/api/auth/providers", (r) => r.fulfill({ json: { providers: [
    { id: "google", test: false }, { id: "apple", test: false }, { id: "microsoft", test: false }] } }));
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await open(page, "/saved", "saved");
    await page.getByTestId("saved").getByRole("button", { name: "Sign in" }).first().click();
    const chooser = page.getByRole("dialog", { name: "Sign in to UrbanLayer" });
    await expect(chooser).toBeVisible();
    await expect(chooser.getByRole("button", { name: /^Continue with / })).toHaveText([
      "Continue with Google", "Continue with Apple", "Continue with Microsoft"]);
    expect(await axe(page), `axe ${scheme}, chooser`).toEqual([]);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(1);
    await page.keyboard.press("Escape");
    await expect(chooser).toHaveCount(0);
  }
  await page.goto("/?landing=1&link=taken&provider=apple", { waitUntil: "domcontentloaded" });
  await expect(page.getByTestId("auth-notice")).toContainText("signs in to a different UrbanLayer account");
  await expect.poll(() => new URL(page.url()).search).not.toContain("link=");
  expect(await axe(page), "axe, notice").toEqual([]);
});

// Phase 9 billing (Item 123): Pricing's yearly choice goes to checkout with only the interval, and Settings → Plan's
// paid states read Stripe's stored state. The server's replies are stubbed (no Stripe call), so this runs anywhere.
test("Phase 9 billing: Pricing yearly checkout, the Plan's Pro states, axe light and dark, no overflow", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "Pixel 3", "runs once, on one device");
  const base = {
    tier: "premium", plan: "pro", source: "stripe", status: "active", interval: "year", renews_on: "2027-11-13", ends_on: null,
    past_due: false, subscription_active: true, can_manage: true, comp_until: null, purchases_enabled: true,
  };
  let sub: Record<string, unknown> = base;
  let checkoutBody: unknown = null;
  await page.route("**/api/payments/status", (r) => r.fulfill({ json: { reports: false, subscriptions: true } }));
  await page.route("**/api/subscription", (r) => r.fulfill({ json: sub }));
  await page.route("**/api/billing/checkout", (r) => {
    checkoutBody = r.request().postDataJSON();
    return r.fulfill({ json: { url: "/pricing?stubbed=stripe" } });
  });

  await open(page, "/pricing", "pricing");
  await expect(page.getByTestId("pricing-year-price")).toHaveText("$199");
  const getPro = page.getByTestId("pricing-get-pro-year");
  if (await getPro.count()) {  // sign-in off locally: the stand-in account is an admin, which has no checkout
    await getPro.click();
    await expect.poll(() => page.url()).toContain("stubbed=stripe");
    expect(checkoutBody).toMatchObject({ interval: "year", origin: "pricing" });
  }

  for (const [label, state] of [["renewing", base], ["ending", { ...base, renews_on: null, ends_on: "2026-12-13" }],
    ["past due", { ...base, status: "past_due", past_due: true }]] as const) {
    sub = state;
    for (const scheme of ["light", "dark"] as const) {
      await page.emulateMedia({ colorScheme: scheme });
      await open(page, "/settings/plan", "settings-plan");
      await expect(page.getByTestId("settings-plan")).toContainText(label === "renewing" ? "Manage billing" : label === "ending" ? "Keep Pro" : "Update your card");
      expect(await axe(page), `axe ${scheme}, ${label}`).toEqual([]);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      expect(overflow).toBeLessThanOrEqual(1);
    }
  }
});

// Phase 10: a shared conversation (/s/:token) opens read only on the chat page: no composer, no chat list, the
// "Start your own" door; axe light and dark. The share is stubbed: no question is sent.
test("Phase 10: a shared link opens read only", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "Pixel 3", "once");
  await page.route(/\/api\/share\/tok123\/changes/, (r) => r.fulfill({ json: {} }));
  await page.route(/\/api\/share\/tok123$/, (r) => r.fulfill({ json: {
    id: "c1", title: "RT-4 on a standard lot", created_at: 1794312000000, updated_at: 1794312005000,
    messages: [
      { role: "user", content: "How many units does RT-4 allow on a 25 by 125 lot?", created_at: 1794312000000 },
      { role: "assistant", content: "RT-4 allows one unit per 1,000 square feet of lot area, so a 3,125 square foot lot holds 3 units.", created_at: 1794312005000 },
    ],
  } }));
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await open(page, "/s/tok123", "chat-shared-note");
    await expect(page.getByText("A shared conversation, read only.")).toBeVisible();
    await expect(page.getByTestId("chat-list")).toHaveCount(0);
    await expect(page.getByLabel("Ask a follow-up")).toHaveCount(0);
    expect(await axe(page), `axe ${scheme}`).toEqual([]);
  }
  // A token the server doesn't know: the fresh chat says so instead of opening silently (Phase 11).
  await page.route(/\/api\/share\/nosuch$/, (r) => r.fulfill({ status: 404, json: { detail: "Not found" } }));
  await open(page, "/s/nosuch", "chat-share-unavailable");
  await expect(page.getByText("This shared chat isn't available.")).toBeVisible();
  await expect(page).toHaveURL(/\/chat$/);
  expect(await axe(page), "axe unavailable").toEqual([]);
});

// Deep analysis (Item 124): the sixth tab, with the server's entitlement and analysis replies stubbed (the analysis
// itself is the report's data path, slow cold; its rules are backend-tested). The free state offers one button and
// claims nothing by opening; the open state leads with the most you can pay, the projects' rings and the stress grid;
// the map is the same canvas; axe in both themes; nothing overflows at 360 px.
test("Deep analysis tab: the free button, then the analysis, same map, axe light and dark, no overflow", async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== "Galaxy S24", "the 360 px device");
  const A = (value: number, low: number, high: number, source: string) => ({ value, low, high, unit: "x", source, as_of: "2026" });
  const analysis = {
    pin: "14331030110000", address: "1601 N MILWAUKEE AVE", approximate: false, envelope: null, partial_failures: [],
    inputs: {
      lot: { land_sqft: 3350, far: 2, max_height_ft: 45, units_allowed: 8, lot_area_per_unit: 400, footprint_sqft: null },
      last_sale: { price: 1_207_000, date: "2023-05-01", deed_type: "WARRANTY" },
      area_sales: { condo: { median: 605_000, n: 900, year: "2025" } },
      rents: { census: { "2_bedrooms": { estimate: 3084, moe: 487, scope: "tract" } }, hud: null, acs_period: "2020–2024" },
      tax: { effective_rate: 0.0201, tax_year: 2024, current_bill: 23024 },
      assumptions: {
        build_cost_sqft: A(250, 200, 275, "builders_reported"), soft_cost_pct: A(0.18, 0.15, 0.25, "terner_2024"),
        loan_to_cost: A(0.65, 0.6, 0.75, "lenders_2026"), loan_rate: A(0.09, 0.0775, 0.1175, "lenders_2026"),
        build_months: A(14, 10, 24, "lenders_2026"), selling_pct: A(0.06, 0.04, 0.08, "common_practice"),
        profit_on_cost: A(0.2, 0.15, 0.25, "developer_rule"), vacancy_pct: A(0.05, 0.03, 0.08, "common_practice"),
        opex_pct: A(0.3, 0.25, 0.4, "common_practice"), cap_rate: A(0.0625, 0.055, 0.07, "chicago_brokers_2026"),
        target_yield: A(0.0775, 0.07, 0.09, "spread_rule"),
      },
      floor_ft: 11,
    },
  };
  let claimed = false;
  await page.route("**/api/entitlements", (r) => r.fulfill({ json: {
    signed_in: true, deep_analysis: { unlimited: false, free_left: claimed ? 0 : 1, free_pin: claimed ? analysis.pin : null, free_address: null } } }));
  await page.route("**/api/entitlements/deep-analysis", (r) => { claimed = true; return r.fulfill({ json: { ok: true, pin: analysis.pin, unlimited: false } }); });
  await page.route(/\/api\/deep-analysis\/project/, (r) => r.fulfill({ json: { pin: analysis.pin, project: null, numbers: null, step: 0 } }));
  await page.route(/\/api\/deep-analysis\?/, (r) => r.fulfill({ json: analysis }));

  await open(page, ROUTES[1].path, ROUTES[1].ready);
  await page.evaluate(() => { const c = document.querySelector<HTMLCanvasElement>('[data-testid="map-band"] canvas'); if (c) c.dataset.probe = "overview"; });
  await expect(page.locator('[data-tile="deep"]')).toContainText("1 free");
  await page.getByRole("tab", { name: "Deep analysis" }).click();
  const claim = page.getByTestId("deep-claim");
  await expect(claim).toBeVisible();
  expect(claimed, "opening the tab claims nothing").toBe(false);
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.waitForTimeout(300);
    expect(await axe(page), `axe ${scheme} (free)`).toEqual([]);
  }
  await claim.click();
  await expect(page.getByTestId("deep-bid")).toHaveText("$1.75M");
  expect(claimed).toBe(true);
  expect(await page.evaluate(() => document.querySelector<HTMLCanvasElement>('[data-testid="map-band"] canvas')?.dataset.probe)).toBe("overview");
  await expect(page.getByTestId("deep-stress").getByRole("cell")).toHaveCount(9);
  for (const scheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.waitForTimeout(300);
    expect(await axe(page), `axe ${scheme} (open)`).toEqual([]);
  }
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, "deep analysis overflow").toBeLessThanOrEqual(1);
});
