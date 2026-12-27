import { expect, test } from "@playwright/test";

function createMinimalPdfBuffer(text) {
  // Valid single-page PDF with selectable text containing the given ASCII string.
  const escaped = text.replace(/\\/g, "\\\\").replace(/\(/g, "\\(").replace(/\)/g, "\\)");
  const stream = `BT /F1 12 Tf 72 720 Td (${escaped}) Tj ET`;
  const objects = [
    "1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
    "2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
    "3 0 obj << /Type /Page /Parent 2 0 R /Resources << /Font << /F1 4 0 R >> >> /MediaBox [0 0 612 792] /Contents 5 0 R >> endobj\n",
    "4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    `5 0 obj << /Length ${Buffer.byteLength(stream, "ascii")} >> stream\n${stream}\nendstream endobj\n`,
  ];

  let pdf = "%PDF-1.4\n";
  const offsets = [0];
  for (const obj of objects) {
    offsets.push(Buffer.byteLength(pdf, "ascii"));
    pdf += obj;
  }
  const xrefStart = Buffer.byteLength(pdf, "ascii");
  pdf += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  for (let i = 1; i <= objects.length; i += 1) {
    pdf += `${String(offsets[i]).padStart(10, "0")} 00000 n \n`;
  }
  pdf += `trailer << /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xrefStart}\n%%EOF\n`;
  return Buffer.from(pdf, "ascii");
}

test("end-to-end resume upload, automatic job matching, cover letter, chatbot, and tracker preservation", async ({
  page,
}) => {
  const consoleErrors = [];
  const pageErrors = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));
  page.on("console", (msg) => {
    if (msg.type() === "error") {
      consoleErrors.push(msg.text());
    }
  });

  const email = `e2e-flow-${Date.now()}@example.com`;
  const password = "a-secure-e2e-password";

  // 1. Register and log in
  await page.goto("/signup");
  await page.getByLabel("Full name").fill("Workflow Tester");
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("textbox", { name: "Confirm password", exact: true }).fill(password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/login$/);

  await page.getByRole("textbox", { name: "Password" }).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);

  // 2. Save two real jobs via UI API context (creates tracker applications)
  const firstJob = await page.evaluate(async () => {
    const res = await fetch("/api/v1/jobs/", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "include",
      body: JSON.stringify({
        title: "Python FastAPI Developer",
        company: "Alpha Labs",
        location: "Remote",
        description:
          "Entry-level Python developer working with FastAPI, PostgreSQL, React, and Docker.",
      }),
    });
    return { status: res.status, body: await res.json() };
  });
  expect(firstJob.status).toBe(201);

  const secondJob = await page.evaluate(async () => {
    const res = await fetch("/api/v1/jobs/", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "include",
      body: JSON.stringify({
        title: "Senior iOS Swift Architect",
        company: "Beta Mobile",
        location: "Onsite",
        description:
          "Requires 10 years Swift, Objective-C, Xcode, and Kubernetes experience.",
      }),
    });
    return { status: res.status, body: await res.json() };
  });
  expect(secondJob.status).toBe(201);

  // 3. Upload a PDF resume on Resume Analyzer
  await page.goto("/resume-analyzer");
  const pdfBuffer = createMinimalPdfBuffer(
    "Fresher Python Developer with FastAPI, PostgreSQL, React, Docker, and Git skills.",
  );
  const fileInput = page.locator('input[type="file"][accept*="pdf"]');
  await fileInput.setInputFiles({
    name: "e2e-dev-resume.pdf",
    mimeType: "application/pdf",
    buffer: pdfBuffer,
  });
  const uploadPromise = page.waitForResponse(
    (res) => res.url().includes("/api/v1/resumes/upload") && res.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Upload PDF" }).click();
  const uploadRes = await uploadPromise;
  expect(uploadRes.status()).toBe(201);
  await expect(page.getByRole("link", { name: "View Matched Jobs" })).toBeVisible();

  // 4. Open Jobs Matched to Your Resume and verify deterministic ranking & breakdown
  await page.getByRole("link", { name: "View Matched Jobs" }).click();
  await expect(page).toHaveURL(/\/job-recommendations$/);
  await expect(page.getByRole("heading", { name: "Jobs Matched to Your Resume" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Python FastAPI Developer" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Senior iOS Swift Architect" })).toBeVisible();
  await expect(page.getByText("Extracted profile · e2e-dev-resume.pdf")).toBeVisible();
  await expect(page.getByText("Score breakdown").first()).toBeVisible();

  // Verify strong match appears first in article list
  const cards = page.locator('section[aria-label="Personalized job recommendations"] article h2');
  await expect(cards.nth(0)).toHaveText("Python FastAPI Developer");
  await expect(cards.nth(1)).toHaveText("Senior iOS Swift Architect");

  // 5. Verify existing applications preserved in Job Tracker
  await page.goto("/applications");
  await expect(page.getByText("Python FastAPI Developer")).toBeVisible();
  await expect(page.getByText("Senior iOS Swift Architect")).toBeVisible();

  // 6. Verify Cover Letter page renders with zero .find() crash
  await page.goto("/cover-letters");
  await expect(page.getByRole("heading", { name: "AI Cover Letter Generator" })).toBeVisible();
  await expect(page.getByLabel("Resume")).toBeVisible();
  await expect(page.getByLabel("Saved job")).toBeVisible();

  // 7. Verify Job Search page & Matched Jobs navigation
  await page.goto("/job-search");
  await expect(page.getByRole("button", { name: "Jobs Matched to My Resume" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Search All Jobs" })).toBeVisible();

  // 8. Verify AI Career Assistant chatbot page loads cleanly
  await page.goto("/ai-agent");
  await expect(page.getByRole("heading", { name: "AI Career Assistant" })).toBeVisible();

  // 9. Verify session restoration on reload
  await page.reload();
  await expect(page).toHaveURL(/\/ai-agent$/);

  expect(pageErrors).toEqual([]);
  const criticalConsoleErrors = consoleErrors.filter(
    (msg) => !msg.includes("401") && !msg.includes("favicon"),
  );
  expect(criticalConsoleErrors).toEqual([]);
});
