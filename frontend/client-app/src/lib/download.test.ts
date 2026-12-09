import { describe, it, expect, vi, beforeEach } from "vitest";

const { isNativePlatformMock, writeFileMock, getDownloadUrlMock } = vi.hoisted(() => ({
  isNativePlatformMock: vi.fn(),
  writeFileMock: vi.fn(),
  getDownloadUrlMock: vi.fn(),
}));

vi.mock("@capacitor/core", () => ({
  Capacitor: {
    isNativePlatform: isNativePlatformMock,
  },
}));

vi.mock("@capacitor/filesystem", () => ({
  Directory: { Documents: "DOCUMENTS" },
  Filesystem: {
    writeFile: writeFileMock,
  },
}));

vi.mock("./api", () => ({
  filesApi: {
    getDownloadUrl: getDownloadUrlMock,
  },
}));

import { downloadFile, sanitizeFileName } from "./download";

describe("sanitizeFileName", () => {
  it("keeps ordinary filenames with spaces", () => {
    expect(sanitizeFileName("Harbor report.txt")).toBe("Harbor report.txt");
  });

  it("strips directory traversal and path separators", () => {
    expect(sanitizeFileName("../../secret/report.pdf")).toBe("report.pdf");
    expect(sanitizeFileName("foo\\bar\\notes.txt")).toBe("notes.txt");
  });

  it("falls back for empty or dot-only names", () => {
    expect(sanitizeFileName("..")).toBe("download");
    expect(sanitizeFileName("   ")).toBe("download");
  });
});

describe("downloadFile", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getDownloadUrlMock.mockResolvedValue("http://127.0.0.1:4010/download/file-1");
  });

  it("writes base64 bytes to Documents via Capacitor Filesystem on native", async () => {
    isNativePlatformMock.mockReturnValue(true);
    writeFileMock.mockResolvedValue({ uri: "file:///Documents/Harbor%20report.txt" });
    const bytes = new TextEncoder().encode("Harbor report mock content");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        status: 200,
        arrayBuffer: async () => bytes.buffer,
      }),
    );

    const result = await downloadFile("file-1", "Harbor report.txt");

    expect(result).toEqual({ savedToFiles: true, fileName: "Harbor report.txt" });
    expect(writeFileMock).toHaveBeenCalledWith({
      path: "Harbor report.txt",
      data: btoa("Harbor report mock content"),
      directory: "DOCUMENTS",
      recursive: true,
    });
  });

  it("throws when native fetch returns a non-OK status", async () => {
    isNativePlatformMock.mockReturnValue(true);
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 404,
      }),
    );

    await expect(downloadFile("file-1", "Harbor report.txt")).rejects.toThrow("404");
    expect(writeFileMock).not.toHaveBeenCalled();
  });

  it("uses an anchor download on web", async () => {
    isNativePlatformMock.mockReturnValue(false);
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    const result = await downloadFile("file-1", "Harbor report.txt");

    expect(result).toEqual({ savedToFiles: false, fileName: "Harbor report.txt" });
    expect(clickSpy).toHaveBeenCalledTimes(1);
    expect(writeFileMock).not.toHaveBeenCalled();
    clickSpy.mockRestore();
  });
});
