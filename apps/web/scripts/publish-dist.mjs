// Publishes the freshly built app into dist/ without having to delete it first.
// Vite's default build empties dist/, which fails with EPERM on Windows while
// the API server (or an open browser tab) still holds handles inside it.
import { cpSync, rmSync, existsSync } from "node:fs";

const from = "dist-next";
const to = "dist";

if (!existsSync(from)) {
  console.error("dist-next missing — did vite build run?");
  process.exit(1);
}

cpSync(from, to, { recursive: true, force: true });
rmSync(from, { recursive: true, force: true });
console.log("published dist-next -> dist");
