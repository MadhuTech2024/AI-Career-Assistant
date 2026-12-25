import { expect, test } from "@playwright/test";

test("registration, login, refresh, logout, and protected-route redirect", async ({
  page,
}) => {
  const email = `e2e-auth-${Date.now()}@example.com`;
  const password = "a-secure-e2e-password";
  await page.goto("/signup");
  await page.getByLabel("Full name").fill("E2E Test User");
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("textbox", {
    name: "Confirm password",
    exact: true,
  }).fill(password);
  const registerResponsePromise = page.waitForResponse(
    (response) =>
      response.url().includes("/api/v1/auth/register") &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Create account" }).click();
  const registerResponse = await registerResponsePromise;
  expect(
    registerResponse.status(),
    `registration response body: ${await registerResponse.text()}`,
  ).toBe(201);

  await expect(page.getByRole("status")).toContainText("account was created");
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByLabel("Email address")).toHaveValue(email);

  await page.getByRole("textbox", { name: "Password" }).fill(
    "a-wrong-e2e-password",
  );
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toContainText(
    "email or password is incorrect",
  );
  await expect(page).toHaveURL(/\/login$/);

  await page.getByRole("textbox", { name: "Password" }).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);

  await page.reload();
  await expect(page).toHaveURL(/\/dashboard$/);

  const logoutResponsePromise = page.waitForResponse(
    (response) =>
      response.url().includes("/api/v1/auth/logout") &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Sign out" }).click();
  expect((await logoutResponsePromise).status()).toBe(200);
  await expect(page).toHaveURL(/\/login$/);

  await page.goto("/dashboard");
  await expect(page).toHaveURL(/\/login$/);
});

test("unknown routes show a safe 404 and forgot-password route is accessible", async ({
  page,
}) => {
  await page.goto("/not-a-real-route");
  await expect(page.getByRole("heading", { name: "Page not found" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Return to dashboard" })).toBeVisible();

  await page.goto("/forgot-password");
  await expect(page.getByRole("heading", { name: "Reset your password" })).toBeVisible();
});

test("forgot-password and reset-password forms submit safely with encoded tokens", async ({
  page,
}) => {
  await page.route("**/api/v1/auth/forgot-password", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        message:
          "If an account exists for that email and email delivery is available, password reset instructions will be sent.",
      }),
    }),
  );
  await page.goto("/login");
  await page.getByRole("link", { name: "Forgot password?" }).click();
  await expect(page).toHaveURL(/\/forgot-password$/);
  await page.getByLabel("Email address").fill("person@example.com");
  await page.getByRole("button", { name: "Send reset instructions" }).click();
  await expect(page.getByRole("status")).toContainText(
    "password reset instructions",
  );

  let resetPayload;
  await page.route("**/api/v1/auth/reset-password", async (route) => {
    resetPayload = route.request().postDataJSON();
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        message: "Your password has been reset. Sign in again.",
      }),
    });
  });
  await page.goto("/reset-password?token=encoded%2Breset%20token");
  await page.getByLabel("New password").fill("a-new-secure-password");
  await page.getByLabel("Confirm password").fill("a-new-secure-password");
  await page.getByRole("button", { name: "Reset password" }).click();
  await expect(page.getByRole("status")).toContainText("password has been reset");
  expect(resetPayload).toEqual({
    token: "encoded+reset token",
    password: "a-new-secure-password",
  });
});

test("public authentication and 404 views have no horizontal overflow", async ({
  page,
}) => {
  for (const viewport of [
    { width: 375, height: 812 },
    { width: 390, height: 844 },
    { width: 768, height: 1024 },
    { width: 1366, height: 768 },
    { width: 1920, height: 1080 },
  ]) {
    await page.setViewportSize(viewport);
    for (const route of ["/login", "/signup", "/forgot-password", "/missing-page"]) {
      await page.goto(route);
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth > window.innerWidth,
      );
      expect(overflow, `${route} at ${viewport.width}px`).toBe(false);
    }
  }
});

test("public routes do not generate unexpected failed browser requests", async ({
  page,
}) => {
  const failedResponses = [];
  page.on("response", (response) => {
    if (response.status() >= 400) {
      failedResponses.push({
        status: response.status(),
        method: response.request().method(),
        url: response.url(),
      });
    }
  });

  await page.goto("/login");
  await expect(page.getByRole("heading", { name: "Sign in to your account" })).toBeVisible();
  await page.goto("/signup");
  await expect(page.getByRole("heading", { name: "Create your account" })).toBeVisible();
  await page.goto("/not-a-real-route");
  await expect(page.getByRole("heading", { name: "Page not found" })).toBeVisible();

  const unexpectedFailures = failedResponses.filter(
    (failure) =>
      !(
        failure.status === 401 &&
        failure.url.includes("/api/v1/auth/me")
      ) &&
      !(
        failure.status === 404 &&
        failure.url.includes("/not-a-real-route")
      ),
  );
  expect(unexpectedFailures).toEqual([]);
});
