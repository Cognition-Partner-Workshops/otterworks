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

function arrayBufferToBase64(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer);
  const chunkSize = 0x8000;
  let binary = "";
  for (let i = 0; i < bytes.length; i += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunkSize));
  }
  return btoa(binary);
}

export async function downloadFromUrl(url: string, name: string): Promise<DownloadResult> {
  const safeName = sanitizeFileName(name);

  if (Capacitor.isNativePlatform()) {
    const response = await fetch(url);
    if (!response.ok) {
      throw new Error(`Download failed with status ${response.status}`);
    }
    const buffer = await response.arrayBuffer();
    const data = arrayBufferToBase64(buffer);
    await Filesystem.writeFile({
      path: safeName,
      data,
      directory: Directory.Documents,
      recursive: true,
    });
    return { savedToFiles: true, fileName: safeName };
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
