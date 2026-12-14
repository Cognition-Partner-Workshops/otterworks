import type { FilePreviewRendererProps } from "./file-preview";

export function AudioFilePreview({ fileName, presignedUrl, onParseError }: FilePreviewRendererProps) {
  return (
    <audio
      aria-label={fileName}
      src={presignedUrl}
      controls
      preload="metadata"
      className="w-full"
      onError={onParseError}
    />
  );
}
