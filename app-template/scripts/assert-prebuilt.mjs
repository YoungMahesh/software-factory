#!/usr/bin/env node
// Asserts that a packed factory package ships prebuilt output only.
//
//   node assert-prebuilt.mjs <package>.tgz [...]
//
// A package may contain compiled JavaScript, `.d.ts` declarations and, where it
// has them, migrations and payload files. It must not contain TypeScript source,
// so a project needs no `transpilePackages` and its typecheck never covers
// factory source.
//
// The one exception is `package/payload/**`: payload files (such as the Drizzle
// config) are copied into a project by `modal-sandbox projects sync` and never
// imported from the package, so a `.ts` file there is not package source.
import { execFileSync } from "node:child_process";

const FORBIDDEN_SOURCE = /(?<!\.d)\.(ts|tsx|mts|cts)$/;
const PAYLOAD_DIR = "package/payload/";
const FORBIDDEN_DIRS = ["package/src/", "package/tests/", "package/node_modules/"];
const REQUIRED = ["package/package.json", "package/dist/index.js", "package/dist/index.d.ts"];

/** Returns a list of problems; an empty list means the tarball is prebuilt-only. */
export function checkTarball(tarball) {
  const listing = execFileSync("tar", ["-tzf", tarball], { encoding: "utf8" });
  const entries = listing.split("\n").filter(Boolean);
  const problems = [];
  for (const entry of entries) {
    if (entry.startsWith("/") || entry.split("/").includes("..")) {
      problems.push(`Path escapes the package: ${entry}`);
    }
    if (FORBIDDEN_SOURCE.test(entry) && !entry.startsWith(PAYLOAD_DIR)) {
      problems.push(`TypeScript source in package: ${entry}`);
    }
    if (FORBIDDEN_DIRS.some((dir) => entry.startsWith(dir))) {
      problems.push(`Development file in package: ${entry}`);
    }
  }
  for (const required of REQUIRED) {
    if (!entries.includes(required)) problems.push(`Missing ${required}`);
  }
  return problems;
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const tarballs = process.argv.slice(2);
  if (tarballs.length === 0) {
    console.error("usage: assert-prebuilt.mjs <package>.tgz [...]");
    process.exit(2);
  }
  let failed = false;
  for (const tarball of tarballs) {
    const problems = checkTarball(tarball);
    if (problems.length) {
      failed = true;
      console.error(`${tarball}:\n  ${problems.join("\n  ")}`);
    } else {
      console.log(`${tarball}: prebuilt only`);
    }
  }
  process.exit(failed ? 1 : 0);
}
