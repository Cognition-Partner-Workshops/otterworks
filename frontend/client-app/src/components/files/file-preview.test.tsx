import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { utils, write } from "xlsx";
import { FilePreviewContent } from "./file-preview";

const presignedUrl = "https://storage.example/file";
const archive = { id: "file-1", name: "archive.zip", mimeType: "application/zip", size: 1024 };
const spreadsheetMime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";

function renderPreview(overrides: Partial<React.ComponentProps<typeof FilePreviewContent>> = {}) {
  const props = {
    file: archive,
    presignedUrl,
    isUrlLoading: false,
    isDownloading: false,
    onDownload: vi.fn(),
    ...overrides,
  };
  return { ...render(<FilePreviewContent {...props} />), props };
}

afterEach(() => vi.unstubAllGlobals());

describe("FilePreviewContent", () => {
  it.each(["audio/mpeg", "audio/wav"])("uses native controls for %s and offers Download on media failure", (mimeType) => {
    const file = { ...archive, name: "campaign-audio", mimeType };
    const { props } = renderPreview({ file });

    const audio = screen.getByLabelText(file.name);
    expect(audio.tagName).toBe("AUDIO");
    expect(audio).toHaveAttribute("controls");
    expect(audio).toHaveAttribute("src", presignedUrl);
    expect(audio).not.toHaveAttribute("autoplay");

    fireEvent.error(audio);
    expect(screen.getByText("Could not load preview")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Download" }));
    expect(props.onDownload).toHaveBeenCalledOnce();
  });

  it("shows the generic fallback with metadata and Download for an archive", () => {
    const { props } = renderPreview();

    expect(screen.getByText("Preview not available for this file type")).toBeVisible();
    expect(screen.getByText("archive.zip")).toBeVisible();
    expect(screen.getByText("1 KB · application/zip")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Download" }));
    expect(props.onDownload).toHaveBeenCalledOnce();
  });

  it("waits for the presigned URL and shows an error if it is unavailable", () => {
    const file = { ...archive, name: "report.pdf", mimeType: "application/pdf" };
    const { props, rerender } = renderPreview({ file, isUrlLoading: true, presignedUrl: undefined });

    expect(screen.getByRole("status", { name: "Loading preview" })).toBeVisible();
    expect(screen.queryByText("No download URL available")).not.toBeInTheDocument();

    rerender(<FilePreviewContent {...props} isUrlLoading={false} />);
    expect(screen.getByText("No download URL available")).toBeVisible();
    expect(screen.getByRole("button", { name: "Download" })).toBeVisible();
  });

  it.each([
    ["text/plain", 500_001],
    ["text/csv", 500_001],
    ["application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", 10_000_001],
    ["application/vnd.openxmlformats-officedocument.wordprocessingml.document", 10_000_001],
  ])("shows a download instead of loading oversized %s bytes", (mimeType, size) => {
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    const { props } = renderPreview({ file: { ...archive, mimeType, size } });

    expect(screen.getByText("Too large to preview — download instead")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Download" }));
    expect(props.onDownload).toHaveBeenCalledOnce();
    expect(fetch).not.toHaveBeenCalled();
  });

  it("shows a note for an empty text file", () => {
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    renderPreview({ file: { ...archive, mimeType: "text/plain", size: 0 } });

    expect(screen.getByText("Empty file")).toBeVisible();
    expect(fetch).not.toHaveBeenCalled();
  });

  it.each([46, 500_000])("shows no truncation warning when a 206 response contains all %i bytes", async (size) => {
    const text = "a".repeat(size);
    const fetch = vi.fn().mockResolvedValue(new Response(text, {
      status: 206,
      headers: { "Content-Range": `bytes 0-${size - 1}/${size}` },
    }));
    vi.stubGlobal("fetch", fetch);

    renderPreview({ file: { ...archive, name: "notes.txt", mimeType: "text/plain", size } });

    expect(await screen.findByText("1 line")).toBeVisible();
    expect(screen.getByRole("row").lastElementChild?.textContent).toBe(text);
    expect(screen.queryByText(/File truncated/)).not.toBeInTheDocument();
  });

  it("caps the displayed spreadsheet range and notes truncation", async () => {
    const workbook = utils.book_new();
    const sheet = utils.aoa_to_sheet([["first"]]);
    utils.sheet_add_aoa(sheet, [["excluded column"]], { origin: "AY1" });
    utils.sheet_add_aoa(sheet, [["excluded row"]], { origin: "A201" });
    utils.book_append_sheet(workbook, sheet, "Report");
    const bytes = write(workbook, { type: "array", bookType: "xlsx" });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(bytes)));

    renderPreview({ file: { ...archive, name: "report.xlsx", mimeType: spreadsheetMime } });

    expect(await screen.findByText("first", { selector: "td" })).toBeVisible();
    expect(screen.getByText(/showing first 200 rows and 50 columns/)).toBeVisible();
    expect(screen.queryByText("excluded column")).not.toBeInTheDocument();
    expect(screen.queryByText("excluded row")).not.toBeInTheDocument();
  });

  it("shows the generic fallback when XLSX bytes are not a workbook", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("This is not an XLSX file")));

    renderPreview({ file: { ...archive, name: "corrupt.xlsx", mimeType: spreadsheetMime } });

    expect(await screen.findByText("Could not load preview")).toBeVisible();
    expect(screen.getByRole("button", { name: "Download" })).toBeVisible();
  });

  it("falls back on a content read failure and resets for a new URL", async () => {
    const file = { ...archive, name: "example.json", mimeType: "application/json" };
    const fetch = vi.fn()
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        text: () => Promise.reject(new Error("Unreadable preview body")),
      })
      .mockResolvedValueOnce(new Response('{"ready":true}'));
    vi.stubGlobal("fetch", fetch);
    const { props, rerender } = renderPreview({ file });

    expect(await screen.findByText("Could not load preview")).toBeVisible();
    expect(screen.getByText("example.json")).toBeVisible();
    expect(screen.getByRole("button", { name: "Download" })).toBeVisible();

    const newUrl = "https://storage.example/fresh-file";
    rerender(<FilePreviewContent {...props} presignedUrl={newUrl} />);
    expect(await screen.findByText('{"ready":true}')).toBeVisible();
    expect(fetch).toHaveBeenLastCalledWith(newUrl, { headers: { Range: "bytes=0-499999" } });
  });
});
