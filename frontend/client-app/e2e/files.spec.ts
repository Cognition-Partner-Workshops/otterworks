import { test, expect, type Page } from "@playwright/test";
import { UPLOAD_STUCK_THRESHOLD_MS } from "../src/components/files/upload-guidance";

async function mockFilesPage(page: Page) {
  await page.addInitScript(() => {
    localStorage.setItem("otter_access_token", "test-token");
  });
  await page.route("**/api/v1/auth/profile", (route) =>
    route.fulfill({
      json: { id: "files-test-user", display_name: "Files Test", email: "files@example.com" },
    }),
  );
  await page.route("**/api/v1/files?*", (route) =>
    route.fulfill({ json: { files: [{ id: "existing-file", name: "Existing.txt" }], total: 1 } }),
  );
  await page.route("**/api/v1/folders", (route) => route.fulfill({ json: { folders: [] } }));
  await page.route("**/api/v1/notifications/unread-count", (route) =>
    route.fulfill({ json: { count: 0 } }),
  );
}

async function uploadTestFile(page: Page) {
  await page.getByRole("button", { name: "Upload", exact: true }).click();
  await page.locator('input[type="file"]').setInputFiles({
    name: "test-upload.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("upload test"),
  });
}

test.describe("Files Page", () => {
  test.beforeEach(async ({ page }) => {
    await mockFilesPage(page);
    await page.goto("/files");
  });

  test("shows Files heading or redirects to login", async ({ page }) => {
    const heading = page.getByRole("heading", { name: /Files|My Files/i });
    const loginHeading = page.getByText("Sign in to your account");
    await expect(heading.or(loginHeading)).toBeVisible({ timeout: 10_000 });
  });

  test("has upload button", async ({ page }) => {
    // Wait for the Files heading to appear
    const heading = page.getByRole("heading", { name: /Files|My Files/i });
    await expect(heading).toBeVisible({ timeout: 15_000 });

    // Files page has "Upload" and "New folder" buttons
    const uploadButton = page.getByRole("button", { name: /Upload/i });
    await expect(uploadButton).toBeVisible({ timeout: 5_000 });
  });

  test("shows empty state or file listing", async ({ page }) => {
    const heading = page.getByRole("heading", { name: /Files|My Files/i });
    const loginHeading = page.getByText("Sign in to your account");
    await expect(heading.or(loginHeading)).toBeVisible({ timeout: 10_000 });

    if (await heading.isVisible().catch(() => false)) {
      // Either file cards or empty state
      const emptyState = page.getByText(/No files|Upload files|Drop files/i);
      const fileItems = page.locator("[class*='grid'] > *, [class*='space-y'] > *").first();
      await expect(emptyState.or(fileItems)).toBeVisible({ timeout: 10_000 });
    }
  });

  test("has grid/list view toggle", async ({ page }) => {
    const heading = page.getByRole("heading", { name: /Files|My Files/i });
    const loginHeading = page.getByText("Sign in to your account");
    await expect(heading.or(loginHeading)).toBeVisible({ timeout: 10_000 });

    if (await heading.isVisible().catch(() => false)) {
      const buttons = page.locator("button svg");
      await expect(buttons.first()).toBeVisible();
    }
  });
});

test.describe("Files upload guidance", () => {
  test.beforeEach(async ({ page }) => {
    await mockFilesPage(page);
  });

  test("shows finishing before stuck guidance while the upload response is held", async ({ page }) => {
    await page.clock.install();
    await page.addInitScript(() => {
      const send = XMLHttpRequest.prototype.send;
      XMLHttpRequest.prototype.send = function (body) {
        send.call(this, body);
        if (body instanceof FormData) {
          this.upload.dispatchEvent(new ProgressEvent("progress", {
            lengthComputable: true,
            loaded: 100,
            total: 100,
          }));
        }
      };
    });
    let releaseResponse!: () => void;
    const heldResponse = new Promise<void>((resolve) => { releaseResponse = resolve; });
    await page.route("**/api/v1/files/upload", async (route) => {
      await heldResponse;
      await route.fulfill({ status: 201, json: { file: { id: "uploaded", name: "test-upload.txt" } } });
    });
    await page.goto("/files");
    try {
      await uploadTestFile(page);
      await expect(page.getByText("Finishing upload…")).toBeVisible();
      await expect(page.getByText("This upload is taking longer than expected.")).toBeHidden();

      await page.clock.fastForward(UPLOAD_STUCK_THRESHOLD_MS);
      await expect(page.getByText("This upload is taking longer than expected.")).toBeVisible();
      await expect(page.getByText(
        "Check the destination folder before retrying to avoid creating a duplicate. If the file isn’t there, retry the upload. If this happens again, contact support.",
      )).toBeVisible();
      await expect(page.getByRole("button", { name: "Retry upload" })).toBeVisible();
    } finally {
      releaseResponse();
    }
    await expect(page.getByText("Upload complete — closing shortly")).toBeVisible();
    await expect(page.getByText("This upload is taking longer than expected.")).toBeHidden();
  });

  test("shows safe retry guidance and a support reference for a server error", async ({ page }) => {
    await page.route("**/api/v1/files/upload", (route) =>
      route.fulfill({
        status: 503,
        headers: { "X-Request-ID": "upload-test-request" },
        json: { error: "storage_error", message: "Internal S3 bucket detail" },
      }),
    );
    await page.goto("/files");
    await uploadTestFile(page);

    await expect(page.getByText(
      "Upload failed. Check the destination folder before retrying to avoid creating a duplicate. If the file isn’t there, retry the upload. If this happens again, contact support.",
    )).toBeVisible();
    await expect(page.getByText("Support reference: upload-test-request")).toBeVisible();
    await expect(page.getByRole("button", { name: "Retry upload" })).toBeVisible();
    await expect(page.getByText(/Internal S3 bucket detail|storage_error/)).toHaveCount(0);
  });

  test("shows how to fix an oversized upload without revealing the server error", async ({ page }) => {
    await page.route("**/api/v1/files/upload", (route) =>
      route.fulfill({
        status: 413,
        json: { error: "file_too_large", message: "Internal upload limit detail" },
      }),
    );
    await page.goto("/files");
    await uploadTestFile(page);

    await expect(page.getByText("Upload failed. Choose a smaller file or reduce its size, then try again.")).toBeVisible();
    await expect(page.getByText(/Internal upload limit detail|file_too_large/)).toHaveCount(0);
    await expect(page.getByText("Support reference:")).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Retry upload" })).toHaveCount(0);
  });
});
