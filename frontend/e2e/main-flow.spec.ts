import { expect, test } from "@playwright/test";

test("sample → progress → report → change a fix → update → filter → ask → settings → export", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Turn a spreadsheet into a business briefing." })).toBeVisible();
  await expect(page.getByText(/The AI assistant is resting right now/)).toBeVisible(); // AI off → a quiet note

  // The shared header: logo and Settings on every page. With no file open, Settings shows the AI and allowance only.
  await expect(page.getByRole("link", { name: /home/ })).toBeVisible();
  await page.getByRole("button", { name: "Settings" }).click();
  const startSettings = page.getByRole("dialog", { name: "Settings" });
  await expect(startSettings.getByText("Resting until tomorrow")).toBeVisible();
  await expect(startSettings.getByText("Your allowance today")).toBeVisible();
  await expect(startSettings.getByText("Audit log")).toHaveCount(0);
  await page.keyboard.press("Escape");

  await page.getByRole("button", { name: /Online store sales/ }).click();
  await page.waitForURL(/\/report\//);
  await expect(page.getByRole("heading", { name: /Working on your briefing/ })).toBeVisible();

  // The report: every section is there.
  await expect(page.locator("#headline-h")).toBeVisible({ timeout: 90_000 });
  for (const id of ["headline", "columns", "fixes", "findings", "drivers", "actions", "dashboard", "profile"]) {
    await expect(page.locator(`#${id}`)).toBeAttached();
  }
  await expect(page.getByText(/written straight from the numbers/)).toBeVisible(); // AI off → template briefing
  await expect(page.locator("#headline .text-kpi").first()).toHaveText(/₹/);
  await expect(page.locator("#findings article").first()).toBeVisible();

  // Switch a fix off → the report says it's out of date → update it.
  await page.locator('#fixes input[role="switch"]').first().evaluate((el: HTMLInputElement) => el.click());
  await expect(page.getByText("You made 1 change.", { exact: false })).toBeVisible();
  await page.getByRole("button", { name: "Update the report" }).click();
  await expect(page.locator("#headline-h")).toBeVisible({ timeout: 90_000 });
  await expect(page.getByText(/You made 1 change/)).toHaveCount(0);

  // Filter the dashboard.
  await page.locator("#dashboard").scrollIntoViewIfNeeded();
  const filter = page.getByRole("group", { name: "Dashboard filters" }).locator("select").first();
  const value = await filter.locator("option").nth(1).getAttribute("value");
  await filter.selectOption(value!);
  await expect(page.getByText(/^Showing [\d,]+ rows of [\d,]+\.$/)).toBeVisible();
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(page.getByText("Showing the whole file.")).toBeVisible();

  // Ask a question: with AI off, a plain apology rather than a crash.
  await page.locator("#ask-input").fill("Which city has the highest revenue?");
  await page.keyboard.press("Enter");
  await expect(page.locator("article").filter({ hasText: "Which city has the highest revenue?" }).first()).toBeVisible();

  // Settings: on a report it adds this file's usage and audit log, listing the (switched-off) AI calls.
  await page.getByRole("button", { name: "Settings" }).click();
  const dialog = page.getByRole("dialog", { name: "Settings" });
  await expect(dialog.getByText("Audit log")).toBeVisible();
  await expect(dialog.getByText("AI usage for this file")).toBeVisible();
  await expect(dialog.getByLabel("Failed").first()).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);

  // Export: the cleaned CSV downloads.
  await page.getByRole("button", { name: "Export" }).click();
  const href = await page.getByRole("menuitem", { name: /Cleaned data/ }).getAttribute("href");
  const response = await page.request.get(href!);
  expect(response.ok()).toBeTruthy();
  expect((await response.text()).split("\n")[0]).toContain("Revenue");
});

test("an expired or unknown report sends you back to the start", async ({ page }) => {
  await page.goto("/report/does-not-exist");
  await expect(page.getByRole("heading", { name: "This report has expired" })).toBeVisible();
  await page.getByRole("link", { name: "Start again" }).click();
  await expect(page).toHaveURL("/");
});

test("an unsupported file is refused in plain words", async ({ page }) => {
  await page.goto("/");
  await page.locator('input[type="file"]').setInputFiles({ name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("hello") });
  await expect(page.locator("main p[role=alert]")).toContainText("Please upload a CSV or Excel file");
});
