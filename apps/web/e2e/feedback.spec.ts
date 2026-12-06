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
  await expect(panel).toContainText("public on GitHub");

  await page.keyboard.press("Escape");
  await expect(panel).toBeHidden();
});

test("sends only the text until a box is ticked, then what the preview shows", async ({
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

  await expect(send).toBeDisabled();
  await panel.getByLabel("Title").fill("Fit stops");
  await panel.getByLabel("Description").fill("It stops at 300 K.");
  await send.click();

  await expect(panel).toContainText("Your feedback is issue");
  await expect(panel.getByRole("link", { name: "#401" })).toHaveAttribute(
    "href",
    "https://github.com/pdasya/seeband-web/issues/401",
  );
  expect(sent).toMatchObject({
    kind: "bug",
    title: "Fit stops",
    description: "It stops at 300 K.",
    page: "/fit",
    attachments: [],
  });

  await panel.getByRole("button", { name: "Send more feedback" }).click();
  await panel.getByLabel("Title").fill("Idea");
  await panel.getByLabel("Description").fill("More plots.");
  await panel.getByRole("radio", { name: "Idea" }).click();
  await panel.locator('input[type="file"]').setInputFiles({
    name: "seebeck.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("300\t1e-4\n"),
  });
  await expect(panel).toContainText("seebeck.txt");
  await panel.getByRole("checkbox", { name: "Attach the app's state" }).click();
  const bodies = panel.getByRole("checkbox", {
    name: "Include request and response bodies",
  });
  await expect(bodies).toBeDisabled();
  await panel
    .getByRole("checkbox", {
      name: "Attach recent requests and console errors",
    })
    .click();
  await expect(bodies).toBeEnabled();
  await panel.getByText("What will be sent").click();
  await expect(panel.locator("details")).toContainText("app-state.json");
  await expect(panel.locator("details")).toContainText('"page": "/fit"');
  await panel.getByRole("button", { name: "Send" }).click();
  await expect(panel).toContainText("Your feedback is issue");

  const report = sent as unknown as SentReport;
  expect(report.kind).toBe("idea");
  expect(report.attachments.map((file) => file.name)).toEqual([
    "seebeck.txt",
    "app-state.json",
    "network.har",
    "console.log",
  ]);
  expect(
    Buffer.from(
      report.attachments[0]?.content_base64 ?? "",
      "base64",
    ).toString(),
  ).toBe("300\t1e-4\n");
  const har = JSON.parse(
    Buffer.from(
      report.attachments[2]?.content_base64 ?? "",
      "base64",
    ).toString(),
  ) as {
    log: {
      entries: { request: { url: string; postData?: { text: string } } }[];
    };
  };
  expect(har.log.entries.map((entry) => entry.request.url).join(" ")).toContain(
    "/api/models",
  );
  // Without the bodies tick, no body is sent.
  expect(
    har.log.entries.every(
      (entry) => (entry.request.postData?.text ?? "") === "",
    ),
  ).toBe(true);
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
  await panel.getByRole("button", { name: "Send" }).click();

  await expect(panel.getByRole("alert").last()).toContainText(
    "This server does not take feedback yet",
  );
  await expect(panel.getByLabel("Title")).toHaveValue("T");
});
