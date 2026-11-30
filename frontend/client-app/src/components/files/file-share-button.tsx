import type { ComponentPropsWithoutRef } from "react";
import type { FileReadinessStatus } from "@/types";
import { cn } from "@/lib/utils";

export function FileShareButton({
  status,
  className,
  ...props
}: ComponentPropsWithoutRef<"button"> & { status: FileReadinessStatus }) {
  const reason =
    status === "processing" ? "Sharing is available after processing finishes."
      : status === "failed" ? "This file couldn't be processed and can't be shared."
        : undefined;
  return (
    <div
      title={reason}
      onClick={reason ? (event) => {
        event.preventDefault();
        event.stopPropagation();
      } : undefined}
    >
      <button
        {...props}
        type="button"
        disabled={!!reason || props.disabled}
        aria-label={reason ? `Share — ${reason}` : undefined}
        className={cn(className, reason && "pointer-events-none opacity-50")}
      />
    </div>
  );
}
