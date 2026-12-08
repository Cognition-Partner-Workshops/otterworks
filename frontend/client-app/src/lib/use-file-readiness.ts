import { useEffect, useRef } from "react";
import { queryOptions, useQueries } from "@tanstack/react-query";
import toast from "react-hot-toast";
import { filesApi } from "@/lib/api";
import type { FileItem } from "@/types";

export function useFileReadiness(files: FileItem[]): FileItem[] {
  const processing = files.filter((file) => file.status === "processing");
  const results = useQueries({
    queries: processing.map(({ id }) => queryOptions({
      queryKey: ["file-readiness", id],
      queryFn: ({ signal }) => filesApi.getStatus(id, signal),
      staleTime: Infinity,
      retry: false,
      refetchInterval: (query) =>
        !query.state.data || query.state.data.status === "processing" ? 2000 : false,
    })),
  });

  const readinessById = new Map(processing.map(({ id }, index) => [id, results[index].data]));
  const visibleFiles = files.map((file) => {
    const readiness = readinessById.get(file.id);
    if (!readiness) return file;
    const { status, readyAt, statusReason } = readiness;
    return { ...file, status, readyAt, statusReason };
  });
  const previousStatuses = useRef(new Map<string, FileItem["status"]>());

  useEffect(() => {
    const nextStatuses = new Map<string, FileItem["status"]>();
    for (const file of visibleFiles) {
      if (previousStatuses.current.get(file.id) === "processing" && file.status === "ready") {
        toast.success(`${file.name} is ready to share`);
      }
      nextStatuses.set(file.id, file.status);
    }
    previousStatuses.current = nextStatuses;
  }, [visibleFiles]);

  return visibleFiles;
}
