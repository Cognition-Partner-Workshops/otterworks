import { test, expect, type Page } from "@playwright/test";
import { resolve } from "node:path";

const fileName = "inventory-review.docx";
const mimeType = "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
const filePath = "/files/word-preview";
const presignedUrl = "https://storage.example/inventory-review.docx?signature=test";

async function routeFileDetail(page: Page) {
  await page.route("**/api/v1/notifications/unread-count", (route) =>
    route.fulfill({ json: { count: 0 } })
  );
  await page.route(`**/api/v1${filePath}`, (route) =>
    route.fulfill({
      json: {
        id: "word-preview",
        name: fileName,
        mimeType,
        sizeBytes: 1024,
        createdAt: "2026-01-01T00:00:00Z",
        updatedAt: "2026-01-01T00:00:00Z",
      },
    })
  );
  await page.route(`**/api/v1${filePath}/download`, (route) =>
    route.fulfill({ json: { url: presignedUrl, expiresInSecs: 3600 } })
  );
}

test("renders a Word document inline across page breaks (AC-07)", async ({ page }) => {
  await routeFileDetail(page);
  await page.route(presignedUrl, (route) =>
    route.fulfill({
      path: resolve(__dirname, "fixtures/word-preview.docx"),
      contentType: "application/octet-stream",
      headers: { "access-control-allow-origin": "*" },
    })
  );
  const downloads: string[] = [];
  page.on("download", (download) => downloads.push(download.suggestedFilename()));

  await page.goto(filePath);

  const preview = page.getByRole("region", { name: `Preview of ${fileName}` });
  const pages = preview.locator("section.docx");
  await expect(pages).toHaveCount(2);
  await expect(pages.nth(0)).toHaveText("Quarterly inventory review");
  await expect(pages.nth(1)).toHaveText("Warehouse audit findings");
  expect(downloads).toEqual([]);
});

test("shows the shared download fallback for unreadable Word files", async ({ page }) => {
  await routeFileDetail(page);
  await page.route(presignedUrl, (route) =>
    route.fulfill({
      body: "not a Word document",
      contentType: "application/octet-stream",
      headers: { "access-control-allow-origin": "*" },
    })
  );

  await page.goto(filePath);

  const panel = page.getByRole("region", { name: "Preview", exact: true });
  await expect(panel.getByText("Could not load preview")).toBeVisible();
  await expect(panel.getByRole("button", { name: "Download" })).toBeVisible();
});
