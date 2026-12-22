import type { Page } from "@playwright/test";
import type { Request } from "@playwright/test";

import { serveModels } from "./support/models";
import { expect, test } from "./support/test";

interface SentReport {
  kind: string;
  title: string;
  description: string;
  email?: string;
  page: string;
  attachments: { name: string; content_base64: string }[];
}

const openPanel = async (page: Page) => {
  await serveModels(page);
  await page.goto("/fit");
  await expect(page.getByRole("link", { name: "Guide" })).toBeVisible();
  await page.getByRole("button", { name: "Feedback" }).click();
  const panel = page.getByRole("dialog", { name: "Send feedback" });
  await expect(panel).toBeVisible();

  return panel;
};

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
  await send.click();
  await expect(panel.getByRole("alert")).toHaveText(
    "To send, fill in: an email address such as name@example.org.",
  );
  await expect(panel.getByLabel("Email")).toHaveAttribute(
    "aria-invalid",
    "true",
  );
  await panel.getByLabel("Email").fill("nobody");
  await send.click();
  await expect(panel.getByRole("alert")).toBeVisible();
  expect(sent).toBeNull();
  await panel.getByLabel("Email").fill("user@example.org");
  await panel.locator('input[type="file"]').setInputFiles({
    name: "tool.exe",
    mimeType: "application/octet-stream",
    buffer: Buffer.from("MZ"),
  });
  await expect(panel.getByRole("alert")).toContainText(
    "tool.exe cannot be attached",
  );
  await panel.locator('input[type="file"]').setInputFiles({
    name: "seebeck.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("300\t1e-4\n"),
  });
  await expect(panel).toContainText("seebeck.txt");
  await expect(panel.getByText("What will be sent")).toHaveCount(0);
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
  expect(JSON.parse(decoded(1))).toMatchObject({ page: "/fit" });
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
  // What to do next: the text stays, and an issue can be opened by hand.
  await expect(panel.getByRole("alert")).toContainText(
    "What you wrote stays in the form",
  );
  await expect(
    panel.getByRole("link", { name: "open an issue on GitHub" }),
  ).toHaveAttribute("href", "https://github.com/pdasya/seeband-web/issues/new");
  await expect(panel.getByLabel("Title")).toHaveValue("T");
});

test("the public site's pages get the same panel, in a shadow root", async ({
  page,
}) => {
  let sent: SentReport | null = null;
  await page.route("**/api/feedback", async (route) => {
    sent = route.request().postDataJSON() as SentReport;
    await route.fulfill({
      status: 201,
      contentType: "application/json",
      body: JSON.stringify({
        issue_number: 402,
        issue_url: "https://github.com/pdasya/seeband-web/issues/402",
      }),
    });
  });
  // A stand-in for a built site page: its header's slot and the script it loads.
  await page.route(
    (url) => url.pathname === "/guide/",
    (route) =>
      route.fulfill({
        contentType: "text/html",
        body: `<!doctype html><title>Guide</title>
          <style>button { background: rgb(255, 0, 0); }</style>
          <header><nav><a href="/guide/">Guide</a></nav><div id="sb-feedback"></div></header>
          <main><p>The guide.</p><button id="page-button">Page</button></main>
          <script type="module" src="/feedback/widget.js"></script>`,
      }),
  );
  await page.goto("/guide/");

  const button = page.getByRole("button", { name: "Feedback" });
  await expect(button).toBeVisible();
  // Neither page's styles reach the other.
  expect(
    await button.evaluate(
      (element) => getComputedStyle(element).backgroundColor,
    ),
  ).not.toBe("rgb(255, 0, 0)");
  expect(
    await page
      .locator("#page-button")
      .evaluate((element) => getComputedStyle(element).backgroundColor),
  ).toBe("rgb(255, 0, 0)");

  await button.click();
  const panel = page.getByRole("dialog", { name: "Send feedback" });
  await expect(panel).toBeVisible();
  // Tailwind's @property rules work only from the document, or borders vanish in a shadow root.
  expect(
    await panel
      .getByLabel("Title")
      .evaluate((element) => getComputedStyle(element).borderTopStyle),
  ).toBe("solid");
  await panel.getByLabel("Title").fill("Typo");
  await panel.getByLabel("Description").fill("A typo in the guide.");
  await panel.getByLabel("Email").fill("user@example.org");
  await panel.getByRole("button", { name: "Send" }).click();

  await expect(panel.getByRole("link", { name: "#402" })).toBeVisible();
  const report = sent as unknown as SentReport;
  expect(report.page).toBe("/guide/");
  expect(report.attachments.map((file) => file.name)).toEqual([
    "app-state.json",
    "network.har",
    "console.log",
  ]);
});

const sitePage = (page: Page, script = "") =>
  page.route(
    (url) => url.pathname === "/guide/",
    (route) =>
      route.fulfill({
        contentType: "text/html",
        body: `<!doctype html><title>Guide</title>
          <header><div id="sb-feedback"></div></header>
          <script type="module" src="/feedback/widget.js"></script>${script}`,
      }),
  );

test("on the site, the panel loads only when asked, and a failed load leaves the button", async ({
  page,
}) => {
  const panelLoads: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("feedback-widget-panel")) {
      panelLoads.push(request.url());
    }
  });
  let fail = true;
  await page.route(
    (url) => url.pathname.includes("feedback-widget-panel"),
    (route) => (fail ? route.abort() : route.fallback()),
  );
  await sitePage(page);
  await page.goto("/guide/");
  const button = page.getByRole("button", { name: "Feedback" });
  await expect(button).toBeVisible();
  await expect(button).toHaveAttribute("aria-haspopup", "dialog");
  expect(panelLoads).toEqual([]);

  await button.click();
  await expect(button).not.toHaveAttribute("aria-busy", "true");
  await expect(page.getByRole("dialog")).toHaveCount(0);

  fail = false;
  await button.focus();
  await page.keyboard.press("Enter");
  const panel = page.getByRole("dialog", { name: "Send feedback" });
  await expect(panel).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(panel).toHaveCount(0);
  // React's own button took the place of the plain one.
  await expect(page.getByRole("button", { name: "Feedback" })).toHaveCount(1);
});

test("on the site, a console error from before the panel loads is in the report", async ({
  page,
}) => {
  let sent: SentReport | null = null;
  await page.route("**/api/feedback", async (route) => {
    sent = route.request().postDataJSON() as SentReport;
    await route.fulfill({
      status: 201,
      contentType: "application/json",
      body: JSON.stringify({
        issue_number: 403,
        issue_url: "https://github.com/pdasya/seeband-web/issues/403",
      }),
    });
  });
  await sitePage(page);
  await page.goto("/guide/");
  await expect(page.getByRole("button", { name: "Feedback" })).toBeVisible();
  await page.evaluate(() => {
    console.error("early-site-error");
  });

  await page.getByRole("button", { name: "Feedback" }).click();
  const panel = page.getByRole("dialog", { name: "Send feedback" });
  await panel.getByLabel("Title").fill("T");
  await panel.getByLabel("Description").fill("D");
  await panel.getByLabel("Email").fill("user@example.org");
  await panel.getByRole("button", { name: "Send" }).click();
  await expect(panel.getByRole("link", { name: "#403" })).toBeVisible();

  const report = sent as unknown as SentReport;
  const log = report.attachments.find((file) => file.name === "console.log");
  expect(Buffer.from(log?.content_base64 ?? "", "base64").toString()).toContain(
    "early-site-error",
  );
});
