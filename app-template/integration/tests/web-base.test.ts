// The template web base must build without the styling package (ADR 0135), and
// adopting styling must not change how the base looks.
//
// Assembles a workspace the way `create-app` does (the root files of `base/`,
// `apps/web/base` and `packages/types`) with no `packages/theme`, builds it,
// then builds it again with the styling package installed and the base's inline
// `@theme` block replaced by `@import "@repo/styling/theme.css"`. The compiled
// CSS must be identical. Needs network access (npm registry), not Docker.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { APP_TEMPLATE, packPackage, removeDir, run } from "./helpers.js";

const BUILD_ENV = { NEXT_TELEMETRY_DISABLED: "1", NODE_ENV: "production" };
const THEME_BLOCK = /@theme\s*\{[^}]*\}\s*/;

/** The `create-app` workspace for the web base, without any theme package. */
function assemble(dir: string): string {
  fs.mkdirSync(dir, { recursive: true });
  for (const entry of ["package.json", "pnpm-workspace.yaml", "tsconfig.json", ".gitignore"]) {
    fs.copyFileSync(path.join(APP_TEMPLATE, "base", entry), path.join(dir, entry));
  }
  const rootPackage = path.join(dir, "package.json");
  fs.writeFileSync(
    rootPackage,
    fs
      .readFileSync(rootPackage, "utf8")
      .replace("{{PROJECT_NAME}}", "my-app")
      .replace("{{EXTRA_ROOT_SCRIPTS}}", ""),
  );
  fs.cpSync(path.join(APP_TEMPLATE, "apps/web/base"), path.join(dir, "apps/web"), { recursive: true });
  fs.cpSync(path.join(APP_TEMPLATE, "packages/types"), path.join(dir, "packages/types"), { recursive: true });
  return dir;
}

function build(workspace: string): void {
  run("pnpm", ["install"], { cwd: workspace });
  run("pnpm", ["--filter", "@repo/web", "build"], { cwd: workspace, env: BUILD_ENV });
}

/** Every compiled stylesheet of the build, concatenated in name order. */
function compiledCss(workspace: string): string {
  const dir = path.join(workspace, "apps/web/.next/static");
  const files: string[] = [];
  const walk = (current: string) => {
    for (const entry of fs.readdirSync(current, { withFileTypes: true })) {
      const full = path.join(current, entry.name);
      if (entry.isDirectory()) walk(full);
      else if (entry.name.endsWith(".css")) files.push(full);
    }
  };
  walk(dir);
  return files
    .sort()
    .map((file) => fs.readFileSync(file, "utf8").replace(/\/\*#\s*sourceMappingURL=[^*]*\*\//g, "").trim())
    .join("\n");
}

describe("the web base without and with the styling package", () => {
  let work: string;
  let without: string;
  let withStyling: string;

  beforeAll(() => {
    work = fs.mkdtempSync(path.join(os.tmpdir(), "sf-web-base-"));
    without = assemble(path.join(work, "without"));
    withStyling = assemble(path.join(work, "with"));
  });

  afterAll(() => removeDir(work));

  it("declares no dependency on a theme or styling package", () => {
    const manifest = JSON.parse(fs.readFileSync(path.join(without, "apps/web/package.json"), "utf8"));
    const names = Object.keys({ ...manifest.dependencies, ...manifest.devDependencies });
    expect(names.filter((name) => /theme|styling/.test(name))).toEqual([]);
    expect(fs.readFileSync(path.join(without, "apps/web/next.config.ts"), "utf8")).not.toMatch(/theme|styling/);
    expect(fs.existsSync(path.join(without, "packages/theme"))).toBe(false);
  });

  it("builds without the styling package", () => {
    build(without);
    expect(fs.existsSync(path.join(without, "apps/web/.next/standalone/apps/web/server.js"))).toBe(true);
    const css = compiledCss(without);
    // The design tokens the page uses come from the base's own stylesheet.
    // Tailwind drops tokens that no utility uses, so check two that do.
    expect(css.includes("--color-canvas:#faf9f5"), "canvas token in the compiled CSS").toBe(true);
    expect(css.includes("--color-ink:#141413"), "ink token in the compiled CSS").toBe(true);
  });

  it("builds with the styling package imported, and compiles to the same CSS", () => {
    const tarball = packPackage("styling", path.join(work, "packs"));
    run("node", [path.join(APP_TEMPLATE, "scripts/assert-prebuilt.mjs"), tarball]);
    expect(run("tar", ["-tzf", tarball])).toContain("package/dist/theme.css");

    fs.mkdirSync(path.join(withStyling, "vendor"));
    fs.copyFileSync(tarball, path.join(withStyling, "vendor/styling.tgz"));
    const manifestPath = path.join(withStyling, "apps/web/package.json");
    const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
    manifest.dependencies["@repo/styling"] = "file:../../vendor/styling.tgz";
    fs.writeFileSync(manifestPath, JSON.stringify(manifest, null, 2));

    const cssPath = path.join(withStyling, "apps/web/app/globals.css");
    const original = fs.readFileSync(cssPath, "utf8");
    expect(original).toMatch(THEME_BLOCK);
    fs.writeFileSync(cssPath, original.replace(THEME_BLOCK, '@import "@repo/styling/theme.css";\n'));

    build(withStyling);
    const installed = path.join(withStyling, "apps/web/node_modules/@repo/styling/package.json");
    expect(JSON.parse(fs.readFileSync(installed, "utf8")).name).toBe("@software-factory/styling");

    // Same look: the compiled stylesheets are byte-identical.
    const [a, b] = [compiledCss(withStyling), compiledCss(without)];
    expect(a.length).toBeGreaterThan(0);
    expect(a === b, "compiled CSS with styling equals compiled CSS without it").toBe(true);
  });
});
