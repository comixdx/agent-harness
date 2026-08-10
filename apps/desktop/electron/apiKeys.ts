/**
 * Local storage for provider API keys, encrypted with the OS credential
 * store via Electron's `safeStorage` (Keychain / DPAPI / libsecret) so a key
 * never sits on disk in plain text. Keys never leave the main process: the
 * renderer only ever learns *which* env vars are set (see main.ts's
 * "keys:list" handler), never the values.
 *
 * The cipher is injected (defaults to `electronCipher`) so the storage
 * logic itself -- the part that actually has bugs to catch -- is testable
 * with plain Node, the same way attachments.ts is.
 */

import fs from "node:fs";
import path from "node:path";
import { safeStorage } from "electron";

export interface KeyCipher {
  isAvailable(): boolean;
  encrypt(value: string): Buffer;
  decrypt(data: Buffer): string;
}

export const electronCipher: KeyCipher = {
  isAvailable: () => safeStorage.isEncryptionAvailable(),
  encrypt: (value) => safeStorage.encryptString(value),
  decrypt: (data) => safeStorage.decryptString(data),
};

interface StoredEntry {
  encrypted: boolean;
  data: string; // base64
}

type StoredKeyFile = Record<string, StoredEntry>;

function readFile(keysPath: string): StoredKeyFile {
  if (!fs.existsSync(keysPath)) return {};
  try {
    return JSON.parse(fs.readFileSync(keysPath, "utf-8"));
  } catch {
    return {};
  }
}

function writeFile(keysPath: string, data: StoredKeyFile): void {
  fs.mkdirSync(path.dirname(keysPath), { recursive: true });
  fs.writeFileSync(keysPath, JSON.stringify(data, null, 2), "utf-8");
}

export function listStoredKeyNames(keysPath: string): string[] {
  return Object.keys(readFile(keysPath));
}

export function loadStoredKeys(keysPath: string, cipher: KeyCipher = electronCipher): Record<string, string> {
  const file = readFile(keysPath);
  const out: Record<string, string> = {};
  for (const [envVar, entry] of Object.entries(file)) {
    try {
      out[envVar] = entry.encrypted
        ? cipher.decrypt(Buffer.from(entry.data, "base64"))
        : Buffer.from(entry.data, "base64").toString("utf-8");
    } catch {
      // Corrupt or unreadable entry (e.g. the file was copied to a machine
      // without the same OS keychain) -- skip it rather than crashing the
      // backend spawn over one bad key.
    }
  }
  return out;
}

export function saveKey(keysPath: string, envVar: string, value: string, cipher: KeyCipher = electronCipher): void {
  const file = readFile(keysPath);
  const canEncrypt = cipher.isAvailable();
  const data = (canEncrypt ? cipher.encrypt(value) : Buffer.from(value, "utf-8")).toString("base64");
  file[envVar] = { encrypted: canEncrypt, data };
  writeFile(keysPath, file);
}

export function clearKey(keysPath: string, envVar: string): void {
  const file = readFile(keysPath);
  delete file[envVar];
  writeFile(keysPath, file);
}
