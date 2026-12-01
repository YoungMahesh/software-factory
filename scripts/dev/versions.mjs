// Version parsing shared by the doctor and the Python check.

/** First dotted version in a tool's `--version` output, or null. */
export function parseVersion(text) {
  const match = /(?:^|[^\d.])v?(\d+)\.(\d+)(?:\.(\d+))?/.exec(String(text ?? ""));
  if (!match) return null;
  return [match[1], match[2], match[3] ?? "0"].join(".");
}

export function compareVersions(a, b) {
  const left = a.split(".").map(Number);
  const right = b.split(".").map(Number);
  for (let i = 0; i < Math.max(left.length, right.length); i += 1) {
    const diff = (left[i] ?? 0) - (right[i] ?? 0);
    if (diff !== 0) return diff < 0 ? -1 : 1;
  }
  return 0;
}

export const atLeast = (version, minimum) => compareVersions(version, minimum) >= 0;
