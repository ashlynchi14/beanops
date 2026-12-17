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
    document.documentElement.lang = lang;
    const load = () => api.health().then(setHealth).catch(() => setHealth({ ollama: false, model: "", model_available: false }));
    load();
    const id = setInterval(load, 15000);
    return () => clearInterval(id);
  }, []);
  const ok = !!health?.ollama && !!health?.model_available;
  const state = !health ? "…" : !health.ollama ? t.model_down : !health.model_available ? t.model_missing : t.model_ready;

  return (
    <div className="app">
      <header className="top">
        <div className="mark">BEANOPS<span>/</span><b>{t.lab}</b></div>
        <div className="top-r">
          <a className="toplink" href="http://127.0.0.1:8501" target="_blank" rel="noreferrer">{t.closeout_link} ↗</a>
          <span className={`engine ${ok ? "ok" : "bad"}`} title={t.cost}><i />Qwen 2.5 · {state}</span>
          <span className="lang" role="group" aria-label="Language">
            {(["en", "es"] as const).map((l) => (
              <button key={l} className={lang === l ? "on" : ""} aria-pressed={lang === l} onClick={() => setLang(l)}>{l.toUpperCase()}</button>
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
