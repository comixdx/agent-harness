/**
 * Electron shell. Owns process lifecycle: resolves and spawns the Python
 * backend (`harness-serve`, a WebSocket server over the same Gateway/tool
 * loop as cli.py -- see src/harness/runtime/server.py), then opens a window
 * pointed at the React renderer. Mirrors Hermes Desktop's three-boundary
 * split (Electron / React / agent-as-subprocess), scaled down to this
 * project's actual size: no updater, no remote connections, one local
 * backend per window.
 */

import { app, BrowserWindow, dialog, ipcMain } from "electron";
import { spawn, ChildProcess } from "node:child_process";
import path from "node:path";
import fs from "node:fs";
import { readAttachedFile } from "./attachments";
import { loadStoredKeys, listStoredKeyNames, saveKey, clearKey } from "./apiKeys";

// dist-electron/main.js -> apps/desktop -> apps -> repo root
const REPO_ROOT = path.resolve(__dirname, "..", "..", "..");
const PORT = Number(process.env.HARNESS_DESKTOP_PORT ?? 8765);
const DEV_SERVER_URL = process.env.VITE_DEV_SERVER_URL;

let backend: ChildProcess | null = null;
let win: BrowserWindow | null = null;

// Populated once app.whenReady() fires -- app.getPath() isn't valid before that.
let keysPath = "";

function resolveBackendCommand(): { cmd: string; args: string[] } {
  // Prefer the project's own venv console-script if `uv sync` has already
  // created it -- avoids `uv run`'s per-launch resolution overhead.
  const venvExe = path.join(REPO_ROOT, ".venv", "Scripts", "harness-serve.exe");
  if (fs.existsSync(venvExe)) {
    return { cmd: venvExe, args: ["--port", String(PORT)] };
  }
  return { cmd: "uv", args: ["run", "harness-serve", "--port", String(PORT)] };
}

function startBackend(): void {
  const { cmd, args } = resolveBackendCommand();
  // Keys saved from the "API keys" settings panel ride in as extra env vars
  // on this one child process -- they never touch the OS-wide environment
  // and never get echoed back to the renderer (see apiKeys.ts).
  const env = { ...process.env, ...loadStoredKeys(keysPath) };
  backend = spawn(cmd, args, { cwd: REPO_ROOT, shell: false, env });
  backend.stdout?.on("data", (chunk: Buffer) => process.stdout.write(`[backend] ${chunk}`));
  backend.stderr?.on("data", (chunk: Buffer) => process.stderr.write(`[backend] ${chunk}`));
  backend.on("exit", (code) => console.log(`[backend] exited with code ${code}`));
  backend.on("error", (err) => console.error("[backend] failed to start:", err));
}

function stopBackend(): Promise<void> {
  return new Promise((resolve) => {
    if (!backend) return resolve();
    backend.once("exit", () => resolve());
    backend.kill();
  });
}

// A saved/cleared key only takes effect for a freshly spawned process (env
// is fixed at spawn time), so apply it by restarting the backend -- the
// renderer's WebSocket client already auto-reconnects and re-sends "hello"
// on open, so this surfaces as a brief "Connecting..." flicker, not an error.
async function restartBackend(): Promise<void> {
  await stopBackend();
  startBackend();
}

function createWindow(): void {
  win = new BrowserWindow({
    width: 1280,
    height: 820,
    minWidth: 760,
    minHeight: 480,
    title: "Harness Desktop",
    backgroundColor: "#111318",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      additionalArguments: [`--harness-port=${PORT}`],
    },
  });

  if (DEV_SERVER_URL) {
    win.loadURL(DEV_SERVER_URL);
    win.webContents.openDevTools({ mode: "detach" });
  } else {
    win.loadFile(path.join(__dirname, "..", "dist", "index.html"));
  }
}

ipcMain.handle("dialog:open-files", async () => {
  if (!win) return [];
  const result = await dialog.showOpenDialog(win, {
    properties: ["openFile", "multiSelections"],
  });
  if (result.canceled) return [];

  return result.filePaths.map((filePath) => readAttachedFile(filePath, REPO_ROOT));
});

ipcMain.handle("dialog:save-file", async (_event, suggestedPath: string, content: string) => {
  if (!win) return null;
  const result = await dialog.showSaveDialog(win, { defaultPath: suggestedPath });
  if (result.canceled || !result.filePath) return null;
  fs.writeFileSync(result.filePath, content, "utf-8");
  return result.filePath;
});

ipcMain.handle("keys:list", () => listStoredKeyNames(keysPath));

ipcMain.handle("keys:set", async (_event, envVar: string, value: string) => {
  saveKey(keysPath, envVar, value);
  await restartBackend();
  return true;
});

ipcMain.handle("keys:clear", async (_event, envVar: string) => {
  clearKey(keysPath, envVar);
  await restartBackend();
  return true;
});

app.whenReady().then(() => {
  keysPath = path.join(app.getPath("userData"), "api-keys.json");
  startBackend();
  createWindow();

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on("window-all-closed", () => {
  backend?.kill();
  if (process.platform !== "darwin") app.quit();
});

app.on("before-quit", () => {
  backend?.kill();
});
