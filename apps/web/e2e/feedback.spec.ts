import { expect, test, type Request } from "@playwright/test";

import { serveModels } from "./support/models";

interface SentReport {
  kind: string;
  title: string;
  description: string;
  email?: string;
  page: string;
  attachments: { name: string; content_base64: string }[];
}

async function openPanel(page: import("@playwright/test").Page) {
  await serveModels(page);
  await page.goto("/fit");
  await expect(page.getByRole("link", { name: "Guide" })).toBeVisible();
  await page.getByRole("button", { name: "Feedback" }).click();
  const panel = page.getByRole("dialog", { name: "Send feedback" });
  await expect(panel).toBeVisible();
  return panel;
}

test("the button sits at the right of the header and opens a panel from the right", async ({
  page,
}) => {
  await serveModels(page);
  await page.goto("/fit");
  const button = await page
    .getByRole("button", { name: "Feedback" })
    .boundingBox();
  const guide = await page.getByRole("link", { name: "Guide" }).boundingBox();
  const header = await page.locator(".sb-header__inner").boundingBox();
  expect(button !== null && guide !== null && button.x > guide.x).toBe(true);
  // At the right end of the header's row, inside its padding of 24 px.
  expect(
    button !== null &&
      header !== null &&
      Math.round(header.x + header.width - (button.x + button.width)),
  ).toBe(24);

  const panel = await openPanel(page);
  await page.waitForTimeout(600);
  const box = await panel.boundingBox();
  const width = page.viewportSize()?.width ?? 0;
  expect(box !== null && Math.round(box.x + box.width)).toBe(width);
  await expect(panel).not.toContainText("public");
  await expect(panel.getByRole("checkbox")).toHaveCount(0);

  await page.keyboard.press("Escape");
  await expect(panel).toBeHidden();
});

test("needs an email, and sends the app's state, requests and console with every report", async ({
  page,
}) => {
  let sent: SentReport | null = null;
  await page.route("**/api/feedback", async (route) => {
    sent = (route.request() as Request).postDataJSON() as SentReport;
    await route.fulfill({
      status: 201,
      contentType: "application/json",
      body: JSON.stringify({
        issue_number: 401,
        issue_url: "https://github.com/pdasya/seeband-web/issues/401",
      }),
    });
  });
  const panel = await openPanel(page);
  const send = panel.getByRole("button", { name: "Send" });

  await panel.getByLabel("Title").fill("Fit stops");
  await panel.getByLabel("Description").fill("It stops at 300 K.");
  await panel.getByRole("radio", { name: "Idea" }).click();
  await expect(send).toBeDisabled();
  await panel.getByLabel("Email").fill("nobody");
  await expect(send).toBeDisabled();
  await panel.getByLabel("Email").fill("user@example.org");
  await panel.locator('input[type="file"]').setInputFiles({
    name: "seebeck.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("300\t1e-4\n"),
  });
  await expect(panel).toContainText("seebeck.txt");
  await panel.getByText("What will be sent").click();
  await expect(panel.locator("details")).toContainText("app-state.json");
  await expect(panel.locator("details")).toContainText('"page": "/fit"');
  await send.click();

  await expect(panel).toContainText("Your feedback is issue");
  await expect(panel.getByRole("link", { name: "#401" })).toHaveAttribute(
    "href",
    "https://github.com/pdasya/seeband-web/issues/401",
  );
  const report = sent as unknown as SentReport;
  expect(report).toMatchObject({
    kind: "idea",
    title: "Fit stops",
    description: "It stops at 300 K.",
    email: "user@example.org",
    page: "/fit",
  });
  expect(report.attachments.map((file) => file.name)).toEqual([
    "seebeck.txt",
    "app-state.json",
    "network.har",
    "console.log",
  ]);
  const decoded = (index: number) =>
    Buffer.from(
      report.attachments[index]?.content_base64 ?? "",
      "base64",
    ).toString();
  expect(decoded(0)).toBe("300\t1e-4\n");
  const har = JSON.parse(decoded(2)) as {
    log: {
      entries: {
        request: { url: string };
        response: { status: number; content: { text?: string } };
      }[];
    };
  };
  // Calls stopped before an answer, as React's checks in development do, have none.
  const models = har.log.entries.find(
    (entry) =>
      entry.request.url.includes("/api/models") &&
      entry.response.status === 200,
  );
  // With bodies: the answer the app got is in the file.
  expect(models?.response.content.text).toContain("fit_modes");

  await panel.getByRole("button", { name: "Send more feedback" }).click();
  await expect(panel.getByLabel("Title")).toHaveValue("");
  await expect(panel.getByLabel("Email")).toHaveValue("user@example.org");
});

test("says why a report was not sent", async ({ page }) => {
  await page.route("**/api/feedback", (route) =>
    route.fulfill({
      status: 503,
      contentType: "application/json",
      body: JSON.stringify({
        code: "feedback_unavailable",
        message: "This server does not take feedback",
        details: [],
      }),
    }),
  );
  const panel = await openPanel(page);
  await panel.getByLabel("Title").fill("T");
  await panel.getByLabel("Description").fill("D");
  await panel.getByLabel("Email").fill("user@example.org");
  await panel.getByRole("button", { name: "Send" }).click();

  await expect(panel.getByRole("alert")).toContainText(
    "This server does not take feedback yet",
  );
  await expect(panel.getByLabel("Title")).toHaveValue("T");
});
