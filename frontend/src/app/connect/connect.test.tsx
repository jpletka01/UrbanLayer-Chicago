// The MCP connector's site pages (decision Items 154-158): /connect and the privacy page's section exist only while
// /api/connector answers (MCP_ENABLED on), /connect only for an allowlisted account. No network: the api is mocked.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import i18n from "../../lib/i18n";
import { axeViolations } from "../test/axe";

type Auth = Record<string, unknown>;
let auth: Auth;
vi.mock("../../contexts/AuthContext", () => ({ useAuthContext: () => auth }));
vi.mock("../../contexts/ThemeContext", () => ({
  useThemeContext: () => ({ theme: "system", resolvedTheme: "light", setTheme: vi.fn() }),
}));
const api = vi.hoisted(() => ({ getConnectorStatus: vi.fn() }));
vi.mock("../../lib/api", () => api);

import ConnectNextPage from "./ConnectNextPage";
import { CLAUDE_HELP, OPENAI_HELP } from "./useConnector";
import PrivacyNextPage from "../about/PrivacyNextPage";

const STATUS = { url: "https://urbanlayerchicago.com/mcp", signed_in: true, allowed: true, pro: true };

function show(el: JSX.Element) {
  return render(<MemoryRouter>{el}</MemoryRouter>);
}

beforeEach(() => {
  vi.clearAllMocks();
  auth = { user: { id: "u1", tier: "admin" }, isAuthenticated: true, authRequired: true, loading: false, connectorOn: true, signIn: vi.fn(), signOut: vi.fn() };
});
afterEach(async () => {
  cleanup();
  await i18n.changeLanguage("en");
});

describe("/connect", () => {
  it("asks nothing and is the 404 page when /api/auth/me says the connector is off", async () => {
    auth = { ...auth, connectorOn: false };
    show(<ConnectNextPage />);
    expect(await screen.findByTestId("not-found")).toBeTruthy();
    expect(api.getConnectorStatus).not.toHaveBeenCalled();
  });

  it("waits for the auth check before deciding", () => {
    auth = { ...auth, connectorOn: false, loading: true };
    show(<ConnectNextPage />);
    expect(screen.getByTestId("connect-loading")).toBeTruthy();
    expect(api.getConnectorStatus).not.toHaveBeenCalled();
  });

  it("is the ordinary 404 page while the connector is off", async () => {
    api.getConnectorStatus.mockResolvedValue(null);
    show(<ConnectNextPage />);
    expect(await screen.findByTestId("not-found")).toBeTruthy();
    expect(screen.queryByTestId("connect")).toBeNull();
  });

  it("is the 404 page for an account off the allowlist", async () => {
    api.getConnectorStatus.mockResolvedValue({ ...STATUS, allowed: false });
    show(<ConnectNextPage />);
    expect(await screen.findByTestId("not-found")).toBeTruthy();
  });

  it("gives the URL, both clients' steps, ChatGPT's plans and that it's untested", async () => {
    api.getConnectorStatus.mockResolvedValue(STATUS);
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText } });
    show(<ConnectNextPage />);
    const page = await screen.findByTestId("connect");
    expect((screen.getByTestId("connect-url") as HTMLInputElement).value).toBe(STATUS.url);
    fireEvent.click(screen.getByTestId("connect-copy"));
    expect(writeText).toHaveBeenCalledWith(STATUS.url);
    expect(screen.getByText("Copied")).toBeTruthy();
    expect(within(page).getByText("Click Add, then Add custom connector.")).toBeTruthy();
    expect(within(page).getByText("Keep the options marked Detected, then click Add.")).toBeTruthy();
    expect(within(page).getByText("Choose Add custom MCP server.")).toBeTruthy();
    expect(within(page).getByText("Untested")).toBeTruthy();
    expect(within(page).getByText(/Business, Enterprise and Edu.*We haven't tested ChatGPT yet\./)).toBeTruthy();
    expect(within(page).getByText(/where their privacy policy applies/)).toBeTruthy();
    expect(within(page).getByText(/not a zoning determination/)).toBeTruthy();
    expect(screen.queryByTestId("connect-pro-only")).toBeNull();
    for (const href of [CLAUDE_HELP, OPENAI_HELP]) {
      const a = page.querySelector(`a[href="${href}"]`)!;
      expect(a.getAttribute("target")).toBe("_blank");
      expect(a.getAttribute("rel")).toBe("noopener noreferrer");
    }
    expect(await axeViolations(page)).toEqual([]);
  });

  it("says the connector is part of Pro for a free account", async () => {
    api.getConnectorStatus.mockResolvedValue({ ...STATUS, pro: false });
    show(<ConnectNextPage />);
    expect(await screen.findByTestId("connect-pro-only")).toBeTruthy();
  });

  it("reads in Spanish with usted", async () => {
    await i18n.changeLanguage("es");
    api.getConnectorStatus.mockResolvedValue(STATUS);
    show(<ConnectNextPage />);
    await screen.findByTestId("connect");
    expect(screen.getByText("Conecte su IA", { selector: "h1" })).toBeTruthy();
    expect(screen.getByText("Sin probar")).toBeTruthy();
  });
});

describe("/privacy, Connected AI apps", () => {
  it("asks nothing while the connector is off (no 404 in the console)", async () => {
    auth = { ...auth, connectorOn: false, isAuthenticated: false, user: null };
    show(<PrivacyNextPage />);
    expect(screen.getByTestId("privacy")).toBeTruthy();
    expect(screen.queryByTestId("privacy-connector")).toBeNull();
    expect(api.getConnectorStatus).not.toHaveBeenCalled();
  });

  it("is not on the page while the connector is off", async () => {
    api.getConnectorStatus.mockResolvedValue(null);
    show(<PrivacyNextPage />);
    await waitFor(() => expect(api.getConnectorStatus).toHaveBeenCalled());
    expect(screen.queryByTestId("privacy-connector")).toBeNull();
    expect(screen.queryByText("Connected AI apps")).toBeNull();
  });

  it("covers what is sent, returned, whose policy applies, what is logged and how to disconnect", async () => {
    api.getConnectorStatus.mockResolvedValue({ ...STATUS, signed_in: false, allowed: false, pro: false });
    show(<PrivacyNextPage />);
    const s = await screen.findByTestId("privacy-connector");
    for (const label of ["What you send us.", "What we return to your AI.", "Their policy applies.", "What we log.", "How to disconnect."]) {
      expect(within(s).getByText(label)).toBeTruthy();
    }
    expect(within(s).getByText(/kept 90 days and deleted with your account/)).toBeTruthy();
  });
});
