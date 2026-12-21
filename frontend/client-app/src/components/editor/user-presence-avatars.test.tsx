import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import {
  UserPresenceAvatars,
  deduplicateCollaborators,
} from "./user-presence-avatars";
import type { Collaborator } from "@/types";

describe("UserPresenceAvatars", () => {
  it("deduplicates collaborators with the same userId and renders a single avatar and online count", () => {
    const collaborators: Collaborator[] = [
      {
        userId: "user-1",
        name: "Alice Smith",
        color: "#FF6B6B",
        isOnline: true,
      },
      {
        userId: "user-1",
        name: "Alice Smith",
        color: "#4ECDC4",
        isOnline: true,
      },
      {
        userId: "user-2",
        name: "Bob Jones",
        color: "#45B7D1",
        isOnline: false,
      },
    ];

    render(<UserPresenceAvatars collaborators={collaborators} />);

    expect(screen.getAllByTitle(/Alice Smith/)).toHaveLength(1);
    expect(screen.getAllByTitle(/Bob Jones/)).toHaveLength(1);
    expect(screen.getByText("1 online")).toBeInTheDocument();
  });

  it("prefers isOnline: true when duplicate userId entries have mixed online status", () => {
    const collaborators: Collaborator[] = [
      {
        userId: "user-1",
        name: "Alice Smith",
        color: "#FF6B6B",
        isOnline: false,
      },
      {
        userId: "user-1",
        name: "Alice Smith",
        color: "#FF6B6B",
        isOnline: true,
      },
    ];

    const deduped = deduplicateCollaborators(collaborators);
    expect(deduped).toHaveLength(1);
    expect(deduped[0].isOnline).toBe(true);

    render(<UserPresenceAvatars collaborators={collaborators} />);
    expect(screen.getByTitle("Alice Smith (online)")).toBeInTheDocument();
    expect(screen.getByText("1 online")).toBeInTheDocument();
  });

  it("computes remaining overflow count from deduplicated collaborators", () => {
    const collaborators: Collaborator[] = [
      { userId: "u1", name: "User One", color: "#111111", isOnline: true },
      { userId: "u1", name: "User One", color: "#111111", isOnline: true },
      { userId: "u2", name: "User Two", color: "#222222", isOnline: true },
      { userId: "u3", name: "User Three", color: "#333333", isOnline: true },
    ];

    render(<UserPresenceAvatars collaborators={collaborators} maxVisible={2} />);

    expect(screen.getByText("+1")).toBeInTheDocument();
    expect(screen.getByText("3 online")).toBeInTheDocument();
  });
});
