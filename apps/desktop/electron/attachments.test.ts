import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { readAttachedFile, MAX_ATTACHMENT_BYTES } from "./attachments";

function tempFile(name: string, data: Buffer | string): string {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "harness-attach-"));
  const filePath = path.join(dir, name);
  fs.writeFileSync(filePath, data);
  return filePath;
}

test("reads a small text file verbatim", () => {
  const filePath = tempFile("notes.txt", "hello world\n");
  const result = readAttachedFile(filePath);
  assert.equal(result.name, "notes.txt");
  assert.equal(result.content, "hello world\n");
  assert.equal(result.truncated, false);
});

test("truncates content past MAX_ATTACHMENT_BYTES and flags it", () => {
  const big = "a".repeat(MAX_ATTACHMENT_BYTES + 500);
  const filePath = tempFile("big.txt", big);
  const result = readAttachedFile(filePath);
  assert.equal(result.content.length, MAX_ATTACHMENT_BYTES);
  assert.equal(result.truncated, true);
});

test("flags binary content instead of returning raw bytes", () => {
  const filePath = tempFile("image.bin", Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x00, 0x01, 0x02]));
  const result = readAttachedFile(filePath);
  assert.equal(result.content, "(binary file -- not attached)");
  assert.equal(result.truncated, false);
});
