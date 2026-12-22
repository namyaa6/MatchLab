export interface Part { op: "same" | "del" | "add"; text: string }

/** Words (keeping inner - . ' like "scikit-learn" or "0.905"), whitespace runs, and every other character on its own,
 *  so a changed full stop or comma never marks the word before it as changed. */
export function tokens(s: string): string[] {
  return s.match(/[A-Za-z0-9]+(?:[-.'][A-Za-z0-9]+)*|\s+|[^\sA-Za-z0-9]/g) ?? [];
}

/** (longest common subsequence). Whitespace is kept so the parts can be joined back. */
export function diffWords(a: string, b: string): Part[] {
  const x = tokens(a);
  const y = tokens(b);
  const dp: number[][] = Array.from({ length: x.length + 1 }, () => new Array(y.length + 1).fill(0));
  for (let i = x.length - 1; i >= 0; i--)
    for (let k = y.length - 1; k >= 0; k--)
      dp[i][k] = x[i] === y[k] ? dp[i + 1][k + 1] + 1 : Math.max(dp[i + 1][k], dp[i][k + 1]);
  const out: Part[] = [];
  const push = (op: Part["op"], text: string) => {
    const last = out[out.length - 1];
    if (last && last.op === op) last.text += text; else out.push({ op, text });
  };
  let i = 0, k = 0;
  while (i < x.length && k < y.length) {
    if (x[i] === y[k]) { push("same", x[i]); i++; k++; }
    else if (dp[i + 1][k] >= dp[i][k + 1]) { push("del", x[i]); i++; }
    else { push("add", y[k]); k++; }
  }
  while (i < x.length) push("del", x[i++]);
  while (k < y.length) push("add", y[k++]);
  return out;
}
