import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import LoginPage from "./LoginPage.jsx";
import SignupPage from "./SignupPage.jsx";
import ForgotPasswordPage from "./ForgotPasswordPage.jsx";
import ResetPasswordPage from "./ResetPasswordPage.jsx";

const authMocks = vi.hoisted(() => ({
  login: vi.fn(),
  register: vi.fn(),
}));

const passwordResetApi = vi.hoisted(() => ({
  post: vi.fn(),
}));

vi.mock("../context/AuthContext.jsx", () => ({
  useAuth: () => ({
    isAuthenticated: false,
    loading: false,
    login: authMocks.login,
    register: authMocks.register,
  }),
}));

vi.mock("../lib/api.js", () => ({
  default: passwordResetApi,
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
        <Route element={<ForgotPasswordPage />} path="/forgot-password" />
        <Route element={<ResetPasswordPage />} path="/reset-password" />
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
  passwordResetApi.post.mockReset();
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

  it("validates and submits a forgot-password request", async () => {
    passwordResetApi.post.mockResolvedValue({
      data: {
        message:
          "If an account exists for that email and email delivery is available, password reset instructions will be sent.",
      },
    });
    const user = userEvent.setup();
    renderAuthRoutes("/forgot-password");

    await user.click(screen.getByRole("button", { name: "Send reset instructions" }));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Enter a valid email address",
    );

    await user.type(screen.getByLabelText("Email address"), "alex@example.com");
    await user.click(screen.getByRole("button", { name: "Send reset instructions" }));

    expect(passwordResetApi.post).toHaveBeenCalledWith(
      "/auth/forgot-password",
      { email: "alex@example.com" },
      { timeout: 60_000 },
    );
    expect((await screen.findByRole("status")).textContent).toContain(
      "password reset instructions",
    );
  });

  it("distinguishes forgot-password timeout and network failures", async () => {
    const user = userEvent.setup();
    renderAuthRoutes("/forgot-password");
    await user.type(screen.getByLabelText("Email address"), "alex@example.com");

    passwordResetApi.post.mockRejectedValueOnce({
      code: "ECONNABORTED",
      request: {},
    });
    await user.click(screen.getByRole("button", { name: "Send reset instructions" }));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "request timed out",
    );

    passwordResetApi.post.mockRejectedValueOnce({ request: {} });
    await user.click(screen.getByRole("button", { name: "Send reset instructions" }));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Could not reach the server",
    );
  });

  it("handles HTTP reset-request errors without revealing account existence", async () => {
    const user = userEvent.setup();
    renderAuthRoutes("/forgot-password");
    await user.type(screen.getByLabelText("Email address"), "alex@example.com");

    passwordResetApi.post.mockRejectedValueOnce({
      response: { status: 429 },
    });
    await user.click(screen.getByRole("button", { name: "Send reset instructions" }));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Too many reset requests",
    );

    passwordResetApi.post.mockRejectedValueOnce({
      response: { status: 503 },
    });
    await user.click(screen.getByRole("button", { name: "Send reset instructions" }));
    expect((await screen.findByRole("status")).textContent).toContain(
      "email delivery is available",
    );
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("requires a reset token before submitting", async () => {
    const user = userEvent.setup();
    renderAuthRoutes("/reset-password");

    await user.type(screen.getByLabelText("New password"), "a-new-secure-password");
    await user.type(
      screen.getByLabelText("Confirm password"),
      "a-new-secure-password",
    );
    await user.click(screen.getByRole("button", { name: "Reset password" }));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "missing its reset token",
    );
  });

  it("submits a valid replacement password with a reset token", async () => {
    passwordResetApi.post.mockResolvedValue({
      data: { message: "Your password has been reset. Sign in again." },
    });
    const user = userEvent.setup();
    renderAuthRoutes("/reset-password?token=test-reset-token");

    await user.type(screen.getByLabelText("New password"), "a-new-secure-password");
    await user.type(
      screen.getByLabelText("Confirm password"),
      "a-new-secure-password",
    );
    await user.click(screen.getByRole("button", { name: "Reset password" }));
    expect(passwordResetApi.post).toHaveBeenCalledWith(
      "/auth/reset-password",
      {
        token: "test-reset-token",
        password: "a-new-secure-password",
      },
    );
    expect((await screen.findByRole("status")).textContent).toContain(
      "password has been reset",
    );
  });
});
