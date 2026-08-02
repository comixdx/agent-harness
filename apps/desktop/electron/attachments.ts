/**
 * File I/O for the attach/save-to-file feature, split out of main.ts so it's
 * testable without an Electron runtime (no `dialog`/`ipcMain` imports here --
 * those stay in main.ts, which just picks the path and hands it to us).
 */

import fs from "node:fs";
import path from "node:path";

// Matches the preview truncation the WS backend used to apply to workspace
// file reads -- keeps attachments from blowing out the model's context window.
export const MAX_ATTACHMENT_BYTES = 200_000;

export interface AttachedFile {
  path: string;
  name: string;
  content: string;
  truncated: boolean;
}

export function readAttachedFile(filePath: string): AttachedFile {
  const raw = fs.readFileSync(filePath);
  const truncated = raw.byteLength > MAX_ATTACHMENT_BYTES;
  const isBinary = raw.subarray(0, Math.min(raw.byteLength, MAX_ATTACHMENT_BYTES)).includes(0);
  const content = isBinary
    ? "(binary file -- not attached)"
    : raw.subarray(0, MAX_ATTACHMENT_BYTES).toString("utf-8");
  return { path: filePath, name: path.basename(filePath), content, truncated: truncated && !isBinary };
}
