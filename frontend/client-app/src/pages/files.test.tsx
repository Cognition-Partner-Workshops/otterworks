import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { filesApi } from "@/lib/api";
import type { FileItem } from "@/types";
import FilesPage from "./files";

vi.mock("@/components/layout/app-shell", () => ({
  AppShell: ({ children }: { children: React.ReactNode }) => children,
}));

const { renderCard } = vi.hoisted(() => ({ renderCard: vi.fn() }));
vi.mock("@/components/files/file-card", async (importOriginal) => {
  const { FileCard } = await importOriginal<typeof import("@/components/files/file-card")>();
  return {
    FileCard: (props: React.ComponentProps<typeof FileCard>) => {
      renderCard(props.file.id);
      return <FileCard {...props} />;
    },
  };
});

it("only rerenders the selected card and skips listing work while typing a folder name", async () => {
  const files = Array.from({ length: 50 }, (_, index) => ({
    id: `file-${index}`,
    name: `Report ${index}.txt`,
    mimeType: "text/plain",
    size: index,
    updatedAt: new Date(2026, 0, 1).toISOString(),
  }) as FileItem);
  const list = vi.spyOn(filesApi, "list").mockResolvedValue({
    data: files, total: files.length, page: 1, pageSize: 50, hasMore: false,
  });
  const listFolders = vi.spyOn(filesApi, "listFolders").mockResolvedValue([]);
  try {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter><FilesPage /></MemoryRouter>
      </QueryClientProvider>
    );
    await screen.findByText(files[0].name);
    expect(renderCard).toHaveBeenCalledTimes(50);

    fireEvent.click(screen.getByRole("button", { name: "Select" }));
    renderCard.mockClear();
    fireEvent.click(screen.getAllByRole("checkbox")[0]);
    expect(screen.getByText("1 selected")).toBeInTheDocument();
    expect(renderCard.mock.calls).toEqual([[files[0].id]]);

    renderCard.mockClear();
    fireEvent.click(screen.getByRole("button", { name: "New folder" }));
    const name = screen.getByPlaceholderText("Folder name");
    fireEvent.change(name, { target: { value: "V" } });
    fireEvent.change(name, { target: { value: "Voyages" } });
    expect(name).toHaveValue("Voyages");
    expect(renderCard).not.toHaveBeenCalled();
  } finally {
    list.mockRestore();
    listFolders.mockRestore();
  }
});
