import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { listStoredKeyNames, loadStoredKeys, saveKey, clearKey, type KeyCipher } from "./apiKeys";

function tempKeysPath(): string {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "harness-keys-"));
  return path.join(dir, "api-keys.json");
}

// A real cipher isn't reachable outside an Electron process, so exercise the
// storage logic (the part actually worth testing) against a fake one.
const reversingCipher: KeyCipher = {
  isAvailable: () => true,
  encrypt: (value) => Buffer.from([...value].reverse().join(""), "utf-8"),
  decrypt: (data) => [...data.toString("utf-8")].reverse().join(""),
};

const unavailableCipher: KeyCipher = {
  isAvailable: () => false,
  encrypt: () => {
    throw new Error("should not be called when unavailable");
  },
  decrypt: () => {
    throw new Error("should not be called when unavailable");
  },
};

test("save then load round-trips a key through the cipher", () => {
  const keysPath = tempKeysPath();
  saveKey(keysPath, "ANTHROPIC_API_KEY", "sk-ant-secret", reversingCipher);

  const loaded = loadStoredKeys(keysPath, reversingCipher);
  assert.equal(loaded.ANTHROPIC_API_KEY, "sk-ant-secret");
});

test("falls back to unencrypted storage when the cipher is unavailable, and still round-trips", () => {
  const keysPath = tempKeysPath();
  saveKey(keysPath, "OPENAI_API_KEY", "sk-plain", unavailableCipher);

  const loaded = loadStoredKeys(keysPath, unavailableCipher);
  assert.equal(loaded.OPENAI_API_KEY, "sk-plain");

  const raw = JSON.parse(fs.readFileSync(keysPath, "utf-8"));
  assert.equal(raw.OPENAI_API_KEY.encrypted, false);
});

test("listStoredKeyNames reports names without decrypting", () => {
  const keysPath = tempKeysPath();
  saveKey(keysPath, "ANTHROPIC_API_KEY", "sk-ant-secret", reversingCipher);
  saveKey(keysPath, "OPENAI_API_KEY", "sk-openai-secret", reversingCipher);

  assert.deepEqual(listStoredKeyNames(keysPath).sort(), ["ANTHROPIC_API_KEY", "OPENAI_API_KEY"]);
});

test("clearKey removes only the named entry", () => {
  const keysPath = tempKeysPath();
  saveKey(keysPath, "ANTHROPIC_API_KEY", "a", reversingCipher);
  saveKey(keysPath, "OPENAI_API_KEY", "b", reversingCipher);

  clearKey(keysPath, "ANTHROPIC_API_KEY");

  assert.deepEqual(listStoredKeyNames(keysPath), ["OPENAI_API_KEY"]);
});

test("a corrupt entry is skipped instead of throwing", () => {
  const keysPath = tempKeysPath();
  fs.mkdirSync(path.dirname(keysPath), { recursive: true });
  fs.writeFileSync(
    keysPath,
    JSON.stringify({ ANTHROPIC_API_KEY: { encrypted: true, data: "not-valid-base64-cipher-text!!" } }),
  );

  const loaded = loadStoredKeys(keysPath, {
    isAvailable: () => true,
    encrypt: () => Buffer.from(""),
    decrypt: () => {
      throw new Error("cannot decrypt on this machine");
    },
  });
  assert.deepEqual(loaded, {});
});

test("loadStoredKeys on a missing file returns an empty object", () => {
  const keysPath = tempKeysPath();
  assert.deepEqual(loadStoredKeys(keysPath, reversingCipher), {});
});
