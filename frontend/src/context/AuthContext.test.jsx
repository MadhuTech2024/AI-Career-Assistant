import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider, useAuth } from "./AuthContext.jsx";
import api from "../lib/api.js";

vi.mock("../lib/api.js", () => ({
  default: {
    get: vi.fn(),
    post: vi.fn(),
    setAccessToken: vi.fn(),
    clearAccessToken: vi.fn(),
  },
}));

function LoginProbe() {
  const { login, loading } = useAuth();
  const [result, setResult] = useState("");

  async function submitLogin() {
    try {
      await login("alex@example.com", "test-password");
      setResult("authenticated");
    } catch (error) {
      setResult(error.code ?? "unclassified-error");
    }
  }

  return (
    <>
      <button disabled={loading} onClick={submitLogin} type="button">
        Test login
      </button>
      <output>{result}</output>
    </>
  );
}

beforeEach(() => {
  api.get.mockReset();
  api.post.mockReset();
  api.setAccessToken.mockReset();
  api.clearAccessToken.mockReset();
});

describe("AuthContext login flow", () => {
  it("distinguishes credential rejection from profile/session rejection", async () => {
    api.get.mockRejectedValue({ response: { status: 401 } });
    api.post.mockResolvedValue({ data: { access_token: "opaque-test-token" } });

    render(
      <AuthProvider>
        <LoginProbe />
      </AuthProvider>,
    );

    const submit = await screen.findByRole("button", { name: "Test login" });
    await waitFor(() => expect(submit.disabled).toBe(false));
    fireEvent.click(submit);

    await waitFor(() =>
      expect(screen.getByText("AUTH_SESSION_RESTORE_FAILED")).toBeTruthy(),
    );
    expect(api.post).toHaveBeenCalledWith("/auth/login", {
      email: "alex@example.com",
      password: "test-password",
    });
    expect(api.setAccessToken).toHaveBeenCalledWith("opaque-test-token");
    expect(api.get).toHaveBeenCalledWith("/auth/me");
  });
});
