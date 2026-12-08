export function VideoFilePreview({ presignedUrl }: Readonly<{ presignedUrl: string }>) {
  return (
    <video src={presignedUrl} controls className="max-w-full max-h-[500px] rounded-lg">
      <track kind="captions" />
    </video>
  );
}
