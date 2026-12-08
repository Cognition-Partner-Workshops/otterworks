import { readFile } from "node:fs/promises";
import path from "node:path";
import { expect, test } from "@playwright/test";

test("plays a seeded audio clip inline on the file detail page", async ({ page }) => {
  const filename = "river-days-announcement.wav";
  const clip = await readFile(path.resolve(
    __dirname, "../../../testdata/generated/retail-drive/assets", filename,
  ));
  const mediaUrl = "https://storage.example.test/river-days?preview";
  await page.route("**/api/v1/files/river-days", (route) => route.fulfill({
    json: {
      id: "river-days",
      name: filename,
      mimeType: "audio/wav",
      sizeBytes: clip.length,
      createdAt: "2026-01-01T00:00:00Z",
      updatedAt: "2026-01-01T00:00:00Z",
    },
  }));
  await page.route("**/api/v1/files/river-days/download", (route) => route.fulfill({
    json: { url: mediaUrl, expiresInSecs: 1800 },
  }));
  await page.route("**/api/v1/notifications/unread-count", (route) => route.fulfill({ json: { count: 0 } }));
  await page.route(mediaUrl, (route) => route.fulfill({ body: clip, contentType: "audio/wav" }));

  await page.goto("/files/river-days");

  const audio = page.getByRole("region", { name: "Preview" }).locator("audio[controls]");
  await expect(audio).toBeVisible();
  await expect(audio).toHaveAttribute("src", mediaUrl);
  await expect.poll(() => audio.evaluate((element: HTMLAudioElement) => element.duration)).toBeGreaterThan(1);
  await audio.evaluate((element: HTMLAudioElement) => element.play());
  await expect.poll(() => audio.evaluate((element: HTMLAudioElement) => element.currentTime)).toBeGreaterThan(0);
});
