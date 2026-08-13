import { useState } from "react";
import type { ToolCallEntry } from "../chatTypes";

// Tools that write a document to a workspace path -- their result is a real
// file the user will want back on disk, not just text in the transcript.
const EXPORTABLE_TOOLS = new Set([
  "write_file",
  "write_docx",
  "edit_docx_paragraph",
  "append_docx_paragraph",
  "delete_docx_paragraph",
  "find_and_replace_docx",
  "insert_docx_image",
  "write_xlsx_cell",
  "write_xlsx_sheet",
  "delete_xlsx_sheet",
  "find_and_replace_xlsx",
  "write_pptx",
  "append_pptx_slide",
  "edit_pptx_slide_bullet",
  "delete_pptx_slide",
  "find_and_replace_pptx",
  "insert_pptx_image",
  "write_csv",
  "append_csv_row",
  "merge_pdf",
  "split_pdf",
  "rotate_pdf",
  "protect_pdf",
  "write_pdf_metadata",
  "resize_image",
  "crop_image",
  "rotate_image",
  "convert_image_format",
  "watermark_image",
]);

function resultPath(call: ToolCallEntry): string | null {
  if (!EXPORTABLE_TOOLS.has(call.name)) return null;
  const args = call.arguments;
  const path = (args.output_path as string | undefined) ?? (args.path as string | undefined);
  return typeof path === "string" ? path : null;
}

export default function ToolCallCard({ call }: { call: ToolCallEntry }) {
  const [savedTo, setSavedTo] = useState<string | null>(null);
  const status = !call.result ? "running" : call.result.isError ? "error" : "done";
  const path = status === "done" ? resultPath(call) : null;
  const canExport = !!path && typeof window !== "undefined" && !!window.harnessDesktop?.exportFile;

  async function exportFile() {
    if (!path || !window.harnessDesktop?.exportFile) return;
    const result = await window.harnessDesktop.exportFile(path);
    if (result) setSavedTo(result);
  }

  return (
    <div className={`tool-card tool-${status}`}>
      <div className="tool-card-head">
        <span className="tool-name">{call.name}</span>
        {call.recovered && <span className="tool-recovered">recovered</span>}
        <span className="tool-status">
          {status === "running" ? "running…" : status === "error" ? "error" : "done"}
        </span>
      </div>
      <pre className="tool-args">{JSON.stringify(call.arguments)}</pre>
      {call.result && <pre className="tool-result">{call.result.content}</pre>}
      {canExport && (
        <div className="tool-card-actions">
          <button onClick={exportFile}>Export {path!.split(/[\\/]/).pop()}</button>
          {savedTo && <span className="tool-card-exported">Saved to {savedTo}</span>}
        </div>
      )}
    </div>
  );
}
