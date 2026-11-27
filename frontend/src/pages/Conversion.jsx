import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api } from "../lib/api.js";
import PlayVsEngine from "../components/PlayVsEngine.jsx";

/** Conversion Trainer: κερδισμένες θέσεις (Win% ≥ 80%) που δεν κέρδισες, εναντίον δυνατού Stockfish. */
export default function Conversion() {
  const { t } = useTranslation();
  const [list, setList] = useState(null);
  const [active, setActive] = useState(null);
  const [result, setResult] = useState(null);

  const load = () => api.get("/conversion/positions").then(setList);
  useEffect(() => { load(); }, []);

  if (active) {
    return (
      <div className="stack">
        <div className="row between">
          <button className="link" onClick={() => { setActive(null); setResult(null); load(); }}>← {t("common.back")}</button>
          <Link to={`/games/${active.game_id}`} className="small">{active.white} – {active.black}</Link>
        </div>
        <p className="muted small">{t("conversion.goal", { w: Math.round(active.win_before) })}</p>
        <PlayVsEngine key={active.key} startFen={active.fen_before} userColor={active.user_color} elo={null} movetime={0.6} allowTakeback={false}
          onEnd={(r, pgn) => {
            setResult(r);
            api.post("/sparring/games", { kind: "conversion", start_fen: active.fen_before, user_color: active.user_color, pgn, result: r, ref: active.ref });
          }}
          extraButtons={result && result !== "win" ? <button className="btn primary" onClick={() => { setResult(null); setActive({ ...active, key: active.key + 1 }); }}>{t("conversion.retry")}</button> : null} />
        {result === "win" && <div className="msg ok">{t("conversion.converted")}</div>}
      </div>
    );
  }
  if (!list) return <div className="loading">…</div>;
  return (
    <div className="stack">
      <h2>🏁 {t("train.conversion")}</h2>
      <p className="muted small">{t("conversion.intro")}</p>
      {list.length === 0 && <p className="muted">{t("conversion.none")}</p>}
      <div className="list">
        {list.map((p) => (
          <button key={p.ref} className="game-row" onClick={() => setActive({ ...p, key: 0 })}>
            <span className={`dot ${p.user_color}`} />
            <span className="grow">{p.white} – {p.black}<span className="muted small block">{(p.played_at || "").slice(0, 10)} · {p.opening || ""}</span></span>
            <span className="right small">{Math.round(p.win_before)}%{p.converted ? <span className="tag ok">✓</span> : p.tries ? <span className="muted"> ×{p.tries}</span> : null}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
