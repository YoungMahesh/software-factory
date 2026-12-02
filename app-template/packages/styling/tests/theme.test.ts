import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { radii, warmCanvasColors, warmCanvasPreset } from "../src/index.js";

const read = (...parts: string[]) =>
  fs.readFileSync(path.join(import.meta.dirname, ...parts), "utf8");

/** The custom properties declared inside the first `@theme { ... }` block. */
function themeTokens(css: string): Record<string, string> {
  const match = css.match(/@theme\s*\{([^}]*)\}/);
  expect(match, "an @theme block").toBeTruthy();
  const tokens: Record<string, string> = {};
  for (const [, name, value] of match![1].matchAll(/(--[a-z0-9-]+)\s*:\s*([^;]+);/g)) {
    tokens[name] = value.trim();
  }
  return tokens;
}

const themeCss = read("../src/theme.css");
const tokens = themeTokens(themeCss);

describe("theme.css", () => {
  it("declares every color of the TypeScript tokens, and nothing else", () => {
    const colors = Object.fromEntries(
      Object.entries(tokens).filter(([name]) => name.startsWith("--color-")),
    );
    const expected = Object.fromEntries(
      Object.entries(warmCanvasColors).map(([name, value]) => [`--color-${name}`, value]),
    );
    expect(colors).toEqual(expected);
  });

  it("declares the radii of the TypeScript tokens, except full", () => {
    const declared = Object.fromEntries(
      Object.entries(tokens).filter(([name]) => name.startsWith("--radius-")),
    );
    const { full: _full, ...expected } = radii;
    expect(declared).toEqual(
      Object.fromEntries(Object.entries(expected).map(([name, value]) => [`--radius-${name}`, value])),
    );
    // `rounded-full` keeps Tailwind's own definition.
    expect(tokens["--radius-full"]).toBeUndefined();
  });

  it("declares nothing that would change a page's base font or spacing scale", () => {
    expect(Object.keys(tokens).filter((name) => /^--(font|spacing|text|default)/.test(name))).toEqual([]);
  });

  it("does not import Tailwind itself, so the project owns that import", () => {
    expect(themeCss.replace(/\/\*[\s\S]*?\*\//g, "")).not.toMatch(/@import|@tailwind|@plugin/);
  });

  it("matches the tokens the web base declares inline, so adopting styling cannot change its look", () => {
    const base = themeTokens(read("../../../apps/web/base/app/globals.css"));
    expect(tokens).toEqual(base);
  });
});

describe("TypeScript tokens", () => {
  it("expose the colors through the Tailwind preset", () => {
    expect(warmCanvasPreset.theme.extend.colors.primary).toBeDefined();
    expect(warmCanvasPreset.theme.extend.borderRadius).toBe(radii);
  });
});
