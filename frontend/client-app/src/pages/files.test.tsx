import type { ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { billingServer } from "@/test-setup";
import FilesPage from "./files";

vi.mock("@/components/layout/app-shell", () => ({
  AppShell: ({ children }: { children: ReactNode }) => <>{children}</>,
}));

it("appends the next sorted page, then starts over when the sort changes", async () => {
  const names = ["Alpha.txt", "Bravo.txt", "Zulu.txt"];
  const requests: string[] = [];
  let failNextPage = true;
  billingServer.use(
    http.get("*/api/v1/files", ({ request }) => {
      const params = new URL(request.url).searchParams;
      const sort = params.get("sort_by");
      const direction = params.get("sort_direction");
      const page = Number(params.get("page"));
      requests.push(`${params.get("folder_id")}:${sort}:${direction}:${page}`);
      if (page === 2 && failNextPage) {
        failNextPage = false;
        return new HttpResponse(null, { status: 503 });
      }
      const ordered = sort === "name" && direction === "asc" ? names : [...names].reverse();
      return HttpResponse.json({
        files: ordered.slice((page - 1) * 2, page * 2).map((name) => ({
          id: name,
          name,
          updated_at: "2026-01-01T00:00:00Z",
        })),
        total: 3,
        page,
        page_size: 2,
      });
    }),
    http.get("*/api/v1/folders", () => HttpResponse.json({ folders: [] })),
    http.get("*/api/v1/folders/big-folder", () => HttpResponse.json({ name: "Big folder" })),
  );
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/files?folder=big-folder"]}>
        <FilesPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );

  await screen.findByText("Zulu.txt");
  const sort = screen.getByRole("combobox", { name: "Sort files" });
  fireEvent.change(sort, { target: { value: "name-asc" } });
  await screen.findByText("Alpha.txt");
  expect(screen.queryByText("Zulu.txt")).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Load more" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Could not load more files");
  expect(screen.getByText("Alpha.txt")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Load more" }));
  await screen.findByText("Zulu.txt");
  expect(screen.getAllByText(/\.txt$/).map((element) => element.textContent)).toEqual(names);
  expect(screen.queryByRole("button", { name: "Load more" })).not.toBeInTheDocument();

  fireEvent.change(sort, { target: { value: "name-desc" } });
  await screen.findByText("Zulu.txt");
  expect(screen.queryByText("Alpha.txt")).not.toBeInTheDocument();
  fireEvent.change(sort, { target: { value: "name-asc" } });
  await screen.findByText("Alpha.txt");
  expect(screen.queryByText("Zulu.txt")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Load more" })).toBeInTheDocument();
  await waitFor(() => expect(requests).toEqual([
    "big-folder:updatedAt:desc:1",
    "big-folder:name:asc:1",
    "big-folder:name:asc:2",
    "big-folder:name:asc:2",
    "big-folder:name:desc:1",
    "big-folder:name:asc:1",
  ]));
});
