// Display helpers. Money stays a string from the API; we only insert thousands separators.
export function money(s: string | null | undefined, sign = false): string {
  if (s == null) return "—";
  const neg = s.startsWith("-");
  const [int, dec = "00"] = s.replace("-", "").split(".");
  const grouped = int.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${neg ? "−" : sign ? "+" : ""}${grouped}.${dec}`;
}

/** For sizing drawings only, never for money logic. */
export const size = (s: string | null | undefined) => Math.abs(parseFloat(s ?? "0")) || 0;

export const secs = (n: number | null | undefined) => (n == null ? "—" : `${n.toFixed(1)} s`);
export const tokens = (n: number) => (n >= 1000 ? `${(n / 1000).toFixed(1)}k` : `${n}`);
export const pct = (n: number | string | undefined) => (typeof n === "number" ? `${Math.round(n * 100)}%` : `${n ?? "—"}`);
