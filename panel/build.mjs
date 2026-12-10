// Build the UXP panel into dist/ and optionally package dist/ as a .ccx.
import * as esbuild from "esbuild";
import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";

const watch = process.argv.includes("--watch");
const pack = process.argv.includes("--pack");
const root = path.dirname(new URL(import.meta.url).pathname).replace(/^\/([A-Za-z]:)/, "$1");
const dist = path.join(root, "dist");

fs.rmSync(dist, { recursive: true, force: true });
fs.cpSync(path.join(root, "static"), dist, { recursive: true });

const PANEL_VERSION = JSON.parse(fs.readFileSync(path.join(root, "static", "manifest.json"), "utf8")).version;

const opts = {
  entryPoints: [path.join(root, "src", "main.tsx")],
  bundle: true,
  outfile: path.join(dist, "main.js"),
  format: "iife",
  target: "es2020",
  jsx: "automatic",
  sourcemap: "inline",
  external: ["premierepro", "uxp", "fs", "os", "path"],
  define: { "process.env.NODE_ENV": '"production"', __DEV__: process.env.CP_RELEASE ? "false" : "true",
    __PANEL_VERSION__: JSON.stringify(PANEL_VERSION) },
  logLevel: "info",
};

if (watch) {
  const ctx = await esbuild.context(opts);
  await ctx.watch();
} else {
  await esbuild.build(opts);
  if (pack) {
    const out = path.join(root, "..", "build");
    fs.mkdirSync(out, { recursive: true });
    const manifest = JSON.parse(fs.readFileSync(path.join(dist, "manifest.json"), "utf8"));
    const zip = path.join(out, `cutpilot-${manifest.version}.zip`);
    const ccx = zip.replace(/\.zip$/, ".ccx");
    fs.rmSync(zip, { force: true });
    fs.rmSync(ccx, { force: true });
    execFileSync("powershell", ["-NoProfile", "-Command", `Compress-Archive -Path '${dist}\\*' -DestinationPath '${zip}'`]);
    fs.renameSync(zip, ccx);
    console.log("packaged", ccx);
  }
}
