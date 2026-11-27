import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api } from "../lib/api.js";
import { useAuth } from "../App.jsx";
import Board from "../components/Board.jsx";
import EvalGraph from "../components/EvalGraph.jsx";
import { Chess } from "chess.js";
import { GRADE_META, gradeBadgeSvg } from "../lib/chess.js";

const ORDER = ["brilliant", "great", "best", "excellent", "good", "book", "inaccuracy", "mistake", "blunder"];

function fmtClock(s) {
  if (s === null || s === undefined) return "";
  const m = Math.floor(s / 60);
  const sec = Math.floor(s % 60);
  return m >= 60 ? `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")}:${String(sec).padStart(2, "0")}` : `${m}:${String(sec).padStart(2, "0")}`;
}

export default function GameView() {
  const { id } = useParams();
  const { t } = useTranslation();
  const { user } = useAuth();
  const navigate = useNavigate();
  const [g, setG] = useState(null);
  const [ply, setPly] = useState(0);
  const [orientation, setOrientation] = useState("white");
  const [explaining, setExplaining] = useState(false);
  const [err, setErr] = useState(null);
  const [editing, setEditing] = useState(null);
  const listRef = useRef(null);

  const load = useCallback(() => api.get(`/games/${id}`).then((d) => {
    setG(d);
    return d;
  }), [id]);

  useEffect(() => {
    load().then((d) => {
      setOrientation(d.user_color || "white");
      setPly(0);
    });
  }, [id]);

  useEffect(() => {
    if (!g || g.analysis_status === "done" || g.analysis_status === "error") return;
    const iv = setInterval(load, 3000);
    return () => clearInterval(iv);
  }, [g && g.analysis_status]);

  // Πριν από την ανάλυση, οι κινήσεις διαβάζονται από το PGN
  const moves = useMemo(() => {
    if (!g) return [];
    if (g.moves && g.moves.length) return g.moves;
    try {
      const c = new Chess();
      c.loadPgn(g.pgn);
      const hist = c.history({ verbose: true });
      return hist.map((h, i) => ({
        ply: i + 1, color: h.color === "w" ? "white" : "black", san: h.san, uci: h.from + h.to + (h.promotion || ""),
        fen_before: h.before, fen_after: h.after,
      }));
    } catch {
      return [];
    }
  }, [g]);
  const firstPly = moves.length ? moves[0].ply - 1 : 0;
  const lastPly = moves.length ? moves[moves.length - 1].ply : 0;
  const cur = moves.find((m) => m.ply === ply) || null;

  const go = useCallback((p) => setPly(Math.max(firstPly, Math.min(lastPly, p))), [firstPly, lastPly]);
  useEffect(() => {
    const h = (e) => {
      if (e.target.tagName === "TEXTAREA" || e.target.tagName === "INPUT") return;
      if (e.key === "ArrowLeft") go(ply - 1);
      if (e.key === "ArrowRight") go(ply + 1);
      if (e.key === "Home") go(firstPly);
      if (e.key === "End") go(lastPly);
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [ply, go, firstPly, lastPly]);

  useEffect(() => {
    // Κύλιση μόνο της λίστας κινήσεων, όχι όλης της σελίδας
    const box = listRef.current;
    const el = box && box.querySelector(".mv.current");
    if (el) {
      const top = el.offsetTop - box.offsetTop;
      if (top < box.scrollTop || top > box.scrollTop + box.clientHeight - 40) box.scrollTop = top - box.clientHeight / 2;
    }
  }, [ply]);

  const fen = cur ? cur.fen_after : moves.length ? moves[0].fen_before : undefined;
  const shapes = useMemo(() => {
    if (!cur) return [];
    const s = [];
    const svg = gradeBadgeSvg(cur.grade);
    if (svg) s.push({ orig: cur.uci.slice(2, 4), customSvg: { html: svg } });
    if (cur.best_uci && !cur.is_best && cur.grade !== "book") {
      s.push({ orig: cur.best_uci.slice(0, 2), dest: cur.best_uci.slice(2, 4), brush: "green" });
    }
    return s;
  }, [cur]);

  if (!g) return <div className="loading">…</div>;

  const explain = async () => {
    if (!cur) return;
    setExplaining(true);
    setErr(null);
    try {
      const r = await api.post("/explain", { game_id: g.id, ply: cur.ply });
      setG({ ...g, moves: g.moves.map((m) => (m.ply === cur.ply ? { ...m, explanation: r.text } : m)) });
    } catch (e) {
      setErr(t(`errors.${e.detail}`, { defaultValue: e.detail }));
    } finally {
      setExplaining(false);
    }
  };

  const explainKey = async () => {
    setExplaining(true);
    setErr(null);
    try {
      await api.post(`/games/${g.id}/explain-key-moves`);
      await load();
    } catch (e) {
      setErr(t(`errors.${e.detail}`, { defaultValue: e.detail }));
    } finally {
      setExplaining(false);
    }
  };

  const saveEdit = async () => {
    await api.put("/explain", { fen: cur.fen_before, move: cur.uci, text: editing });
    setG({ ...g, moves: g.moves.map((m) => (m.ply === cur.ply ? { ...m, explanation: editing } : m)) });
    setEditing(null);
  };

  const rows = [];
  for (const m of moves) {
    const num = Math.ceil(m.ply / 2);
    if (m.color === "white" || !rows.length || rows[rows.length - 1].num !== num) rows.push({ num, w: null, b: null });
    rows[rows.length - 1][m.color === "white" ? "w" : "b"] = m;
  }
  const mvCell = (m) => m ? (
    <button className={`mv ${m.ply === ply ? "current" : ""}`} onClick={() => setPly(m.ply)}>
      {GRADE_META[m.grade] && ["brilliant", "great", "inaccuracy", "mistake", "blunder", "best"].includes(m.grade) &&
        <span className="g" style={{ color: GRADE_META[m.grade].color }}>{GRADE_META[m.grade].sym}</span>}
      {m.san}{m.miss ? <span className="miss" title={t("grade.miss")}>✗</span> : null}
    </button>
  ) : <span className="mv empty" />;

  const players = { white: `${g.white} (${g.white_elo ?? "?"})`, black: `${g.black} (${g.black_elo ?? "?"})` };
  const counts = g.grade_counts || {};
  const analyzed = g.analysis_status === "done";
  const top = orientation === "white" ? "black" : "white";
  const bottom = orientation;
  const clockOf = (color) => {
    const ms = moves.filter((m) => m.color === color && m.ply <= ply);
    return ms.length ? fmtClock(ms[ms.length - 1].clock) : "";
  };

  return (
    <div className="game-view">
      <div className="gv-board">
        <div className="player-bar"><span><span className={`dot ${top}`} /> {players[top]}</span>{clockOf(top) && <span className="clock">{clockOf(top)}</span>}</div>
        <Board fen={fen} orientation={orientation} lastMove={cur ? [cur.uci.slice(0, 2), cur.uci.slice(2, 4)] : null} shapes={shapes} viewOnly />
        <div className="player-bar"><span><span className={`dot ${bottom}`} /> {players[bottom]}</span>{clockOf(bottom) && <span className="clock">{clockOf(bottom)}</span>}</div>
        <div className="nav-buttons">
          <button className="btn" onClick={() => go(firstPly)}>⏮</button>
          <button className="btn" onClick={() => go(ply - 1)}>◀</button>
          <button className="btn" onClick={() => go(ply + 1)}>▶</button>
          <button className="btn" onClick={() => go(lastPly)}>⏭</button>
          <button className="btn" onClick={() => setOrientation(orientation === "white" ? "black" : "white")}>⇅</button>
        </div>
        {analyzed && <EvalGraph moves={moves} current={ply} onSelect={setPly} />}
      </div>

      <div className="gv-side stack">
        <div className="card">
          <div className="row between">
            <b>{g.result} · {g.opening || g.eco || ""}</b>
            {g.url && <a href={g.url} target="_blank" rel="noreferrer" className="small">↗</a>}
          </div>
          <div className="muted small">{(g.played_at || "").slice(0, 16)} · {g.time_control} {g.book_name ? `· ${g.book_name.eco} ${g.book_name.name}` : ""}</div>
          {!analyzed && (
            <div className="msg info">
              {t(`status.${g.analysis_status}`)}{g.job && g.job.status === "running" ? ` ${Math.round(g.job.progress * 100)}%` : ""}
              {(g.analysis_status === "none" || g.analysis_status === "error") &&
                <button className="btn small" onClick={() => api.post(`/games/${g.id}/analyze`).then(load)}>{t("game.analyze")}</button>}
            </div>
          )}
        </div>

        {analyzed && (
          <div className="card">
            <table className="acc-table">
              <thead><tr><th /><th>{g.white}</th><th>{g.black}</th></tr></thead>
              <tbody>
                <tr><td>{t("game.accuracy")}</td><td><b>{g.accuracy_white ?? "–"}</b></td><td><b>{g.accuracy_black ?? "–"}</b></td></tr>
                {ORDER.map((gr) => (counts.white?.[gr] || counts.black?.[gr]) ? (
                  <tr key={gr}>
                    <td><span className="g" style={{ color: GRADE_META[gr].color }}>{GRADE_META[gr].sym}</span> {t(`grade.${gr}`)}</td>
                    <td>{counts.white?.[gr] || 0}</td><td>{counts.black?.[gr] || 0}</td>
                  </tr>
                ) : null)}
              </tbody>
            </table>
            <div className="row gap wrap">
              {moves.filter((m) => m.turning_point).map((m) => (
                <button key={m.ply} className="chip" onClick={() => setPly(m.ply)}>⚡ {Math.ceil(m.ply / 2)}{m.color === "white" ? "." : "…"}{m.san}</button>
              ))}
            </div>
          </div>
        )}

        {cur && analyzed && (
          <div className="card move-card">
            <div className="row between">
              <b>
                {Math.ceil(cur.ply / 2)}{cur.color === "white" ? "." : "…"} {cur.san}{" "}
                <span style={{ color: GRADE_META[cur.grade]?.color }}>{t(`grade.${cur.grade}`)}</span>
                {cur.miss ? <span className="tag warn">{t("grade.miss")}</span> : null}
                {cur.tactic && cur.tactic !== "positional" ? <span className="tag">{t(`tactic.${cur.tactic}`)}</span> : null}
              </b>
              <span className="muted small">{cur.win_before?.toFixed(0)}% → {cur.win_after?.toFixed(0)}%</span>
            </div>
            {!cur.is_best && cur.best_san && <div className="small">{t("game.best")}: <b>{cur.best_san}</b> <span className="muted">{cur.best_line}</span></div>}
            {cur.reply_line && <div className="small muted">{t("game.continuation")}: {cur.reply_line}</div>}
            {cur.time_spent != null && <div className="small muted">{t("game.timeSpent", { s: cur.time_spent.toFixed(1) })}</div>}
            {editing !== null ? (
              <div className="stack">
                <textarea rows={4} value={editing} onChange={(e) => setEditing(e.target.value)} />
                <div className="row gap"><button className="btn primary small" onClick={saveEdit}>{t("common.save")}</button>
                  <button className="btn small" onClick={() => setEditing(null)}>{t("common.cancel")}</button></div>
              </div>
            ) : cur.explanation ? (
              <p className="explanation">{cur.explanation} <button className="link small" onClick={() => setEditing(cur.explanation)}>✎</button></p>
            ) : (
              <button className="btn small" onClick={explain} disabled={explaining || !user.llm_available}>
                {explaining ? "…" : `💡 ${t("game.explain")}`}
              </button>
            )}
            {err && <div className="msg warn">{err}</div>}
          </div>
        )}

        <div className="moves" ref={listRef}>
          {rows.map((r) => (
            <div key={r.num} className="mrow"><span className="num">{r.num}.</span>{mvCell(r.w)}{mvCell(r.b)}</div>
          ))}
        </div>

        <div className="row gap wrap">
          {analyzed && user.llm_available && <button className="btn small" onClick={explainKey} disabled={explaining}>💡 {t("game.explainKey")}</button>}
          <button className="btn small" onClick={() => navigate(`/play?fen=${encodeURIComponent(fen)}&color=${g.user_color}&ref=game:${g.id}`)}>♟ {t("game.playFromHere")}</button>
          <Link className="btn small" to={`/coach?game=${g.id}&fen=${encodeURIComponent(fen || "")}`}>💬 {t("game.askCoach")}</Link>
          {analyzed && <button className="btn small" onClick={() => api.post(`/games/${g.id}/analyze`).then(load)}>⟳ {t("game.reanalyze")}</button>}
          <button className="btn small danger" onClick={() => { if (confirm(t("game.confirmDelete"))) api.del(`/games/${g.id}`).then(() => navigate("/games")); }}>{t("common.delete")}</button>
        </div>
      </div>
    </div>
  );
}
