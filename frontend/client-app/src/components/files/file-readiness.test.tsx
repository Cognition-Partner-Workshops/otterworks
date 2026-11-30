import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import toast from "react-hot-toast";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { FileCard } from "./file-card";
import { FileReadinessBadge } from "./file-readiness-badge";
import { FileShareButton } from "./file-share-button";
import { ShareDialog } from "./share-dialog";

describe("file readiness controls", () => {
  it.each([
    ["processing", "Processing…", false, "Sharing is available after processing finishes."],
    ["ready", "Ready to share", true, undefined],
    ["failed", "Couldn't process", false, "This file couldn't be processed and can't be shared."],
  ] as const)("shows %s and enables Share only when ready", (status, label, canShare, tooltip) => {
    const statusReason = status === "failed" ? "Size mismatch" : null;
    render(
      <>
        <FileReadinessBadge status={status} statusReason={statusReason} />
        <FileShareButton status={status}>Share</FileShareButton>
      </>,
    );

    const badge = screen.getByText(label);
    if (statusReason) expect(badge).toHaveAttribute("title", statusReason);
    const share = screen.getByRole("button", { name: /^Share/ });
    if (canShare) {
      expect(share).toBeEnabled();
    } else {
      expect(share).toBeDisabled();
      expect(share.parentElement).toHaveAttribute("title", tooltip);
    }
  });

  it.each([
    ["processing", "Sharing is available after processing finishes."],
    ["failed", "This file couldn't be processed and can't be shared."],
  ] as const)("does not open file details when the %s Share tooltip is clicked", (status, tooltip) => {
    const onShare = vi.fn();
    render(
      <MemoryRouter initialEntries={["/files"]}>
        <Routes>
          <Route path="/files" element={
            <FileCard
              file={{
                id: "one", name: "one.txt", status, readyAt: null, statusReason: null,
                mimeType: "text/plain", size: 1, parentId: null, ownerId: "owner", ownerName: "",
                isFolder: false, path: "/one.txt", sharedWith: [], tags: [],
                createdAt: "", updatedAt: "", versions: [],
              }}
              onShare={onShare}
            />
          } />
          <Route path="/files/one" element={<h1>File details</h1>} />
        </Routes>
      </MemoryRouter>,
    );

    fireEvent.click(screen.getByRole("button", { name: "" }));
    fireEvent.click(screen.getByTitle(tooltip));

    expect(screen.queryByRole("heading", { name: "File details" })).not.toBeInTheDocument();
    expect(screen.getByTitle(tooltip)).toBeInTheDocument();
    expect(onShare).not.toHaveBeenCalled();
  });

  it("explains the share conflict and asks the page to refresh", async () => {
    const onNotReady = vi.fn();
    const notify = vi.spyOn(toast, "error").mockReturnValue("toast");
    render(
      <ShareDialog
        fileId="one"
        fileName="one.txt"
        sharedWith={[]}
        onShare={vi.fn().mockRejectedValue({
          isAxiosError: true,
          response: { status: 409, data: { error: "file_not_ready" } },
        })}
        onNotReady={onNotReady}
        onClose={vi.fn()}
      />,
    );

    fireEvent.change(screen.getByPlaceholderText("Add people by email"), { target: { value: "test@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Share" }));
    await waitFor(() => expect(onNotReady).toHaveBeenCalledTimes(1));
    expect(notify).toHaveBeenCalledWith("This file isn't ready to share yet. Check its processing status in Files.");
    notify.mockRestore();
  });
});
