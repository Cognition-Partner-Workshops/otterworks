import type { ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import toast from "react-hot-toast";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { FileItem, FileReadinessStatus } from "@/types";
import { filesApi } from "./api";
import { useFileReadiness } from "./use-file-readiness";

function file(id: string, status: FileReadinessStatus): FileItem {
  return {
    id, status, readyAt: null, statusReason: null, name: id, mimeType: "text/plain",
    size: 1, parentId: null, ownerId: "owner", ownerName: "", isFolder: false,
    path: `/${id}`, sharedWith: [], tags: [], createdAt: "", updatedAt: "", versions: [],
  };
}

function renderReadiness(files: FileItem[]) {
  const client = new QueryClient({ defaultOptions: { queries: { gcTime: Infinity } } });
  return renderHook(({ visible }) => useFileReadiness(visible), {
    initialProps: { visible: files },
    wrapper: ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    ),
  });
}

async function advance(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

describe("useFileReadiness", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => {
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  it("polls processing files only, announces ready once, and stops at terminal states", async () => {
    const getStatus = vi.spyOn(filesApi, "getStatus").mockImplementation(async (id) => ({
      fileId: id, status: "processing", readyAt: null, statusReason: null,
    }));
    const notify = vi.spyOn(toast, "success").mockReturnValue("toast");
    const { result, unmount } = renderReadiness([
      file("one.txt", "processing"), file("two.txt", "processing"),
      file("legacy.txt", "ready"), file("failed.txt", "failed"),
    ]);

    await advance(1000);
    expect(getStatus.mock.calls.map(([id]) => id)).toEqual(["one.txt", "two.txt"]);
    expect(notify).not.toHaveBeenCalled();

    getStatus.mockImplementation(async (id) => id === "one.txt"
      ? { fileId: id, status: "ready", readyAt: "2026-11-30T12:00:00Z", statusReason: null }
      : { fileId: id, status: "failed", readyAt: null, statusReason: "Size mismatch" });

    await advance(1100);
    expect(result.current).toMatchObject([
      { status: "ready", readyAt: "2026-11-30T12:00:00Z" },
      { status: "failed", statusReason: "Size mismatch" },
      { status: "ready" },
      { status: "failed" },
    ]);
    expect(notify).toHaveBeenCalledExactlyOnceWith("one.txt is ready to share");
    await advance(6000);
    expect(getStatus).toHaveBeenCalledTimes(4);
    expect(notify).toHaveBeenCalledTimes(1);
    unmount();
  });

  it("stops polling files when they are no longer visible", async () => {
    const getStatus = vi.spyOn(filesApi, "getStatus").mockResolvedValue({
      fileId: "one.txt", status: "processing", readyAt: null, statusReason: null,
    });
    const { rerender, unmount } = renderReadiness([file("one.txt", "processing")]);
    await advance(1000);
    rerender({ visible: [] });
    await advance(6000);
    expect(getStatus).toHaveBeenCalledTimes(1);
    unmount();
  });
});
