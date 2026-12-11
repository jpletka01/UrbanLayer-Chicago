// The City's required notice (decision Item 179): the page shows the mandated English word for word in both
// languages, and the side panel links to it whether it is open or a strip of icons.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import i18n from "../../lib/i18n";
import { SidePanel } from "../frame/SidePanel";
import DataTermsNextPage from "./DataTermsNextPage";
import { CITY_DISCLAIMER } from "./disclaimerText";

vi.mock("../../contexts/AuthContext", () => ({
  useAuthContext: () => ({ user: null, isAuthenticated: false, authRequired: false, signIn: vi.fn(), signOut: vi.fn() }),
}));
vi.mock("../../contexts/ThemeContext", () => ({
  useThemeContext: () => ({ theme: "system", resolvedTheme: "light", setTheme: vi.fn() }),
}));

const mount = (el: React.ReactNode) => render(<MemoryRouter>{el}</MemoryRouter>);

afterEach(async () => { cleanup(); await i18n.changeLanguage("en"); });

describe("the City's data notice", () => {
  it.each(["en", "es"])("is on /data-terms word for word, marked as English (%s)", async (lng) => {
    await i18n.changeLanguage(lng);
    mount(<DataTermsNextPage />);
    const quote = screen.getByTestId("city-disclaimer").querySelector("blockquote")!;
    expect(quote.textContent).toBe(CITY_DISCLAIMER);
    expect(quote.getAttribute("lang")).toBe("en");
  });

  it.each([false, true])("is linked from the side panel (collapsed: %s)", (collapsed) => {
    mount(<SidePanel collapsed={collapsed} />);
    expect(screen.getByRole("link", { name: "City data terms" }).getAttribute("href")).toBe("/data-terms");
  });
});
