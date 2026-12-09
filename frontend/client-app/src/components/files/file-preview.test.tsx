import { Buffer } from "node:buffer";
import { render, screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { billingServer } from "../../test-setup";
import { TextFilePreview } from "./file-preview";

const fileUrl = "https://files.example.com/preview.txt";
const unicodeText = "café — 日本語 ✓";

describe("TextFilePreview", () => {
  it.each([
    ["UTF-8 without a charset", Buffer.from(unicodeText), "text/plain", unicodeText],
    ["UTF-8 with a BOM", Buffer.from("\uFEFF" + unicodeText), "text/plain; charset=windows-1252", unicodeText],
    ["UTF-16LE with a BOM", Buffer.from("\uFEFF" + unicodeText, "utf16le"), "text/plain", unicodeText],
    ["UTF-16BE with a BOM", Buffer.from("\uFEFF" + unicodeText, "utf16le").swap16(), "text/plain", unicodeText],
    ["a declared charset", Uint8Array.of(0x63, 0x61, 0x66, 0xe9, 0x20, 0x97), 'text/plain; charset="windows-1252"', "café —"],
    ["an unknown charset", Buffer.from(unicodeText), "text/plain; charset=unknown", unicodeText],
  ])("renders %s from the presigned response", async (_label, bytes, contentType, expected) => {
    billingServer.use(
      http.get(fileUrl, () => HttpResponse.arrayBuffer(Uint8Array.from(bytes).buffer, {
        headers: { "Content-Type": contentType },
      })),
    );

    render(<TextFilePreview presignedUrl={fileUrl} fileName="preview.txt" />);

    expect((await screen.findByText(expected)).textContent).toBe(expected);
  });

  it("does not render half of a character at the preview byte limit", async () => {
    const prefix = "a".repeat(499_998);
    const bytes = new TextEncoder().encode(prefix + "✓");
    billingServer.use(
      http.get(fileUrl, ({ request }) => {
        expect(request.headers.get("Range")).toBe("bytes=0-499999");
        return HttpResponse.arrayBuffer(bytes.slice(0, 500_000).buffer, {
          status: 206,
          headers: { "Content-Type": "text/plain", "Content-Range": "bytes 0-499999/500001" },
        });
      }),
    );

    render(<TextFilePreview presignedUrl={fileUrl} fileName="preview.txt" />);

    expect(await screen.findByText(/File truncated/)).toBeInTheDocument();
    expect(screen.getByText(/^a+$/).textContent).toBe(prefix);
  });

  it("renders a complete file returned with a range response", async () => {
    const bytes = new TextEncoder().encode(unicodeText);
    billingServer.use(
      http.get(fileUrl, () => HttpResponse.arrayBuffer(bytes.buffer, {
        status: 206,
        headers: { "Content-Type": "text/plain", "Content-Range": `bytes 0-${bytes.length - 1}/${bytes.length}` },
      })),
    );

    render(<TextFilePreview presignedUrl={fileUrl} fileName="preview.txt" />);

    expect(await screen.findByText(unicodeText)).toBeInTheDocument();
    expect(screen.queryByText(/File truncated/)).not.toBeInTheDocument();
  });
});
