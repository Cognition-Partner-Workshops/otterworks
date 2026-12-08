import { useCallback, useState, type ComponentType } from "react";
import type { FileItem } from "@/types";
import { AudioFilePreview } from "./audio-file-preview";
import { DocxFilePreview } from "./docx-file-preview";
import { GenericFilePreview, type GenericFilePreviewProps } from "./generic-file-preview";
import { ImageFilePreview } from "./image-file-preview";
import { PdfFilePreview } from "./pdf-file-preview";
import { SpreadsheetFilePreview } from "./spreadsheet-file-preview";
import { MAX_TEXT_PREVIEW_BYTES, TextFilePreview } from "./text-file-preview";
import { VideoFilePreview } from "./video-file-preview";

export interface FilePreviewRendererProps {
  fileName: string;
  mimeType: string;
  presignedUrl: string;
  onParseError: () => void;
}

interface PreviewDefinition {
  Component?: ComponentType<FilePreviewRendererProps>;
  maxBytes?: number;
}

const OFFICE_PREVIEW_MAX_BYTES = 10_000_000;
const textPreview = { Component: TextFilePreview, maxBytes: MAX_TEXT_PREVIEW_BYTES };

const previewsByMimeType = new Map<string, PreviewDefinition>([
  ["application/pdf", { Component: PdfFilePreview }],
  ["application/json", textPreview],
  ["application/xml", textPreview],
  ["application/javascript", textPreview],
  ["application/typescript", textPreview],
  ["application/x-yaml", textPreview],
  ["application/x-sh", textPreview],
  ["application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", { Component: SpreadsheetFilePreview, maxBytes: OFFICE_PREVIEW_MAX_BYTES }],
  ["text/csv", { Component: SpreadsheetFilePreview, maxBytes: MAX_TEXT_PREVIEW_BYTES }],
  ["application/vnd.openxmlformats-officedocument.wordprocessingml.document", { Component: DocxFilePreview, maxBytes: OFFICE_PREVIEW_MAX_BYTES }],
]);

const previewsByMimePrefix: ReadonlyArray<readonly [string, PreviewDefinition]> = [
  ["audio/", { Component: AudioFilePreview }],
  ["image/", { Component: ImageFilePreview }],
  ["video/", { Component: VideoFilePreview }],
  ["text/", textPreview],
];

interface FilePreviewContentProps extends GenericFilePreviewProps {
  file: Pick<FileItem, "id" | "name" | "size" | "mimeType">;
  isUrlLoading: boolean;
  presignedUrl?: string;
}

export function FilePreviewContent({
  file,
  isUrlLoading,
  presignedUrl,
  isDownloading,
  onDownload,
}: FilePreviewContentProps) {
  const preview = previewsByMimeType.get(file.mimeType)
    ?? previewsByMimePrefix.find(([prefix]) => file.mimeType.startsWith(prefix))?.[1];
  const fallbackProps = { file, isDownloading, onDownload };

  if (preview?.maxBytes !== undefined) {
    if (file.size > preview.maxBytes) {
      return <GenericFilePreview {...fallbackProps} message="Too large to preview — download instead" />;
    }
    if (file.size === 0) {
      return <GenericFilePreview {...fallbackProps} message="Empty file" />;
    }
  }

  if (preview?.Component && isUrlLoading) {
    return (
      <div className="w-full text-center py-8" role="status" aria-label="Loading preview">
        <div className="w-6 h-6 border-2 border-otter-600 border-t-transparent rounded-full animate-spin mx-auto" />
      </div>
    );
  }

  if (!isUrlLoading && !presignedUrl) {
    return <GenericFilePreview {...fallbackProps} message="No download URL available" />;
  }

  if (!preview?.Component || !presignedUrl) {
    return <GenericFilePreview {...fallbackProps} />;
  }

  return (
    <PreviewRenderer
      key={JSON.stringify([file.id, file.mimeType, presignedUrl])}
      {...fallbackProps}
      Component={preview.Component}
      presignedUrl={presignedUrl}
    />
  );
}

function PreviewRenderer({
  Component,
  presignedUrl,
  ...fallbackProps
}: GenericFilePreviewProps & {
  Component: ComponentType<FilePreviewRendererProps>;
  presignedUrl: string;
}) {
  const [parseFailed, setParseFailed] = useState(false);
  const onParseError = useCallback(() => setParseFailed(true), []);

  if (parseFailed) {
    return <GenericFilePreview {...fallbackProps} message="Could not load preview" />;
  }

  return (
    <Component
      fileName={fallbackProps.file.name}
      mimeType={fallbackProps.file.mimeType}
      presignedUrl={presignedUrl}
      onParseError={onParseError}
    />
  );
}
