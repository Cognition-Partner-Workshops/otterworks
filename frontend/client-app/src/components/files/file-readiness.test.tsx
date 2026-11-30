import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import toast from "react-hot-toast";
import { describe, expect, it, vi } from "vitest";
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
