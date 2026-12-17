import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import type { Origin } from "./types";
import { useI18n } from "./i18n";

/** Where a block of information comes from: live result (solid), made-up shift (outline), earlier benchmark (hatched). */
export function Prov({ kind }: { kind: Origin }) {
  const { t } = useI18n();
  return <span className={`prov prov-${kind}`}><i />{t.prov[kind]}</span>;
}

/** Shared hover: the record ids currently pointed at, anywhere on the page. */
const HoverCtx = createContext<{ ids: string[]; set: (ids: string[]) => void }>({ ids: [], set: () => {} });
export function HoverProvider({ children }: { children: ReactNode }) {
  const [ids, set] = useState<string[]>([]);
  return <HoverCtx.Provider value={{ ids, set }}>{children}</HoverCtx.Provider>;
}
export function useHover(own: string[] = []) {
  const { ids, set } = useContext(HoverCtx);
  const active = own.some((i) => ids.includes(i));
  return { active, bind: { onMouseEnter: () => set(own), onMouseLeave: () => set([]) } };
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

export function Section({ title, note, aside, children }: { title: string; note?: ReactNode; aside?: ReactNode; children: ReactNode }) {
  return (
    <section className="sec">
      <header className="sec-h">
        <h2>{title}</h2>
        {aside && <div className="sec-aside">{aside}</div>}
      </header>
      {note && <p className="sec-note">{note}</p>}
      {children}
    </section>
  );
}

/** Advanced material: closed by default, native <details> so it works with keyboard and screen readers. */
export function More({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <details className="more">
      <summary>{title}</summary>
      <div className="more-b">
        {note && <p className="sec-note">{note}</p>}
        {children}
      </div>
    </details>
  );
}
