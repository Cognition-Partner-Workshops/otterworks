import { Archive, Download, File, Loader2, Presentation } from "lucide-react";
import { formatFileSize } from "@/lib/utils";
import type { FileItem } from "@/types";

export interface GenericFilePreviewProps {
  file: Pick<FileItem, "name" | "size" | "mimeType">;
  isDownloading: boolean;
  onDownload: () => void;
}

export function GenericFilePreview({
  file,
  isDownloading,
  onDownload,
  message = "Preview not available for this file type",
}: GenericFilePreviewProps & { message?: string }) {
  const Icon = file.mimeType === "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    ? Presentation
    : file.mimeType === "application/zip" ? Archive : File;

  return (
    <div className="min-w-0 text-center">
      <Icon size={64} className="text-gray-300 mx-auto mb-3" aria-hidden="true" />
      <p className="text-sm font-medium text-gray-700 break-all">{file.name}</p>
      <p className="mt-1 text-xs text-gray-500 break-all">
        {formatFileSize(file.size)} &middot; {file.mimeType}
      </p>
      <p className="mt-3 text-sm text-gray-500">{message}</p>
      <button
        type="button"
        disabled={isDownloading}
        onClick={onDownload}
        className="mx-auto mt-4 flex items-center gap-2 px-3 py-2 text-sm text-gray-700 bg-white border border-gray-300 rounded-lg hover:bg-gray-50 transition disabled:opacity-50 disabled:cursor-not-allowed"
      >
        {isDownloading ? <Loader2 size={16} className="animate-spin" /> : <Download size={16} />}
        {isDownloading ? "Downloading..." : "Download"}
      </button>
    </div>
  );
}
