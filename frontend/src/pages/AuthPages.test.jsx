import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import LoginPage from "./LoginPage.jsx";
import SignupPage from "./SignupPage.jsx";

const authMocks = vi.hoisted(() => ({
  login: vi.fn(),
  register: vi.fn(),
}));

vi.mock("../context/AuthContext.jsx", () => ({
  useAuth: () => ({
    isAuthenticated: false,
    loading: false,
    login: authMocks.login,
    register: authMocks.register,
  }),
}));

function RouteState() {
  const location = useLocation();
  return (
    <>
      <output data-testid="current-path">{location.pathname}</output>
      <output data-testid="registered-email">{location.state?.email ?? ""}</output>
    </>
  );
}

function renderAuthRoutes(initialEntry = "/signup") {
  return render(
    <MemoryRouter initialEntries={[initialEntry]}>
      <Routes>
        <Route
          element={
            <>
              <SignupPage />
              <RouteState />
            </>
          }
          path="/signup"
        />
        <Route
          element={
            <>
              <LoginPage />
              <RouteState />
            </>
          }
          path="/login"
        />
        <Route element={<RouteState />} path="/dashboard" />
      </Routes>
    </MemoryRouter>,
  );
}

async function fillSignupForm(user) {
  await user.type(screen.getByLabelText("Full name"), "Alex Morgan");
  await user.type(screen.getByLabelText("Email address"), "alex@example.com");
  await user.type(
    screen.getByLabelText("Password", { exact: true }),
    "a-very-secure-password",
  );
  await user.type(
    screen.getByLabelText("Confirm password"),
    "a-very-secure-password",
  );
}

beforeEach(() => {
  authMocks.login.mockReset();
  authMocks.register.mockReset();
});

describe("authentication pages", () => {
  it("confirms registration, then redirects to login with the email prefilled", async () => {
    authMocks.register.mockResolvedValue({
      id: 1,
      full_name: "Alex Morgan",
      email: "alex@example.com",
    });
    const user = userEvent.setup();
    renderAuthRoutes();

    await fillSignupForm(user);
    await user.click(screen.getByRole("button", { name: "Create account" }));

    const registrationStatus = await screen.findByText(
      "Your account was created. Redirecting to sign in…",
    );
    expect(registrationStatus.textContent).toContain("account was created");
    expect(screen.getByTestId("current-path").textContent).toBe("/signup");
    expect(
      screen.getByRole("button", { name: "Create account" }).disabled,
    ).toBe(true);

    await act(async () => {
      await new Promise((resolve) => window.setTimeout(resolve, 1100));
    });

    expect(screen.getByTestId("current-path").textContent).toBe("/login");
    expect(screen.getByTestId("registered-email").textContent).toBe(
      "alex@example.com",
    );
    expect(screen.getByLabelText("Email address").value).toBe("alex@example.com");
    expect(
      screen.getByText("Your account was created. Sign in to continue.")
        .textContent,
    ).toContain("Sign in to continue");
  });

  it("does not show success or redirect when registration fails", async () => {
    authMocks.register.mockRejectedValue({ response: { status: 409 } });
    const user = userEvent.setup();
    renderAuthRoutes();

    await fillSignupForm(user);
    await user.click(screen.getByRole("button", { name: "Create account" }));

    const registrationError = await screen.findByRole("alert");
    expect(registrationError.textContent).toContain(
      "account with this email already exists",
    );
    expect(
      screen.queryByText("Your account was created. Redirecting to sign in…"),
    ).toBeNull();
    expect(screen.getByTestId("current-path").textContent).toBe("/signup");
  });

  it("submits registration only once while the request is pending", async () => {
    let finishRegistration;
    authMocks.register.mockReturnValue(
      new Promise((resolve) => {
        finishRegistration = resolve;
      }),
    );
    const user = userEvent.setup();
    renderAuthRoutes();
    await fillSignupForm(user);

    const submitButton = screen.getByRole("button", { name: "Create account" });
    await user.click(submitButton);
    await user.click(submitButton);

    expect(authMocks.register).toHaveBeenCalledTimes(1);
    expect(submitButton.disabled).toBe(true);
    await act(async () => finishRegistration({ id: 1 }));
  });

  it("routes to the dashboard after successful login", async () => {
    authMocks.login.mockResolvedValue({ id: 1 });
    const user = userEvent.setup();
    renderAuthRoutes("/login");

    await user.type(screen.getByLabelText("Email address"), "alex@example.com");
    await user.type(
      screen.getByLabelText("Password"),
      "a-very-secure-password",
    );
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    const currentPath = await screen.findByTestId("current-path");
    expect(currentPath.textContent).toBe("/dashboard");
    expect(authMocks.login).toHaveBeenCalledWith(
      "alex@example.com",
      "a-very-secure-password",
    );
  });

  it("shows invalid-login errors without navigating away", async () => {
    authMocks.login.mockRejectedValue({ response: { status: 401 } });
    const user = userEvent.setup();
    renderAuthRoutes("/login");

    await user.type(screen.getByLabelText("Email address"), "alex@example.com");
    await user.type(screen.getByLabelText("Password"), "wrong-password");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    const loginError = await screen.findByRole("alert");
    expect(loginError.textContent).toContain("email or password is incorrect");
    expect(screen.getByTestId("current-path").textContent).toBe("/login");
  });

  it("does not describe a failed session restore as invalid credentials", async () => {
    authMocks.login.mockRejectedValue({
      code: "AUTH_SESSION_RESTORE_FAILED",
      response: { status: 401 },
    });
    const user = userEvent.setup();
    renderAuthRoutes("/login");

    await user.type(screen.getByLabelText("Email address"), "alex@example.com");
    await user.type(screen.getByLabelText("Password"), "a-very-secure-password");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    const loginError = await screen.findByRole("alert");
    expect(loginError.textContent).toContain("credentials were accepted");
    expect(loginError.textContent).toContain("browser session could not be verified");
    expect(loginError.textContent).not.toContain("email or password is incorrect");
    expect(screen.getByTestId("current-path").textContent).toBe("/login");
  });

  it("shows field validation feedback for registration validation errors", async () => {
    authMocks.register.mockRejectedValue({
      response: {
        status: 422,
        data: {
          error: {
            issues: [
              { location: ["body", "email"], message: "invalid" },
              { location: ["body", "password"], message: "too short" },
            ],
          },
        },
      },
    });
    const user = userEvent.setup();
    renderAuthRoutes();
    await fillSignupForm(user);
    await user.click(screen.getByRole("button", { name: "Create account" }));

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("valid email address");
    expect(alert.textContent).toContain("12-character minimum");
  });

  it("shows unavailable and network feedback for registration failures", async () => {
    authMocks.register.mockRejectedValue({
      response: { status: 503 },
    });
    const user = userEvent.setup();
    renderAuthRoutes();
    await fillSignupForm(user);
    await user.click(screen.getByRole("button", { name: "Create account" }));

    expect(
      (await screen.findByRole("alert")).textContent,
    ).toContain("temporarily unavailable");

    authMocks.register.mockRejectedValue({ request: {} });
    await user.clear(screen.getByLabelText("Full name"));
    await user.type(screen.getByLabelText("Full name"), "Alex Morgan");
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Could not reach the server",
    );
  });
});
