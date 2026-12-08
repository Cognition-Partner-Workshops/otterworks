import { expect, test, type Locator, type Response } from "@playwright/test";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { utils, write } from "xlsx";
import { expectDashboard, registerUser } from "./fixtures/test-helpers";

const retailAssets = resolve(__dirname, "../../../testdata/generated/retail-drive/assets");
const sample = (name: string) => readFileSync(resolve(retailAssets, name));
const png = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aWxoAAAAASUVORK5CYII=", "base64");

function makePdf() {
  const stream = "BT /F1 24 Tf 32 80 Td (OtterWorks PDF preview) Tj ET";
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 120] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
    `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`,
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
  ];
  let pdf = "%PDF-1.4\n";
  const offsets = objects.map((object, index) => {
    const offset = pdf.length.toString().padStart(10, "0");
    pdf += `${index + 1} 0 obj\n${object}\nendobj\n`;
    return `${offset} 00000 n \n`;
  });
  return Buffer.from(
    `${pdf}xref\n0 ${objects.length + 1}\n0000000000 65535 f \n${offsets.join("")}` +
    `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${pdf.length}\n%%EOF\n`,
  );
}

function makeWorkbook(): Buffer {
  const workbook = utils.book_new();
  utils.book_append_sheet(workbook, utils.aoa_to_sheet([["Shipments"], [125]]), "Overview");
  utils.book_append_sheet(workbook, utils.aoa_to_sheet([["Returns"], [4]]), "Returns");
  return write(workbook, { bookType: "xlsx", type: "buffer" });
}

async function expectPlayback(media: Locator) {
  await expect(media).toBeVisible();
  await expect(media).toHaveAttribute("controls", "");
  await media.evaluate((element: HTMLMediaElement) => element.play());
  await expect.poll(() => media.evaluate((element: HTMLMediaElement) => element.currentTime))
    .toBeGreaterThan(0);
}

test("renders uploaded files through the real gateway and object storage", async ({ page, request }) => {
  test.skip(process.env.FILE_PREVIEW_E2E !== "1", "Requires a running OtterWorks backend and object storage");
  test.setTimeout(120_000);

  await registerUser(page, { name: "File Preview Test" });
  await expectDashboard(page);
  const token = await page.evaluate(() => localStorage.getItem("otter_access_token"));
  expect(token).toBeTruthy();
  const headers = { Authorization: `Bearer ${token}` };
  const preview = page.getByRole("region", { name: "Preview", exact: true });
  const workbook = makeWorkbook();
  const uploaded: string[] = [];
  const downloads: string[] = [];
  page.on("download", (download) => downloads.push(download.suggestedFilename()));

  async function verify(
    name: string,
    mimeType: string,
    buffer: Buffer,
    assertPreview: () => Promise<void>,
  ) {
    await test.step(name, async () => {
      const upload = await request.post("/api/v1/files/upload", {
        headers,
        multipart: { file: { name, mimeType, buffer } },
      });
      expect(upload.status(), (await upload.text()).slice(0, 500)).toBe(201);
      const { file: { id } } = await upload.json();
      uploaded.push(id);
      await page.goto(`/files/${id}`);
      await expect(preview).toBeVisible();
      await assertPreview();
      await expect(preview.getByText("Could not load preview")).toHaveCount(0);
      await expect(preview.getByText("No download URL available")).toHaveCount(0);
      expect(downloads).toEqual([]);
    });
  }

  try {
    await verify("inventory.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
      readFileSync(resolve(__dirname, "fixtures/word-preview.docx")), async () => {
        const pages = preview.locator("section.docx");
        await expect(pages).toHaveText(["Quarterly inventory review", "Warehouse audit findings"]);
      });
    await verify("throughput.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      workbook, async () => {
        await expect(preview.getByRole("cell", { name: "125", exact: true })).toBeVisible();
        await preview.getByRole("button", { name: "Returns" }).click();
        await expect(preview.getByRole("cell", { name: "4", exact: true })).toBeVisible();
      });
    await verify("inventory.csv", "text/csv", Buffer.from('SKU,Warehouse\r\n0042,"Montréal, East"\r\n'), async () => {
      await expect(preview.getByRole("cell", { name: "0042", exact: true })).toBeVisible();
      await expect(preview.getByRole("cell", { name: "Montréal, East", exact: true })).toBeVisible();
    });
    await verify("river-days.wav", "audio/wav", sample("river-days-announcement.wav"),
      () => expectPlayback(preview.locator("audio")));
    await verify("salmon-run.mp3", "audio/mpeg", sample("salmon-run-sale-radio-spot.mp3"),
      () => expectPlayback(preview.locator("audio")));
    await verify("notes.txt", "text/plain", Buffer.from("OtterWorks preview check\nSecond line"), async () => {
      await expect(preview.getByRole("cell", { name: "OtterWorks preview check" })).toBeVisible();
      await expect(preview.getByRole("cell", { name: "Second line" })).toBeVisible();
    });
    await verify("poster.png", "image/png", png, async () => {
      const image = preview.getByRole("img", { name: "poster.png" });
      await expect(image).toBeVisible();
      await expect.poll(() => image.evaluate((element: HTMLImageElement) => element.naturalWidth))
        .toBeGreaterThan(0);
    });
    let pdfResponse: Response | undefined;
    page.on("response", (response) => {
      if (response.request().resourceType() === "document" &&
          new URL(response.url()).searchParams.get("response-content-type") === "application/pdf") {
        pdfResponse = response;
      }
    });
    await verify("brief.pdf", "application/pdf", makePdf(), async () => {
      await expect(preview.getByTitle("PDF preview")).toBeVisible();
      await expect.poll(() => pdfResponse?.ok()).toBe(true);
      expect(pdfResponse?.headers()["content-type"]).toBe("application/pdf");
    });
    await verify("river-days.mp4", "video/mp4", sample("river-days-teaser.mp4"),
      () => expectPlayback(preview.locator("video")));
    await verify("archive.zip", "application/zip", workbook, async () => {
      await expect(preview.getByText("archive.zip", { exact: true })).toBeVisible();
      await expect(preview.getByText(/application\/zip$/)).toBeVisible();
      await expect(preview.getByText("Preview not available for this file type")).toBeVisible();
      await expect(preview.getByRole("button", { name: "Download" })).toBeVisible();
    });
  } finally {
    await Promise.all(uploaded.map((id) => request.delete(`/api/v1/files/${id}`, { headers })));
  }
});
