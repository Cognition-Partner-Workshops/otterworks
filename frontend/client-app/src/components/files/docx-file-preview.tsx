import { useEffect, useRef, useState } from "react";
import type { FilePreviewRendererProps } from "./file-preview";

export function DocxFilePreview({ fileName, presignedUrl, onParseError }: FilePreviewRendererProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    const shadow = container.shadowRoot ?? container.attachShadow({ mode: "open" });
    const controller = new AbortController();
    const { signal } = controller;

    async function loadPreview() {
      const response = await fetch(presignedUrl, { signal });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const bytes = await response.arrayBuffer();
      if (signal.aborted) return;

      const { renderAsync } = await import("docx-preview");
      if (signal.aborted) return;

      const rendered = document.createElement("div");
      await renderAsync(bytes, rendered, undefined, {
        renderAltChunks: false,
        useBase64URL: true,
      });
      if (signal.aborted) return;

      for (const link of rendered.querySelectorAll("a[href]")) {
        const href = link.getAttribute("href") ?? "";
        if (!/^(?:https?:\/\/|mailto:|#)/i.test(href)) link.removeAttribute("href");
      }

      const pages = rendered.querySelector<HTMLElement>(".docx-wrapper");
      if (pages) {
        pages.style.width = "max-content";
        pages.style.minWidth = "100%";
      }

      shadow.replaceChildren(...rendered.childNodes);
      setLoading(false);
    }

    loadPreview().catch(() => {
      if (!signal.aborted) onParseError();
    });

    return () => {
      controller.abort();
      shadow.replaceChildren();
    };
  }, [presignedUrl, onParseError]);

  return (
    <div className="w-full min-w-0">
      {loading && (
        <div className="w-full text-center py-8" role="status" aria-label="Loading preview">
          <div className="w-6 h-6 border-2 border-otter-600 border-t-transparent rounded-full animate-spin mx-auto" />
          <p className="text-xs text-gray-400 mt-2">Loading preview…</p>
        </div>
      )}
      <div
        ref={containerRef}
        hidden={loading}
        role="region"
        aria-label={`Preview of ${fileName}`}
        className="max-h-[600px] overflow-auto rounded-lg border border-gray-200"
      />
    </div>
  );
}
