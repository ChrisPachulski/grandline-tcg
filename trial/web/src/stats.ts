export type PhaseStats = {
  frames: number;
  p50_ms: number;
  p95_ms: number;
  p99_ms: number;
  max_ms: number;
  over_budget: number;
};

const round = (v: number) => Math.round(v * 1000) / 1000;

// Nearest-rank percentiles over frame-to-frame intervals.
export function summarize(deltas: number[], budgetMs: number): PhaseStats {
  const s = [...deltas].sort((a, b) => a - b);
  const n = s.length;
  const pct = (p: number) => (n ? s[Math.min(n - 1, Math.max(0, Math.ceil(p * n) - 1))] : 0);
  return {
    frames: n,
    p50_ms: round(pct(0.5)),
    p95_ms: round(pct(0.95)),
    p99_ms: round(pct(0.99)),
    max_ms: round(n ? s[n - 1] : 0),
    over_budget: s.filter((d) => d > budgetMs).length,
  };
}
