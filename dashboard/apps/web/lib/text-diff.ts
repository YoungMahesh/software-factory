/** Line-by-line Longest Common Subsequence diff with compact context hunks for YAML and section comparisons. */
export function diffLines(
  left: string,
  right: string,
  leftLabel = "saved/default",
  rightLabel = "comparison",
  context = 2,
): string {
  const header = [`--- ${leftLabel}`, `+++ ${rightLabel}`];
  if (left === right) {
    return [...header, "(no differences)"].join("\n");
  }
  const a = left === "" ? [] : left.split("\n");
  const b = right === "" ? [] : right.split("\n");
  const rows = a.length;
  const cols = b.length;
  const lcs: number[][] = Array.from({ length: rows + 1 }, () => Array<number>(cols + 1).fill(0));
  for (let i = rows - 1; i >= 0; i -= 1) {
    for (let j = cols - 1; j >= 0; j -= 1) {
      lcs[i][j] = a[i] === b[j] ? lcs[i + 1][j + 1] + 1 : Math.max(lcs[i + 1][j], lcs[i][j + 1]);
    }
  }
  const raw: { changed: boolean; text: string }[] = [];
  let i = 0;
  let j = 0;
  while (i < rows && j < cols) {
    if (a[i] === b[j]) {
      raw.push({ changed: false, text: `  ${a[i]}` });
      i += 1;
      j += 1;
    } else if (lcs[i + 1][j] >= lcs[i][j + 1]) {
      raw.push({ changed: true, text: `- ${a[i]}` });
      i += 1;
    } else {
      raw.push({ changed: true, text: `+ ${b[j]}` });
      j += 1;
    }
  }
  while (i < rows) {
    raw.push({ changed: true, text: `- ${a[i]}` });
    i += 1;
  }
  while (j < cols) {
    raw.push({ changed: true, text: `+ ${b[j]}` });
    j += 1;
  }

  const keep = raw.map((_, index) =>
    raw.some((entry, other) => entry.changed && Math.abs(other - index) <= context),
  );
  const compact: string[] = [];
  let skipping = false;
  for (let idx = 0; idx < raw.length; idx += 1) {
    if (keep[idx]) {
      compact.push(raw[idx].text);
      skipping = false;
    } else if (!skipping) {
      compact.push("  ...");
      skipping = true;
    }
  }
  return [...header, ...compact].join("\n");
}
