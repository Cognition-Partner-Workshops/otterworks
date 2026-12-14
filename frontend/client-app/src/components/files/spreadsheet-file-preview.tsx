import { useEffect, useState } from "react";
import type { WorkBook } from "xlsx";
import type { FilePreviewRendererProps } from "./file-preview";

const MAX_ROWS = 200;
const MAX_COLUMNS = 50;

type Spreadsheet = { workbook: WorkBook; utils: typeof import("xlsx").utils };

export function SpreadsheetFilePreview({ fileName, mimeType, presignedUrl, onParseError }: FilePreviewRendererProps) {
  const [spreadsheet, setSpreadsheet] = useState<Spreadsheet | null>(null);
  const [activeSheet, setActiveSheet] = useState(0);

  useEffect(() => {
    const controller = new AbortController();

    async function load() {
      try {
        const response = await fetch(presignedUrl, { signal: controller.signal });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const bytes = await response.arrayBuffer();
        const { read, utils } = await import("xlsx");
        if (controller.signal.aborted) return;

        const isCsv = mimeType === "text/csv";
        const workbook = isCsv
          ? read(`sep=,\n${new TextDecoder().decode(bytes)}`, { type: "string", raw: true })
          : read(bytes, { type: "array", cellHTML: false });
        if (!workbook.SheetNames.length || (!isCsv && workbook.bookType !== "xlsx")) {
          throw new Error("Invalid spreadsheet");
        }
        setSpreadsheet({ workbook, utils });
      } catch {
        if (!controller.signal.aborted) onParseError();
      }
    }

    void load();
    return () => controller.abort();
  }, [mimeType, presignedUrl, onParseError]);

  if (!spreadsheet) {
    return (
      <div className="w-full text-center py-8" role="status" aria-label="Loading preview">
        <div className="w-6 h-6 border-2 border-otter-600 border-t-transparent rounded-full animate-spin mx-auto" />
        <p className="text-xs text-gray-400 mt-2">Loading preview…</p>
      </div>
    );
  }

  const { workbook, utils } = spreadsheet;
  const sheetName = workbook.SheetNames[activeSheet];
  const sheet = workbook.Sheets[sheetName];
  const address = sheet?.["!ref"];
  const range = address ? utils.decode_range(address) : null;
  const rowCount = range ? range.e.r - range.s.r + 1 : 0;
  const columnCount = range ? range.e.c - range.s.c + 1 : 0;
  const rows = Math.min(rowCount, MAX_ROWS);
  const columns = Math.min(columnCount, MAX_COLUMNS);
  const truncated = rowCount > MAX_ROWS || columnCount > MAX_COLUMNS;

  return (
    <div className="w-full overflow-hidden rounded-lg border border-gray-200 bg-white">
      {mimeType !== "text/csv" && (
        <div className="flex overflow-x-auto border-b border-gray-200 bg-gray-50" role="group" aria-label="Sheets">
          {workbook.SheetNames.map((name, index) => (
            <button
              key={name}
              type="button"
              aria-pressed={index === activeSheet}
              onClick={() => setActiveSheet(index)}
              className={`shrink-0 border-b-2 px-4 py-2 text-xs font-medium ${
                index === activeSheet ? "border-otter-600 text-otter-600" : "border-transparent text-gray-600 hover:bg-gray-100"
              }`}
            >
              {name}
            </button>
          ))}
        </div>
      )}
      {range && rows > 0 && columns > 0 ? (
        <div className="max-h-[600px] overflow-auto">
          <table aria-label={`${fileName} — ${sheetName}`} className="min-w-full border-collapse text-sm text-gray-800">
            <tbody>
              {Array.from({ length: rows }, (_, row) => (
                <tr key={row} className="hover:bg-gray-50">
                  {Array.from({ length: columns }, (_, column) => {
                    const cell = sheet[utils.encode_cell({ r: range.s.r + row, c: range.s.c + column })];
                    return (
                      <td key={column} className="whitespace-pre border border-gray-200 px-3 py-1">
                        {cell ? utils.format_cell(cell) : ""}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="p-4 text-sm text-gray-500">This sheet is empty.</p>
      )}
      {truncated && (
        <p className="p-2 text-center text-xs text-amber-600">
          Preview truncated — showing first {rows} rows and {columns} columns. Download the file to see full contents.
        </p>
      )}
    </div>
  );
}
