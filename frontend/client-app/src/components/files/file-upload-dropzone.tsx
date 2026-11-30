import { useCallback, useState, useRef, useEffect, useImperativeHandle, forwardRef } from "react";
import type { Ref } from "react";
import { useDropzone } from "react-dropzone";
import { Upload, X, FileIcon, CheckCircle2, AlertCircle, RotateCcw } from "lucide-react";
import { cn, formatFileSize } from "@/lib/utils";
import { getUploadFailure, UPLOAD_STUCK_THRESHOLD_MS, uploadCopy } from "./upload-guidance";

interface FileUploadDropzoneProps {
  uploadFile: (
    file: File,
    options: { onProgress: (percent: number) => void; signal: AbortSignal },
  ) => Promise<void>;
  onUploadComplete?: () => void;
  onUploadUnconfirmed?: () => void;
  onDismiss?: () => void;
  className?: string;
}

export interface FileUploadDropzoneHandle {
  addFiles: (files: File[]) => void;
}

interface UploadingFile {
  id: string;
  file: File;
  progress: number;
  status: "uploading" | "finishing" | "stuck" | "done" | "error";
  failure?: ReturnType<typeof getUploadFailure>;
  abortController?: AbortController;
  uploadFile: FileUploadDropzoneProps["uploadFile"];
}

let fileIdCounter = 0;

export const FileUploadDropzone = forwardRef(function FileUploadDropzone(
  { uploadFile, onUploadComplete, onUploadUnconfirmed, onDismiss, className }: FileUploadDropzoneProps,
  ref: Ref<FileUploadDropzoneHandle>,
) {
  const [uploadingFiles, setUploadingFiles] = useState<UploadingFile[]>([]);
  const [dismissing, setDismissing] = useState(false);
  const dismissTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const onDismissRef = useRef(onDismiss);
  const finishingTimers = useRef(new Map<AbortController, ReturnType<typeof setTimeout> | null>());

  useEffect(() => {
    onDismissRef.current = onDismiss;
  }, [onDismiss]);

  useEffect(() => {
    const timers = finishingTimers.current;
    return () => {
      timers.forEach((timer) => {
        if (timer !== null) clearTimeout(timer);
      });
      timers.clear();
    };
  }, []);

  useEffect(() => {
    if (uploadingFiles.length === 0) {
      setDismissing(false);
      return;
    }
    const allDone = uploadingFiles.every((f) => f.status === "done");
    if (allDone) {
      setDismissing(true);
      dismissTimerRef.current = setTimeout(() => {
        setUploadingFiles([]);
        setDismissing(false);
        onDismissRef.current?.();
      }, 3000);
    } else {
      setDismissing(false);
      if (dismissTimerRef.current) {
        clearTimeout(dismissTimerRef.current);
        dismissTimerRef.current = null;
      }
    }

    return () => {
      if (dismissTimerRef.current) {
        clearTimeout(dismissTimerRef.current);
      }
    };
  }, [uploadingFiles]);

  const startUpload = useCallback(
    (entry: UploadingFile) => {
      entry.abortController?.abort();
      const abortController = new AbortController();
      const timers = finishingTimers.current;
      timers.set(abortController, null);
      const clearFinishingTimer = () => {
        const timer = timers.get(abortController);
        if (timer != null) clearTimeout(timer);
        timers.delete(abortController);
      };
      abortController.signal.addEventListener("abort", clearFinishingTimer, { once: true });

      setUploadingFiles((prev) =>
        prev.map((f) =>
          f.id === entry.id
            ? { ...f, status: "uploading" as const, progress: 0, failure: undefined, abortController }
            : f,
        ),
      );

      entry.uploadFile(entry.file, {
        onProgress: (percent) => {
          if (!timers.has(abortController)) return;
          if (percent === 100 && timers.get(abortController) === null) {
            timers.set(abortController, setTimeout(() => {
              setUploadingFiles((prev) =>
                prev.map((f) =>
                  f.abortController === abortController && f.status === "finishing"
                    ? { ...f, status: "stuck" as const }
                    : f,
                ),
              );
              onUploadUnconfirmed?.();
            }, UPLOAD_STUCK_THRESHOLD_MS));
          }
          setUploadingFiles((prev) =>
            prev.map((f) =>
              f.abortController === abortController && f.status === "uploading"
                ? { ...f, progress: percent, status: percent === 100 ? "finishing" : "uploading" }
                : f,
            ),
          );
        },
        signal: abortController.signal,
      })
        .then(() => {
          if (abortController.signal.aborted) return;
          setUploadingFiles((prev) =>
            prev.map((f) =>
              f.abortController === abortController
                ? { ...f, status: "done" as const, progress: 100, abortController: undefined }
                : f,
            ),
          );
          onUploadComplete?.();
        })
        .catch((error: unknown) => {
          if (abortController.signal.aborted) return;
          const failure = getUploadFailure(error);
          setUploadingFiles((prev) =>
            prev.map((f) =>
              f.abortController === abortController
                ? { ...f, status: "error" as const, failure, abortController: undefined }
                : f,
            ),
          );
          if (failure.canRetry) onUploadUnconfirmed?.();
        })
        .finally(clearFinishingTimer);
    },
    [onUploadComplete, onUploadUnconfirmed],
  );

  const addFiles = useCallback(
    (files: File[]) => {
      const newFiles: UploadingFile[] = files.map((file) => ({
        id: `upload-${++fileIdCounter}`,
        file,
        progress: 0,
        status: "uploading" as const,
        uploadFile,
      }));
      setUploadingFiles((prev) => [...prev, ...newFiles]);
      newFiles.forEach((entry) => startUpload(entry));
    },
    [startUpload, uploadFile],
  );

  useImperativeHandle(ref, () => ({ addFiles }), [addFiles]);

  const cancelUpload = (id: string) => {
    const entry = uploadingFiles.find((f) => f.id === id);
    entry?.abortController?.abort();
    setUploadingFiles((prev) => prev.filter((f) => f.id !== id));
  };

  const retryUpload = (id: string) => {
    const entry = uploadingFiles.find((f) => f.id === id);
    if (entry) startUpload(entry);
  };

  const clearCompleted = () => {
    setUploadingFiles((prev) => prev.filter((f) => f.status !== "done"));
  };

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop: addFiles,
    multiple: true,
  });

  return (
    <div className={className}>
      <div
        {...getRootProps()}
        className={cn(
          "border-2 border-dashed rounded-xl p-8 text-center cursor-pointer transition",
          isDragActive
            ? "border-otter-500 bg-otter-50"
            : "border-gray-300 hover:border-otter-400 hover:bg-gray-50",
        )}
      >
        <input {...getInputProps()} />
        <Upload
          size={32}
          className={cn(
            "mx-auto mb-3",
            isDragActive ? "text-otter-600" : "text-gray-400",
          )}
        />
        {isDragActive ? (
          <p className="text-sm text-otter-600 font-medium">{uploadCopy.drop}</p>
        ) : (
          <>
            <p className="text-sm text-gray-600 font-medium">
              {uploadCopy.browse}
            </p>
            <p className="text-xs text-gray-400 mt-1">
              {uploadCopy.limit}
            </p>
          </>
        )}
      </div>

      {uploadingFiles.length > 0 && (
        <div className="mt-4 space-y-2">
          <div className="flex items-center justify-between">
            <p className="text-sm font-medium text-gray-700">
              {dismissing ? (
                <span className="flex items-center gap-1.5 text-green-600">
                  <CheckCircle2 size={14} />
                  {uploadCopy.complete}
                </span>
              ) : (
                uploadCopy.uploads
              )}
            </p>
            {!dismissing && (
              <button
                onClick={clearCompleted}
                className="text-xs text-gray-500 hover:text-gray-700"
              >
                {uploadCopy.clearCompleted}
              </button>
            )}
          </div>
          {uploadingFiles.map((item) => (
            <div
              key={item.id}
              className="flex items-center gap-3 p-2 bg-white rounded-lg border border-gray-200"
            >
              <FileIcon size={16} className="text-gray-400 flex-shrink-0" />
              <div className="flex-1 min-w-0">
                <p className="text-sm text-gray-700 truncate">{item.file.name}</p>
                <div className="flex items-center gap-2">
                  <p className="text-xs text-gray-400">{formatFileSize(item.file.size)}</p>
                  {item.status === "uploading" && (
                    <p className="text-xs text-otter-600 font-medium">{item.progress}%</p>
                  )}
                </div>
                {item.status === "uploading" && (
                  <div className="mt-1 h-1.5 w-full bg-gray-100 rounded-full overflow-hidden">
                    <div
                      className="h-full bg-otter-500 rounded-full transition-all duration-300"
                      style={{ width: `${item.progress}%` }}
                    />
                  </div>
                )}
                {(item.status === "finishing" || item.status === "stuck" || item.failure) && (
                  <div role="status" className={cn("text-xs mt-0.5", item.failure ? "text-red-600" : "text-gray-600")}>
                    {item.status === "finishing" && <p>{uploadCopy.finishing}</p>}
                    {item.status === "stuck" && (
                      <>
                        <p>{uploadCopy.stuck}</p>
                        <p>{uploadCopy.retryGuidance}</p>
                      </>
                    )}
                    {item.failure && (
                      <>
                        <p>{uploadCopy.failed} {item.failure.nextStep}</p>
                        {item.failure.supportReference && (
                          <p className="break-all">{uploadCopy.supportReference} {item.failure.supportReference}</p>
                        )}
                      </>
                    )}
                  </div>
                )}
              </div>
              {item.status === "done" && (
                <CheckCircle2 size={16} className="text-green-500 flex-shrink-0" />
              )}
              {(item.status === "stuck" || item.failure?.canRetry) && (
                <button
                  onClick={() => retryUpload(item.id)}
                  className="p-1 text-gray-400 hover:text-otter-600 transition"
                  aria-label={uploadCopy.retry}
                  title={uploadCopy.retry}
                >
                  <RotateCcw size={14} />
                </button>
              )}
              {item.status === "error" && <AlertCircle size={16} className="text-red-500 flex-shrink-0" />}
              {item.abortController && (
                <button
                  onClick={() => cancelUpload(item.id)}
                  className="p-1 text-gray-400 hover:text-red-500 transition flex-shrink-0"
                  aria-label={uploadCopy.cancel}
                  title={uploadCopy.cancel}
                >
                  <X size={14} />
                </button>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
});
