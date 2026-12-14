import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { filesApi } from "@/lib/api";
import type { FileItem } from "@/types";
import FileDetailPage from "./file-detail";

vi.mock("@/components/layout/app-shell", () => ({
  AppShell: ({ children }: { children: ReactNode }) => children,
}));

afterEach(() => vi.restoreAllMocks());

it("shows PPTX metadata in the Preview panel and uses a fresh presigned URL for Download", async () => {
  const file: FileItem = {
    id: "deck",
    name: "slides.pptx",
    mimeType: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    size: 2048,
    parentId: null,
    ownerId: "owner",
    ownerName: "",
    isFolder: false,
    path: "",
    sharedWith: [],
    tags: [],
    createdAt: "2026-01-01T00:00:00Z",
    updatedAt: "2026-01-01T00:00:00Z",
    versions: [],
  };
  vi.spyOn(filesApi, "get").mockResolvedValue(file);
  const downloadUrl = "https://storage.example/deck?download";
  const getDownloadUrl = vi.spyOn(filesApi, "getDownloadUrl")
    .mockResolvedValueOnce("https://storage.example/deck?preview")
    .mockResolvedValueOnce(downloadUrl);
  const startDownload = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    startDownload(this.href, this.download);
  });

  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={["/files/deck"]}>
        <Routes>
          <Route path="/files/:id" element={<FileDetailPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>
  );

  const preview = within(await screen.findByRole("region", { name: "Preview" }));
  expect(await preview.findByText("Preview not available for this file type")).toBeVisible();
  expect(preview.getByText(file.name)).toBeVisible();
  expect(preview.getByText(`2 KB · ${file.mimeType}`)).toBeVisible();
  expect(startDownload).not.toHaveBeenCalled();

  fireEvent.click(preview.getByRole("button", { name: "Download" }));
  await waitFor(() => expect(startDownload).toHaveBeenCalledWith(downloadUrl, file.name));
  expect(getDownloadUrl.mock.calls).toEqual([[file.id], [file.id]]);
});
