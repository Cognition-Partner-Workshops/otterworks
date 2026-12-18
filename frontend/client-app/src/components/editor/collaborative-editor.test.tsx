import { render } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { WebsocketProvider } from "y-websocket";
import { CollaborativeEditor } from "./collaborative-editor";

it("releases the collaboration awareness timer when the editor unmounts", () => {
  const connect = vi.spyOn(WebsocketProvider.prototype, "connect").mockImplementation(() => {});
  try {
    const { unmount } = render(<CollaborativeEditor documentId="voyage" />);
    expect(connect).toHaveBeenCalledTimes(1);
    const { awareness } = connect.mock.contexts[0] as WebsocketProvider;
    const destroyAwareness = vi.spyOn(awareness, "destroy");
    try {
      unmount();
      expect(destroyAwareness).toHaveBeenCalledOnce();
    } finally {
      if (!destroyAwareness.mock.calls.length) awareness.destroy();
      destroyAwareness.mockRestore();
    }
  } finally {
    connect.mockRestore();
  }
});
