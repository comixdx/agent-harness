import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { readAttachedFile, MAX_ATTACHMENT_BYTES, ATTACHMENTS_DIR } from "./attachments";

function tempDir(): string {
  return fs.mkdtempSync(path.join(os.tmpdir(), "harness-attach-"));
}

function tempFile(dir: string, name: string, data: Buffer | string): string {
  const filePath = path.join(dir, name);
  fs.writeFileSync(filePath, data);
  return filePath;
}

test("reads a small text file verbatim", () => {
  const dir = tempDir();
  const filePath = tempFile(dir, "notes.txt", "hello world\n");
  const result = readAttachedFile(filePath, dir);
  assert.equal(result.kind, "text");
  assert.equal(result.name, "notes.txt");
  assert.equal(result.content, "hello world\n");
  assert.equal(result.truncated, false);
});

test("truncates content past MAX_ATTACHMENT_BYTES and flags it", () => {
  const dir = tempDir();
  const big = "a".repeat(MAX_ATTACHMENT_BYTES + 500);
  const filePath = tempFile(dir, "big.txt", big);
  const result = readAttachedFile(filePath, dir);
  assert.equal(result.content.length, MAX_ATTACHMENT_BYTES);
  assert.equal(result.truncated, true);
});

test("flags unsupported binary content instead of returning raw bytes", () => {
  const dir = tempDir();
  const filePath = tempFile(dir, "image.bin", Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x00, 0x01, 0x02]));
  const result = readAttachedFile(filePath, dir);
  assert.equal(result.kind, "unsupported-binary");
  assert.match(result.content, /binary file -- not attached/);
  assert.equal(result.truncated, false);
});

test("copies a .docx attachment into the workspace and points at read_docx", () => {
  const source = tempDir();
  const workspace = tempDir();
  const filePath = tempFile(source, "report.docx", "not a real docx, just bytes");

  const result = readAttachedFile(filePath, workspace);

  assert.equal(result.kind, "document");
  assert.equal(result.workspacePath, `${ATTACHMENTS_DIR}/report.docx`);
  assert.match(result.content, /read_docx/);
  const copied = path.join(workspace, ATTACHMENTS_DIR, "report.docx");
  assert.equal(fs.existsSync(copied), true);
  assert.equal(fs.readFileSync(copied, "utf-8"), "not a real docx, just bytes");
});

test("copies xlsx, pdf, and image attachments to their matching tools", () => {
  const source = tempDir();
  const workspace = tempDir();

  const cases: Array<[string, string]> = [
    ["budget.xlsx", "read_xlsx"],
    ["scan.pdf", "read_pdf"],
    ["deck.pptx", "read_pptx"],
    ["photo.png", "read_image"],
    ["photo.jpg", "read_image"],
  ];
  for (const [name, tool] of cases) {
    const filePath = tempFile(source, name, "stub bytes");
    const result = readAttachedFile(filePath, workspace);
    assert.equal(result.kind, "document");
    assert.match(result.content, new RegExp(tool));
  }
});

test("de-duplicates attachment filenames instead of overwriting", () => {
  const source1 = tempDir();
  const source2 = tempDir();
  const workspace = tempDir();

  const first = tempFile(source1, "report.docx", "version one");
  const second = tempFile(source2, "report.docx", "version two");

  const resultA = readAttachedFile(first, workspace);
  const resultB = readAttachedFile(second, workspace);

  assert.notEqual(resultA.workspacePath, resultB.workspacePath);
  assert.equal(fs.readFileSync(path.join(workspace, resultA.workspacePath!), "utf-8"), "version one");
  assert.equal(fs.readFileSync(path.join(workspace, resultB.workspacePath!), "utf-8"), "version two");
});
