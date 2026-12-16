import type { Base, Benchmark, Catalog, Change, Health, RunSummary, View } from "./types";

async function json<T>(r: Response): Promise<T> {
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try { msg = (await r.json()).detail ?? msg; } catch { /* keep status text */ }
    throw new Error(msg);
  }
  return r.json() as Promise<T>;
}

const post = (url: string, body: unknown) =>
  fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const api = {
  health: () => fetch("/api/health").then((r) => json<Health>(r)),
  bases: () => fetch("/api/lab/bases").then((r) => json<Base[]>(r)),
  catalog: () => fetch("/api/lab/catalog").then((r) => json<Catalog>(r)),
  compose: (base_id: string, changes: Change[]) => post("/api/lab/compose", { base_id, changes }).then((r) => json<View>(r)),
  runs: () => fetch("/api/lab/runs").then((r) => json<RunSummary[]>(r)),
  run: (id: string) => fetch(`/api/lab/runs/${id}`).then((r) => json<Record<string, any>>(r)),
  benchmarks: () => fetch("/api/benchmarks").then((r) => json<Benchmark[]>(r)),
};

/** POST a run and call onEvent for every NDJSON line as it arrives. */
export async function streamRun(body: unknown, onEvent: (e: Record<string, any>) => void): Promise<void> {
  const r = await post("/api/lab/run", body);
  if (!r.ok || !r.body) { await json(r); return; }
  const reader = r.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i;
    while ((i = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, i).trim();
      buf = buf.slice(i + 1);
      if (line) onEvent(JSON.parse(line));
    }
  }
}
