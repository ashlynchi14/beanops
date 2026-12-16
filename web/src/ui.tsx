import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import type { Origin } from "./types";
import { useI18n } from "./i18n";

/** Provenance marker: live (solid), synthetic (outline), historical (hatched). Always shown, never decorative. */
export function Prov({ kind }: { kind: Origin }) {
  const { t } = useI18n();
  const label = { live: t.prov_live, synthetic: t.prov_synthetic, historical: t.prov_historical }[kind];
  return <span className={`prov prov-${kind}`}><i />{label}</span>;
}

/** Shared hover: the evidence ids currently pointed at, anywhere on the page. */
const HoverCtx = createContext<{ ids: string[]; set: (ids: string[]) => void }>({ ids: [], set: () => {} });
export function HoverProvider({ children }: { children: ReactNode }) {
  const [ids, set] = useState<string[]>([]);
  return <HoverCtx.Provider value={{ ids, set }}>{children}</HoverCtx.Provider>;
}
export function useHover(own: string[] = []) {
  const { ids, set } = useContext(HoverCtx);
  const active = own.some((i) => ids.includes(i));
  return { active, ids, bind: { onMouseEnter: () => set(own), onMouseLeave: () => set([]) } };
}

export function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [w, setW] = useState(800);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(e.contentRect.width));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}

export function Section({ n, title, note, aside, children }: {
  n?: string; title: string; note?: ReactNode; aside?: ReactNode; children: ReactNode;
}) {
  return (
    <section className="sec">
      <header className="sec-h">
        {n && <span className="sec-n">{n}</span>}
        <h2>{title}</h2>
        {note && <p className="sec-note">{note}</p>}
        {aside && <div className="sec-aside">{aside}</div>}
      </header>
      {children}
    </section>
  );
}
