import { contextBridge } from "electron";

const portArg = process.argv.find((arg) => arg.startsWith("--harness-port="));
const port = portArg ? Number(portArg.split("=")[1]) : 8765;

contextBridge.exposeInMainWorld("harnessDesktop", {
  wsUrl: `ws://127.0.0.1:${port}`,
});
