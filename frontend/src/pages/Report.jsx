import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api } from "../lib/api.js";
import Sparkline from "../components/Sparkline.jsx";

const CHAPTERS = ["overview", "blunders", "clock", "tactics", "conversion", "openings"];
const FILES = "abcdefgh";

function Bar({ label, value, max, suffix = "", sub }) {
  const pct = max ? Math.max(0, Math.min(100, (100 * (value || 0)) / max)) : 0;
  return (
    <div className="bar-row" title={`${label}: ${value ?? "–"}${suffix}`}>
      <span className="bar-label">{label}</span>
      <span className="bar-track"><span className="bar-fill" style={{ width: `${pct}%` }} /></span>
      <span className="bar-val">{value ?? "–"}{value != null ? suffix : ""}{sub ? <span className="muted small"> {sub}</span> : null}</span>
    </div>
  );
}

function Heatmap({ values, flip }) {
  const max = Math.max(1, ...values);
  const cells = [];
  for (let r = 7; r >= 0; r--) {
    for (let f = 0; f < 8; f++) {
      const rank = flip ? 7 - r : r;
      const file = flip ? 7 - f : f;
      const sq = rank * 8 + file;
      const v = values[sq];
      cells.push(
        <div key={sq} className={`hm-cell ${(rank + file) % 2 ? "light" : "dark"}`} title={`${FILES[file]}${rank + 1}: ${v}`}>
          <span className="hm-fill" style={{ opacity: v ? 0.15 + 0.85 * (v / max) : 0 }} />
          {v ? <span className="hm-num">{v}</span> : null}
        </div>,
      );
    }
  }
  return <div className="heatmap">{cells}</div>;
}

export default function Report() {
  const { t } = useTranslation();
  const [tc, setTc] = useState("");
  const [rep, setRep] = useState(null);
  const [ch, setCh] = useState("overview");

  useEffect(() => {
    setRep(null);
    api.get(`/report${tc ? `?time_class=${tc}` : ""}`).then(setRep);
  }, [tc]);

  return (
    <div className="stack">
      <div className="row between">
        <h2>📊 {t("nav.report")}</h2>
        <select value={tc} onChange={(e) => setTc(e.target.value)}>
          <option value="">{t("games.allTc")}</option>
          {["bullet", "blitz", "rapid", "classical", "daily"].map((c) => <option key={c} value={c}>{t(`tc.${c}`)}</option>)}
        </select>
      </div>
      {!rep && <div className="loading">…</div>}
      {rep && !rep.games && <p className="muted">{t("report.noGames")}</p>}
      {rep && rep.games > 0 && (
        <>
          <div className="segmented scroll">
            {CHAPTERS.map((c) => <button key={c} className={ch === c ? "active" : ""} onClick={() => setCh(c)}>{t(`report.ch.${c}`)}</button>)}
          </div>
          {rep.weaknesses.length > 0 && (
            <div className="msg info">{t("report.focus")}: {rep.weaknesses.map((w) => t(`report.weak.${w.split(":")[0]}`, { x: t(`tactic.${w.split(":")[1]}`, { defaultValue: t(`report.phase.${w.split(":")[1]}`, { defaultValue: w.split(":")[1] }) }) })).join(" · ")}</div>
          )}
          {ch === "overview" && <Overview r={rep} t={t} />}
          {ch === "blunders" && <Blunders r={rep.blunders} t={t} />}
          {ch === "clock" && <Clock r={rep.clock} t={t} />}
          {ch === "tactics" && <Tactics r={rep.tactics} t={t} />}
          {ch === "conversion" && <Conversion r={rep.conversion} t={t} />}
          {ch === "openings" && <Openings r={rep.openings} t={t} />}
          <p className="muted small">{t("report.basedOn", { n: rep.games })}</p>
        </>
      )}
    </div>
  );
}

function Overview({ r, t }) {
  const o = r.overview;
  const accs = o.trend.map((x) => x.accuracy).filter((x) => x != null);
  return (
    <div className="stack">
      <div className="stats-row">
        <div className="stat"><b>{o.accuracy ?? "–"}</b><span>{t("game.accuracy")}</span></div>
        <div className="stat"><b>{o.wins}/{o.draws}/{o.losses}</b><span>{t("report.wdl")}</span></div>
      </div>
      <div className="card">
        <h3>{t("report.byPhase")}</h3>
        {["opening", "middlegame", "endgame"].map((p) => (
          <Bar key={p} label={t(`report.phase.${p}`)} value={o.phases[p].accuracy} max={100} sub={o.phases[p].errors_per_100 != null ? t("report.errPer100", { n: o.phases[p].errors_per_100 }) : ""} />
        ))}
      </div>
      <div className="card">
        <div className="row between"><h3>{t("report.trend")}</h3><Sparkline values={accs} width={160} height={36} /></div>
        <div className="grades-grid">
          {Object.entries(o.grades_per_game).sort((a, b) => b[1] - a[1]).map(([g, v]) => (
            <span key={g} className="chip">{t(`grade.${g}`)}: {v}</span>
          ))}
        </div>
        <p className="muted small">{t("report.perGame")}</p>
      </div>
    </div>
  );
}

function Blunders({ r, t }) {
  const [flip, setFlip] = useState(false);
  const pieceNames = { P: "pawn", N: "knight", B: "bishop", R: "rook", Q: "queen", K: "king" };
  const maxP = Math.max(1, ...Object.values(r.by_piece));
  return (
    <div className="stack">
      <div className="stats-row">
        <div className="stat"><b>{r.blunders_per_game}</b><span>{t("report.blundersPerGame")}</span></div>
        <div className="stat"><b>{r.mistakes_per_game}</b><span>{t("report.mistakesPerGame")}</span></div>
        <div className="stat"><b>{r.misses_per_game}</b><span>{t("report.missesPerGame")}</span></div>
      </div>
      <div className="card">
        <div className="row between"><h3>{t("report.blindSpots")}</h3><button className="link small" onClick={() => setFlip(!flip)}>⇅</button></div>
        <p className="muted small">{t("report.blindSpotsHint")}</p>
        <Heatmap values={r.heatmap} flip={flip} />
      </div>
      <div className="card">
        <h3>{t("report.byPiece")}</h3>
        {Object.entries(r.by_piece).sort((a, b) => b[1] - a[1]).map(([p, v]) => <Bar key={p} label={t(`piece.${pieceNames[p]}`)} value={v} max={maxP} />)}
      </div>
      <div className="card">
        <h3>{t("report.worst")}</h3>
        <ul className="plain">
          {r.worst.map((w) => (
            <li key={`${w.game_id}-${w.ply}`}><Link to={`/games/${w.game_id}`}>{Math.ceil(w.ply / 2)}{w.ply % 2 ? "." : "…"} {w.san}</Link> −{Math.round(w.loss)}% · {t("game.best")}: {w.best}</li>
          ))}
        </ul>
      </div>
    </div>
  );
}

function Clock({ r, t }) {
  if (!r.available) return <p className="muted">{t("report.noClock")}</p>;
  const maxE = Math.max(1, ...r.by_remaining.map((b) => b.errors_per_100 || 0), ...r.by_time_spent.map((b) => b.errors_per_100 || 0));
  return (
    <div className="stack">
      <div className="stats-row">
        <div className="stat"><b>{r.timeout_losses}</b><span>{t("report.timeouts")}</span></div>
        <div className="stat"><b>{r.avg_time_per_move ?? "–"}s</b><span>{t("report.avgTime")}</span></div>
      </div>
      <div className="card">
        <h3>{t("report.errorsByRemaining")}</h3>
        {r.by_remaining.map((b) => <Bar key={b.bucket} label={b.bucket} value={b.errors_per_100} max={maxE} sub={`(${b.moves})`} />)}
      </div>
      <div className="card">
        <h3>{t("report.errorsBySpent")}</h3>
        {r.by_time_spent.map((b) => <Bar key={b.bucket} label={b.bucket} value={b.errors_per_100} max={maxE} sub={`(${b.moves})`} />)}
        <p className="muted small">{t("report.errUnit")}</p>
      </div>
    </div>
  );
}

function Tactics({ r, t }) {
  const errs = Object.entries(r.in_your_errors);
  const max = Math.max(1, ...errs.map((e) => e[1]));
  return (
    <div className="stack">
      <div className="card">
        <h3>{t("report.themesInErrors")}</h3>
        {errs.length === 0 && <p className="muted">–</p>}
        {errs.map(([k, v]) => <Bar key={k} label={t(`tactic.${k}`)} value={v} max={max} />)}
      </div>
      <div className="card">
        <h3>{t("report.puzzleThemes")}</h3>
        {r.puzzle_themes.length === 0 && <p className="muted small">{t("report.solveMore")}</p>}
        {r.puzzle_themes.map((p) => (
          <Bar key={p.theme} label={<Link to={`/train/puzzles?theme=${p.theme}`}>{t(`themes.${p.theme}`, { defaultValue: p.theme })}</Link>} value={p.success} max={100} suffix="%" sub={`(${p.attempts})`} />
        ))}
      </div>
    </div>
  );
}

function Conversion({ r, t }) {
  return (
    <div className="stack">
      <div className="stats-row">
        <div className="stat"><b>{r.conversion_rate ?? "–"}%</b><span>{t("report.converted", { a: r.converted, n: r.winning_games })}</span></div>
        <div className="stat"><b>{r.save_rate ?? "–"}%</b><span>{t("report.saved", { a: r.saved, n: r.losing_games })}</span></div>
      </div>
      {r.failed.length > 0 && (
        <div className="card">
          <h3>{t("report.failedConversions")}</h3>
          <ul className="plain">{r.failed.map((f) => <li key={f.game_id}><Link to={`/games/${f.game_id}`}>{(f.date || "").slice(0, 10)}</Link> · {t(`result.${f.result}`)}</li>)}</ul>
          <Link to="/train/conversion" className="btn primary">{t("train.conversion")}</Link>
        </div>
      )}
    </div>
  );
}

function Openings({ r, t }) {
  return (
    <div className="card table-wrap">
      <table className="small-table">
        <thead><tr><th>{t("report.opening")}</th><th /><th>{t("report.games")}</th><th>{t("report.score")}</th><th>{t("game.accuracy")}</th><th>{t("report.bookExit")}</th></tr></thead>
        <tbody>
          {r.list.map((o) => (
            <tr key={`${o.opening}-${o.color}`}>
              <td>{o.opening}</td><td><span className={`dot ${o.color}`} /></td><td>{o.games}</td><td>{o.score}%</td><td>{o.accuracy ?? "–"}</td>
              <td>{o.book_exit_move ?? "–"}{o.you_left_book_pct != null ? <span className="muted small"> ({t("report.youLeft", { n: o.you_left_book_pct })})</span> : null}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
