import { contextBridge, ipcRenderer } from "electron";

const portArg = process.argv.find((arg) => arg.startsWith("--harness-port="));
const port = portArg ? Number(portArg.split("=")[1]) : 8765;

contextBridge.exposeInMainWorld("harnessDesktop", {
  wsUrl: `ws://127.0.0.1:${port}`,
  pickFiles: () => ipcRenderer.invoke("dialog:open-files"),
  saveFile: (suggestedPath: string, content: string) =>
    ipcRenderer.invoke("dialog:save-file", suggestedPath, content),
  exportFile: (workspaceRelativePath: string) => ipcRenderer.invoke("dialog:export-file", workspaceRelativePath),
  listApiKeys: () => ipcRenderer.invoke("keys:list"),
  setApiKey: (envVar: string, value: string) => ipcRenderer.invoke("keys:set", envVar, value),
  clearApiKey: (envVar: string) => ipcRenderer.invoke("keys:clear", envVar),
  detectOllama: () => ipcRenderer.invoke("ollama:detect"),
});
