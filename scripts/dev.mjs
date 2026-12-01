#!/usr/bin/env node
// Entry point of `pnpm run dev`. The runner lives in scripts/dev/.
import path from "node:path";
import { fileURLToPath } from "node:url";
import { main } from "./dev/runner.mjs";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

main({ argv: process.argv.slice(2), repoRoot }).then(
  (code) => process.exit(code),
  (error) => {
    process.stderr.write(`\n[dev] ${error.message}\n`);
    process.exit(1);
  },
);
