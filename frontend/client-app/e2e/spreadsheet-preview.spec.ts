import { expect, test, type Page } from "@playwright/test";
import { utils, write } from "xlsx";

async function openPreview(page: Page, name: string, mimeType: string, body: Buffer) {
  await page.addInitScript(() => localStorage.setItem("otter_access_token", "preview-test"));
  await page.route("**/api/v1/auth/profile", (route) => route.fulfill({
    json: { id: "user-1", displayName: "Preview Test", email: "preview@example.com" },
  }));
  await page.route("**/api/v1/notifications/unread-count", (route) => route.fulfill({ json: { count: 0 } }));
  await page.route("**/api/v1/files/spreadsheet-1", (route) => route.fulfill({
    json: {
      id: "spreadsheet-1",
      name,
      mimeType,
      sizeBytes: body.length,
      updatedAt: "2025-01-01T00:00:00Z",
    },
  }));
  const url = "https://storage.example/spreadsheet?signature=preview-test";
  await page.route("**/api/v1/files/spreadsheet-1/download", (route) => route.fulfill({
    json: { url, expiresInSecs: 3600 },
  }));
  await page.route(url, (route) => route.fulfill({
    contentType: "application/octet-stream",
    headers: { "Access-Control-Allow-Origin": "*" },
    body,
  }));

  await page.goto("/files/spreadsheet-1");
  return page.getByRole("region", { name: "Preview" });
}

test("shows the first XLSX sheet and switches to another sheet", async ({ page }) => {
  const workbook = utils.book_new();
  utils.book_append_sheet(workbook, utils.aoa_to_sheet([["Distribution center", "Shipments"], ["Southeast", 125]]), "Overview");
  utils.book_append_sheet(workbook, utils.aoa_to_sheet([["Returns", 4]]), "Returns");
  const preview = await openPreview(
    page,
    "Throughput.xlsx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    write(workbook, { bookType: "xlsx", type: "buffer" }),
  );

  await expect(preview.getByRole("button", { name: "Overview" })).toHaveAttribute("aria-pressed", "true");
  await expect(preview.getByRole("table").getByRole("cell", { name: "125" })).toBeVisible();
  await preview.getByRole("button", { name: "Returns" }).click();
  await expect(preview.getByRole("button", { name: "Returns" })).toHaveAttribute("aria-pressed", "true");
  await expect(preview.getByRole("table").getByRole("cell", { name: "4" })).toBeVisible();
  await expect(preview.getByRole("cell", { name: "125" })).toHaveCount(0);
});

test("renders CSV values in separate cells without coercing text", async ({ page }) => {
  const preview = await openPreview(
    page,
    "Inventory.csv",
    "text/csv",
    Buffer.from('<SKU>,Warehouse\r\n0042,"Montréal, East"\r\n'),
  );

  const table = preview.getByRole("table");
  await expect(table.getByRole("cell", { name: "<SKU>" })).toBeVisible();
  await expect(table.getByRole("cell", { name: "0042" })).toBeVisible();
  await expect(table.getByRole("cell", { name: "Montréal, East" })).toBeVisible();
  await expect(preview.getByRole("group", { name: "Sheets" })).toHaveCount(0);
});
