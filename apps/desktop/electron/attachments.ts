/**
 * File I/O for the attach/save-to-file feature, split out of main.ts so it's
 * testable without an Electron runtime (no `dialog`/`ipcMain` imports here --
 * those stay in main.ts, which just picks the path and hands it to us).
 *
 * Plain text files get their content embedded directly in the outgoing chat
 * message (see Chat.tsx). Documents the harness has tools for -- .docx,
 * .xlsx, .pdf, images -- can't be usefully dumped as text, so instead they're
 * copied into the workspace's `.harness-attachments/` folder and the model is
 * told which tool to use on the copy. That keeps these tools working under
 * the same workspace-sandboxed path resolution as every other tool
 * (tools/builtin/fs.py's `_resolve`), rather than opening them up to
 * arbitrary paths on the user's machine.
 */

import fs from "node:fs";
import path from "node:path";

// Matches the preview truncation the WS backend used to apply to workspace
// file reads -- keeps attachments from blowing out the model's context window.
export const MAX_ATTACHMENT_BYTES = 200_000;

export const ATTACHMENTS_DIR = ".harness-attachments";

const DOCUMENT_TOOLS: Record<string, string> = {
  ".docx": "read_docx",
  ".xlsx": "read_xlsx",
  ".pdf": "read_pdf",
  ".pptx": "read_pptx",
  ".png": "read_image",
  ".jpg": "read_image",
  ".jpeg": "read_image",
  ".gif": "read_image",
  ".bmp": "read_image",
  ".webp": "read_image",
};

export interface AttachedFile {
  path: string;
  name: string;
  content: string;
  truncated: boolean;
  kind: "text" | "document" | "unsupported-binary";
  workspacePath?: string;
}

function copyIntoWorkspace(filePath: string, workspaceRoot: string): string {
  const dir = path.join(workspaceRoot, ATTACHMENTS_DIR);
  fs.mkdirSync(dir, { recursive: true });

  const base = path.basename(filePath);
  const ext = path.extname(base);
  const stem = base.slice(0, base.length - ext.length);
  let candidate = base;
  for (let n = 1; fs.existsSync(path.join(dir, candidate)); n++) {
    candidate = `${stem}-${n}${ext}`;
  }

  fs.copyFileSync(filePath, path.join(dir, candidate));
  return path.posix.join(ATTACHMENTS_DIR, candidate);
}

export function readAttachedFile(filePath: string, workspaceRoot: string): AttachedFile {
  const ext = path.extname(filePath).toLowerCase();
  const tool = DOCUMENT_TOOLS[ext];
  if (tool) {
    const workspacePath = copyIntoWorkspace(filePath, workspaceRoot);
    return {
      path: filePath,
      name: path.basename(filePath),
      content: `Copied into the workspace at "${workspacePath}". Use the ${tool} tool to read it. If the request below asks you to change it, you must also call the matching write/edit tool afterward -- reading it is not enough to complete the task.`,
      truncated: false,
      kind: "document",
      workspacePath,
    };
  }

  const raw = fs.readFileSync(filePath);
  const truncated = raw.byteLength > MAX_ATTACHMENT_BYTES;
  const isBinary = raw.subarray(0, Math.min(raw.byteLength, MAX_ATTACHMENT_BYTES)).includes(0);
  if (isBinary) {
    return {
      path: filePath,
      name: path.basename(filePath),
      content: "(binary file -- not attached; supported document types are copied into the workspace instead)",
      truncated: false,
      kind: "unsupported-binary",
    };
  }

  return {
    path: filePath,
    name: path.basename(filePath),
    content: raw.subarray(0, MAX_ATTACHMENT_BYTES).toString("utf-8"),
    truncated,
    kind: "text",
  };
}
