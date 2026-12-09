import { Capacitor } from "@capacitor/core";
import { Directory, Filesystem } from "@capacitor/filesystem";
import { filesApi } from "./api";

export interface DownloadResult {
  savedToFiles: boolean;
  fileName: string;
}

export function sanitizeFileName(name: string): string {
  const base = name.split(/[/\\]/).pop()?.replace(/\0/g, "").trim() ?? "";
  if (!base || base === "." || base === "..") {
    return "download";
  }
  return base;
}

function splitFileName(fileName: string): { stem: string; ext: string } {
  const dotIdx = fileName.lastIndexOf(".");
  if (dotIdx <= 0) {
    return { stem: fileName, ext: "" };
  }
  return {
    stem: fileName.slice(0, dotIdx),
    ext: fileName.slice(dotIdx),
  };
}

async function allocateUniqueFileName(desiredName: string): Promise<string> {
  const { stem, ext } = splitFileName(desiredName);
  let candidate = desiredName;
  for (let suffix = 2; suffix <= 1000; suffix++) {
    try {
      await Filesystem.stat({ path: candidate, directory: Directory.Documents });
      candidate = `${stem} (${suffix})${ext}`;
    } catch {
      return candidate;
    }
  }
  return `${stem} (${Date.now()})${ext}`;
}

export async function downloadFromUrl(url: string, name: string): Promise<DownloadResult> {
  const safeName = sanitizeFileName(name);

  if (Capacitor.getPlatform() === "ios") {
    const fileName = await allocateUniqueFileName(safeName);
    await Filesystem.downloadFile({
      url,
      path: fileName,
      directory: Directory.Documents,
      recursive: true,
    });
    return { savedToFiles: true, fileName };
  }

  const a = document.createElement("a");
  a.href = url;
  a.download = safeName;
  a.rel = "noopener";
  document.body.appendChild(a);
  a.click();
  a.remove();
  return { savedToFiles: false, fileName: safeName };
}

export async function downloadFile(id: string, name: string): Promise<DownloadResult> {
  const url = await filesApi.getDownloadUrl(id);
  return downloadFromUrl(url, name);
}
