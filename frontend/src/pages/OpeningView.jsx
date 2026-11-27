import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { Chess } from "chess.js";
import { api } from "../lib/api.js";
import { useAuth } from "../App.jsx";
import Board from "../components/Board.jsx";
import OpeningReview from "../components/OpeningReview.jsx";
import PlayVsEngine from "../components/PlayVsEngine.jsx";
import { epd, pickWeighted, tryMove, uciToMove } from "../lib/chess.js";

const START = new Chess().fen();

function buildIndex(nodes) {
  const byFen = new Map();
  for (const n of nodes) {
    if (!byFen.has(n.fen_before)) byFen.set(n.fen_before, []);
    byFen.get(n.fen_before).push(n);
  }
  return byFen;
}

// Όλες οι γραμμές του δέντρου (για το Learn)
function allLines(byFen, rootEpd) {
  const lines = [];
  const walk = (e, path, depth) => {
    const kids = byFen.get(e) || [];
    if (!kids.length || depth > 60) {
      if (path.length) lines.push(path);
      return;
    }
    for (const k of kids) walk(k.fen_after, path.concat(k), depth + 1);
  };
  walk(rootEpd, [], 0);
  return lines;
}

export default function OpeningView() {
  const { id } = useParams();
  const { t } = useTranslation();
  const { user } = useAuth();
  const navigate = useNavigate();
  const [o, setO] = useState(null);
  const [mode, setMode] = useState("browse");

  const load = () => api.get(`/openings/${id}`).then(setO);
  useEffect(() => { load(); }, [id]);
  useEffect(() => {
    if (!o || o.status === "ready") return;
    const iv = setInterval(load, 3000);
    return () => clearInterval(iv);
  }, [o && o.status]);

  const byFen = useMemo(() => (o ? buildIndex(o.nodes) : new Map()), [o]);
  if (!o) return <div className="loading">…</div>;

  if (o.status !== "ready") {
    return (
      <div className="stack">
        <Link to="/train/openings" className="link">← {t("train.openings")}</Link>
        <h2>{o.name}</h2>
        <div className="msg info">{t("openings.building")} {o.job ? `${Math.round((o.job.progress || 0) * 100)}%` : ""}</div>
      </div>
    );
  }

  const modes = ["browse", "learn", "drill", "review", "spar"];
  return (
    <div className="stack">
      <div className="row between">
        <Link to="/train/openings" className="link">← {t("train.openings")}</Link>
        <span className="muted small">{o.nodes.length} {t("openings.positions")} · {t(`openings.srcName.${o.source}`, { defaultValue: o.source })}</span>
      </div>
      <h2><span className={`dot ${o.color}`} /> {o.name}</h2>
      {!o.mine ? (
        <button className="btn primary" onClick={() => api.post(`/openings/${id}/subscribe`).then(load)}>{t("openings.add")}</button>
      ) : (
        <div className="segmented">
          {modes.map((m) => <button key={m} className={mode === m ? "active" : ""} onClick={() => setMode(m)}>{t(`openings.mode.${m}`)}</button>)}
        </div>
      )}
      {mode === "browse" && <Browse o={o} byFen={byFen} reload={load} llm={user.llm_available} />}
      {mode === "learn" && <LineTrainer o={o} byFen={byFen} learn onDone={load} />}
      {mode === "drill" && <LineTrainer o={o} byFen={byFen} />}
      {mode === "review" && <OpeningReview openingId={o.id} onExit={() => { setMode("browse"); load(); }} />}
      {mode === "spar" && <Spar o={o} byFen={byFen} />}
      {mode === "browse" && o.deviations.length > 0 && (
        <section className="card">
          <h3>{t("openings.deviations")}</h3>
          <ul className="plain">
            {o.deviations.map((d) => (
              <li key={d.id}>
                <Link to={`/games/${d.game_id}`}>{d.white} – {d.black} ({(d.played_at || "").slice(0, 10)})</Link>:{" "}
                {d.who === "user" ? t("openings.youPlayed", { ply: Math.ceil(d.ply / 2), played: d.played_san, expected: d.expected_san })
                  : t("openings.oppPlayed", { ply: Math.ceil(d.ply / 2), played: d.played_san })}
              </li>
            ))}
          </ul>
        </section>
      )}
      {mode === "browse" && o.mine && (
        <div className="row gap">
          <button className="btn small" onClick={() => api.del(`/openings/${id}/subscribe`).then(load)}>{t("openings.remove")}</button>
          {(o.created_by === user.id || user.is_admin) && <button className="btn small danger" onClick={() => { if (confirm(t("openings.confirmDelete"))) api.del(`/openings/${id}`).then(() => navigate("/train/openings")); }}>{t("common.delete")}</button>}
        </div>
      )}
    </div>
  );
}

function Browse({ o, byFen, reload, llm }) {
  const { t } = useTranslation();
  const [path, setPath] = useState([]);
  const [busy, setBusy] = useState(null);
  const [comment, setComment] = useState(null);
  const chess = useMemo(() => {
    const c = new Chess();
    for (const n of path) tryMove(c, uciToMove(n.move_uci));
    return c;
  }, [path]);
  const kids = byFen.get(epd(chess.fen())) || [];
  const last = path[path.length - 1];

  const explain = async (n) => {
    setBusy(n.id);
    try {
      await api.post(`/opening-nodes/${n.id}/explain`);
      await reload();
    } finally {
      setBusy(null);
    }
  };
  const node = last && o.nodes.find((x) => x.id === last.id);

  return (
    <div className="ov-browse">
      <Board fen={chess.fen()} orientation={o.color} viewOnly
        lastMove={last ? [last.move_uci.slice(0, 2), last.move_uci.slice(2, 4)] : null}
        shapes={kids.map((k) => ({ orig: k.move_uci.slice(0, 2), dest: k.move_uci.slice(2, 4), brush: k.is_user_move ? "green" : "paleBlue" }))} />
      <div className="stack">
        <div className="crumbs">
          <button className="chip" onClick={() => setPath([])}>⌂</button>
          {path.map((n, i) => (
            <button key={i} className="chip" onClick={() => setPath(path.slice(0, i + 1))}>
              {n.ply % 2 ? `${Math.ceil(n.ply / 2)}.` : ""}{n.move_san}
            </button>
          ))}
        </div>
        {node && (
          <div className="card">
            {node.comment && <p className="explanation">{node.comment}</p>}
            {node.explanation && <p className="explanation">{node.explanation}</p>}
            {comment !== null ? (
              <div className="stack">
                <textarea rows={3} value={comment} onChange={(e) => setComment(e.target.value)} />
                <button className="btn small primary" onClick={() => api.patch(`/opening-nodes/${node.id}`, { comment }).then(() => { setComment(null); reload(); })}>{t("common.save")}</button>
              </div>
            ) : (
              <div className="row gap">
                <button className="link small" onClick={() => setComment(node.comment || "")}>✎ {t("openings.editComment")}</button>
                {!node.explanation && llm && <button className="link small" disabled={busy === node.id} onClick={() => explain(node)}>💡 {t("game.explain")}</button>}
              </div>
            )}
          </div>
        )}
        <div className="list">
          {kids.length === 0 && <p className="muted">{t("openings.endOfLine")}</p>}
          {kids.map((k) => (
            <button key={k.id} className="game-row" onClick={() => setPath(path.concat(k))}>
              <b>{k.move_san}</b>
              <span className="grow muted small">{k.is_user_move ? t("openings.yourMove") : t("openings.theirMove")}</span>
              <span className="small">{k.frequency != null ? `${Math.round(k.frequency * 100)}%` : ""}{k.games ? ` · ${k.games.toLocaleString()}` : ""}</span>
              {o.cards[String(k.id)] && o.cards[String(k.id)].reps > 0 ? <span className="tag ok">✓</span> : null}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}

/** Learn (με βέλος και εξήγηση) και Drill (από μνήμης). */
function LineTrainer({ o, byFen, learn = false, onDone }) {
  const { t } = useTranslation();
  const rootEpd = epd(START);
  const lines = useMemo(() => allLines(byFen, rootEpd), [byFen]);
  const [line, setLine] = useState(null);
  const [step, setStep] = useState(0);
  const [fen, setFen] = useState(START);
  const [shapes, setShapes] = useState([]);
  const [lastMove, setLastMove] = useState(null);
  const [msg, setMsg] = useState(null);
  const [done, setDone] = useState(false);
  const [errors, setErrors] = useState(0);
  const chess = useRef(new Chess());

  const pickLine = () => {
    if (learn) {
      const unlearned = lines.filter((l) => l.some((n) => n.is_user_move && !(o.cards[String(n.id)]?.reps > 0)));
      return (unlearned.length ? unlearned : lines)[0];
    }
    // Drill: τυχαία γραμμή με βάρος τη συχνότητα των κινήσεων του αντιπάλου
    const path = [];
    let e = rootEpd;
    for (let d = 0; d < 60; d++) {
      const kids = byFen.get(e) || [];
      if (!kids.length) break;
      const k = kids[0].is_user_move ? kids[0] : pickWeighted(kids, (x) => x.frequency ?? 1 / kids.length);
      path.push(k);
      e = k.fen_after;
    }
    return path;
  };

  const start = () => {
    const l = pickLine();
    chess.current = new Chess();
    setLine(l);
    setStep(0);
    setFen(START);
    setLastMove(null);
    setShapes([]);
    setMsg(null);
    setDone(false);
    setErrors(0);
  };
  useEffect(() => { if (lines.length) start(); }, [lines.length]);

  // Αυτόματες κινήσεις του αντιπάλου, βέλος στις δικές σου (Learn)
  useEffect(() => {
    if (!line || done) return;
    if (step >= line.length) {
      setDone(true);
      if (learn) {
        api.post(`/openings/${o.id}/learned`, { node_ids: line.filter((n) => n.is_user_move).map((n) => n.id) }).then(() => onDone && onDone());
      }
      return;
    }
    const n = line[step];
    if (!n.is_user_move) {
      const tm = setTimeout(() => {
        const m = tryMove(chess.current, uciToMove(n.move_uci));
        if (m) setLastMove([m.from, m.to]);
        setFen(chess.current.fen());
        setStep(step + 1);
      }, step === 0 ? 300 : 500);
      return () => clearTimeout(tm);
    }
    if (learn) {
      setShapes([{ orig: n.move_uci.slice(0, 2), dest: n.move_uci.slice(2, 4), brush: "green" }]);
      setMsg(n.comment || n.explanation || null);
    }
  }, [line, step, done]);

  if (!lines.length) return <p className="muted">{t("openings.empty")}</p>;
  if (!line) return null;
  const n = line[step];

  const onMove = (from, to) => {
    if (!n || !n.is_user_move) return;
    const c = chess.current;
    const m = tryMove(c, { from, to, promotion: "q" });
    if (!m) { setFen(c.fen()); return; }
    if ((m.from + m.to) === n.move_uci.slice(0, 4)) {
      setFen(c.fen());
      setLastMove([m.from, m.to]);
      setShapes([]);
      setMsg(null);
      setStep(step + 1);
    } else {
      c.undo();
      setErrors(errors + 1);
      setFen(c.fen() + " ");
      setTimeout(() => setFen(c.fen()), 10);
      setShapes([{ orig: n.move_uci.slice(0, 2), dest: n.move_uci.slice(2, 4), brush: "red" }]);
      setMsg(t("openings.wrongTry", { san: n.move_san }));
    }
  };

  return (
    <div className="stack">
      <Board fen={fen} orientation={o.color} movable={!done && n && n.is_user_move} movableColor={o.color}
        onMove={onMove} shapes={shapes} lastMove={lastMove} />
      <div className="muted small">{line.map((x, i) => <span key={i} className={i < step ? "" : "dim"}>{x.ply % 2 ? `${Math.ceil(x.ply / 2)}.` : ""}{i < step || (learn && i === step) ? x.move_san : "…"} </span>)}</div>
      {msg && <div className="msg info">{msg}</div>}
      {done && <div className="msg ok">{t("openings.lineDone", { n: errors })}</div>}
      {done && <button className="btn primary" onClick={start}>{t("openings.nextLine")}</button>}
    </div>
  );
}

/** Sparring στο άνοιγμα: ο αντίπαλος παίζει με βάρος τη συχνότητα, μετά συνεχίζει ο Stockfish. */
function Spar({ o, byFen }) {
  const { t } = useTranslation();
  const [elo, setElo] = useState(1900);
  const [key, setKey] = useState(0);
  const [result, setResult] = useState(null);

  const opponentBook = (c) => {
    const kids = (byFen.get(epd(c.fen())) || []).filter((k) => !k.is_user_move);
    if (!kids.length) return null;
    return pickWeighted(kids, (x) => x.frequency ?? 1 / kids.length).move_uci;
  };
  const onUserMove = (c, m) => {
    const before = new Chess(m.before);
    const kids = (byFen.get(epd(before.fen())) || []).filter((k) => k.is_user_move);
    if (!kids.length) return null;
    const ok = kids.some((k) => k.move_uci.slice(0, 4) === m.from + m.to);
    return ok ? null : t("openings.leftRepertoire", { san: kids[0].move_san });
  };

  return (
    <div className="stack">
      <div className="row gap">
        <label className="small">{t("sparring.botLevel")}
          <select value={elo} onChange={(e) => setElo(Number(e.target.value))}>
            {[1320, 1500, 1700, 1900, 2100, 2400, 2700].map((x) => <option key={x} value={x}>{x}</option>)}
          </select>
        </label>
        <button className="btn small" onClick={() => { setKey(key + 1); setResult(null); }}>{t("sparring.newGame")}</button>
      </div>
      <PlayVsEngine key={key} startFen={START} userColor={o.color} elo={elo} opponentBook={opponentBook}
        onUserMove={onUserMove} onEnd={(r, pgn) => {
          setResult(r);
          api.post("/sparring/games", { kind: "opening", bot_elo: elo, user_color: o.color, pgn, result: r, ref: String(o.id) });
        }} />
      {result && <div className="msg info">{t(`play.result.${result}`)}</div>}
    </div>
  );
}
