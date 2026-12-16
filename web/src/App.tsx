import { useEffect, useState } from "react";
import { api } from "./api";
import { useI18n } from "./i18n";
import { Lab } from "./lab/Lab";
import type { Health } from "./types";
import { HoverProvider } from "./ui";

export function App() {
  const { t, lang, setLang } = useI18n();
  const [health, setHealth] = useState<Health | null>(null);
  useEffect(() => {
    const load = () => api.health().then(setHealth).catch(() => setHealth({ ollama: false, model: "", model_available: false }));
    load();
    const id = setInterval(load, 15000);
    return () => clearInterval(id);
  }, []);
  const state = !health ? "…" : !health.ollama ? t.model_down : !health.model_available ? t.model_missing : t.model_ready;
  const ok = !!health?.ollama && !!health?.model_available;

  return (
    <div className="app">
      <header className="top">
        <div className="mark">BEANOPS<span>/</span></div>
        <nav>
          <a className="on">{t.nav_lab}</a>
          <a className="off" title={t.not_yet}>{t.nav_evidence}</a>
          <a className="off" title={t.not_yet}>{t.nav_investigate}</a>
        </nav>
        <div className="top-r">
          <span className={`engine ${ok ? "ok" : "bad"}`}><i />{health?.model || "qwen2.5:7b"} · {state}</span>
          <span className="cost">{t.cost}</span>
          <span className="lang">
            {(["en", "es"] as const).map((l) => (
              <button key={l} className={lang === l ? "on" : ""} onClick={() => setLang(l)}>{l.toUpperCase()}</button>
            ))}
          </span>
        </div>
      </header>
      <HoverProvider>
        <Lab ready={ok} />
      </HoverProvider>
    </div>
  );
}
