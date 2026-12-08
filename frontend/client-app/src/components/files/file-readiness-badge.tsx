import type { FileReadiness } from "@/types";

const badges = {
  processing: { label: "Processing…", color: "bg-amber-100 text-amber-800" },
  ready: { label: "Ready to share", color: "bg-green-100 text-green-800" },
  failed: { label: "Couldn't process", color: "bg-red-100 text-red-800" },
};

export function FileReadinessBadge({ status, statusReason }: Pick<FileReadiness, "status" | "statusReason">) {
  const { label, color } = badges[status];
  return (
    <span
      className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium ${color}`}
      title={status === "failed" ? statusReason ?? undefined : undefined}
    >
      {label}
    </span>
  );
}
