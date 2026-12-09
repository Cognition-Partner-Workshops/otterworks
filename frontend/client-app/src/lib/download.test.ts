import { describe, it, expect, vi, beforeEach } from "vitest";

const { getPlatformMock, statMock, downloadFileMock, getDownloadUrlMock } = vi.hoisted(() => ({
  getPlatformMock: vi.fn(),
  statMock: vi.fn(),
  downloadFileMock: vi.fn(),
  getDownloadUrlMock: vi.fn(),
}));

vi.mock("@capacitor/core", () => ({
  Capacitor: {
    getPlatform: getPlatformMock,
  },
}));

vi.mock("@capacitor/filesystem", () => ({
  Directory: { Documents: "DOCUMENTS" },
  Filesystem: {
    stat: statMock,
    downloadFile: downloadFileMock,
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
    getDownloadUrlMock.mockResolvedValue("https://bucket.s3.amazonaws.com/file-1?X-Amz-Signature=abc");
  });

  it("downloads directly via Capacitor Filesystem on iOS to bypass WebView CORS", async () => {
    getPlatformMock.mockReturnValue("ios");
    statMock.mockRejectedValue(new Error("File does not exist"));
    downloadFileMock.mockResolvedValue({ path: "file:///Documents/Harbor%20report.txt" });

    const result = await downloadFile("file-1", "Harbor report.txt");

    expect(result).toEqual({ savedToFiles: true, fileName: "Harbor report.txt" });
    expect(downloadFileMock).toHaveBeenCalledWith({
      url: "https://bucket.s3.amazonaws.com/file-1?X-Amz-Signature=abc",
      path: "Harbor report.txt",
      directory: "DOCUMENTS",
      recursive: true,
    });
  });

  it("allocates a non-conflicting filename when a same-name offline copy already exists", async () => {
    getPlatformMock.mockReturnValue("ios");
    statMock
      .mockResolvedValueOnce({ type: "file", size: 25 })
      .mockRejectedValueOnce(new Error("File does not exist"));
    downloadFileMock.mockResolvedValue({ path: "file:///Documents/Harbor%20report%20(2).txt" });

    const result = await downloadFile("file-2", "Harbor report.txt");

    expect(result).toEqual({ savedToFiles: true, fileName: "Harbor report (2).txt" });
    expect(downloadFileMock).toHaveBeenCalledWith({
      url: "https://bucket.s3.amazonaws.com/file-1?X-Amz-Signature=abc",
      path: "Harbor report (2).txt",
      directory: "DOCUMENTS",
      recursive: true,
    });
  });

  it("propagates errors when native download fails", async () => {
    getPlatformMock.mockReturnValue("ios");
    statMock.mockRejectedValue(new Error("File does not exist"));
    downloadFileMock.mockRejectedValue(new Error("Error downloading file"));

    await expect(downloadFile("file-1", "Harbor report.txt")).rejects.toThrow("Error downloading file");
  });

  it("retains anchor download on web and Android", async () => {
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    for (const platform of ["web", "android"]) {
      getPlatformMock.mockReturnValue(platform);
      const result = await downloadFile("file-1", "Harbor report.txt");
      expect(result).toEqual({ savedToFiles: false, fileName: "Harbor report.txt" });
    }

    expect(clickSpy).toHaveBeenCalledTimes(2);
    expect(downloadFileMock).not.toHaveBeenCalled();
    clickSpy.mockRestore();
  });
});
