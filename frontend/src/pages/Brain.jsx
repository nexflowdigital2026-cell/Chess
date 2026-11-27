import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Chess } from "chess.js";
import { api } from "../lib/api.js";

const FILES = "abcdefgh";
const GLYPH = { wk: "♔", wq: "♕", wr: "♖", wb: "♗", wn: "♘", wp: "♙", bk: "♚", bq: "♛", br: "♜", bb: "♝", bn: "♞", bp: "♟" };
const sqName = (f, r) => `${FILES[f]}${r + 1}`;
const rnd = (n) => Math.floor(Math.random() * n);

/** Απλή σκακιέρα-πλέγμα για τα brain games (κλικ σε τετράγωνα). */
function Grid({ content = {}, onClick, flip = false, marks = {}, coords = false }) {
  const cells = [];
  for (let rr = 7; rr >= 0; rr--) {
    for (let ff = 0; ff < 8; ff++) {
      const r = flip ? 7 - rr : rr;
      const f = flip ? 7 - ff : ff;
      const name = sqName(f, r);
      cells.push(
        <button key={name} className={`grid-cell ${(r + f) % 2 ? "light" : "dark"} ${marks[name] || ""}`} onClick={() => onClick && onClick(name)}>
          {content[name] || ""}
          {coords && ff === 0 ? <span className="gc-rank">{r + 1}</span> : null}
          {coords && rr === 0 ? <span className="gc-file">{FILES[f]}</span> : null}
        </button>,
      );
    }
  }
  return <div className="grid-board">{cells}</div>;
}

function useTimer(seconds, running, onEnd) {
  const [left, setLeft] = useState(seconds);
  const cb = useRef(onEnd);
  cb.current = onEnd;
  useEffect(() => {
    if (!running) return;
    setLeft(seconds);
    const start = Date.now();
    const iv = setInterval(() => {
      const l = Math.max(0, seconds - Math.floor((Date.now() - start) / 1000));
      setLeft(l);
      if (l === 0) { clearInterval(iv); cb.current(); }
    }, 200);
    return () => clearInterval(iv);
  }, [running]);
  return left;
}

function Finish({ game, score, onAgain, extra }) {
  const { t } = useTranslation();
  const [best, setBest] = useState(null);
  useEffect(() => { api.post("/brain/score", { game, score }).then(setBest).catch(() => {}); }, []);
  return (
    <div className="stack center-text">
      <h3>{t("brain.score")}: {score}</h3>
      {extra}
      {best && <p className="muted">{best.new_best ? `🏆 ${t("brain.newBest")}` : `${t("brain.best")}: ${best.best}`}</p>}
      <button className="btn primary" onClick={onAgain}>{t("brain.again")}</button>
    </div>
  );
}

// 1. Βρες το τετράγωνο
function Squares() {
  const { t } = useTranslation();
  const [state, setState] = useState("ready");
  const [target, setTarget] = useState("e4");
  const [score, setScore] = useState(0);
  const [flip, setFlip] = useState(false);
  const [marks, setMarks] = useState({});
  const left = useTimer(30, state === "play", () => setState("done"));
  const next = () => setTarget(sqName(rnd(8), rnd(8)));
  const click = (name) => {
    if (state !== "play") return;
    const ok = name === target;
    setMarks({ [name]: ok ? "good" : "bad" });
    setTimeout(() => setMarks({}), 250);
    if (ok) setScore((s) => s + 1);
    next();
  };
  if (state === "done") return <Finish game="squares" score={score} onAgain={() => { setScore(0); setState("ready"); }} />;
  return (
    <div className="stack">
      <div className="row between"><span className="big-target">{state === "play" ? target : "—"}</span><span>⏱ {left}s · ✓ {score}</span></div>
      <Grid onClick={click} flip={flip} marks={marks} />
      {state === "ready" && (
        <div className="row gap">
          <button className="btn primary" onClick={() => { next(); setState("play"); }}>{t("brain.start")}</button>
          <button className="btn" onClick={() => setFlip(!flip)}>{flip ? t("color.black") : t("color.white")} ⇅</button>
        </div>
      )}
    </div>
  );
}

// 2. Ανοιχτό ή σκούρο τετράγωνο;
function Colors() {
  const { t } = useTranslation();
  const [state, setState] = useState("ready");
  const [target, setTarget] = useState("a1");
  const [score, setScore] = useState(0);
  const [wrong, setWrong] = useState(0);
  const left = useTimer(30, state === "play", () => setState("done"));
  const next = () => setTarget(sqName(rnd(8), rnd(8)));
  const answer = (light) => {
    const f = FILES.indexOf(target[0]);
    const r = Number(target[1]) - 1;
    const isLight = (f + r) % 2 === 1;
    if (isLight === light) setScore((s) => s + 1);
    else setWrong((w) => w + 1);
    next();
  };
  if (state === "done") return <Finish game="colors" score={Math.max(0, score - wrong)} extra={<p>✓ {score} · ✗ {wrong}</p>} onAgain={() => { setScore(0); setWrong(0); setState("ready"); }} />;
  return (
    <div className="stack center-text">
      <div className="row between"><span /><span>⏱ {left}s · ✓ {score} · ✗ {wrong}</span></div>
      <div className="big-target huge">{state === "play" ? target : "?"}</div>
      {state === "play" ? (
        <div className="row gap center">
          <button className="btn color-btn light" onClick={() => answer(true)}>{t("brain.light")}</button>
          <button className="btn color-btn dark" onClick={() => answer(false)}>{t("brain.dark")}</button>
        </div>
      ) : <button className="btn primary" onClick={() => { next(); setState("play"); }}>{t("brain.start")}</button>}
    </div>
  );
}

// 3. Μνήμη θέσης
function randomPosition(plies) {
  const c = new Chess();
  for (let i = 0; i < plies; i++) {
    const ms = c.moves();
    if (!ms.length) break;
    c.move(ms[rnd(ms.length)]);
  }
  const content = {};
  c.board().forEach((row, ri) => row.forEach((p, fi) => { if (p) content[sqName(fi, 7 - ri)] = p.color + p.type; }));
  return content;
}

function Memory() {
  const { t } = useTranslation();
  const [level, setLevel] = useState(1);
  const [state, setState] = useState("ready");
  const [pos, setPos] = useState({});
  const [questions, setQuestions] = useState([]);
  const [qi, setQi] = useState(0);
  const [score, setScore] = useState(0);
  const [feedback, setFeedback] = useState(null);
  const showSeconds = Math.max(3, 9 - level);

  const start = () => {
    const p = randomPosition(10 + level * 6);
    const occupied = Object.keys(p);
    const qs = [];
    while (qs.length < 5) {
      const sq = Math.random() < 0.7 && occupied.length ? occupied[rnd(occupied.length)] : sqName(rnd(8), rnd(8));
      if (!qs.includes(sq)) qs.push(sq);
    }
    setPos(p);
    setQuestions(qs);
    setQi(0);
    setFeedback(null);
    setState("show");
    setTimeout(() => setState("ask"), showSeconds * 1000);
  };
  const answer = (code) => {
    const sq = questions[qi];
    const ok = (pos[sq] || "") === code;
    if (ok) setScore((s) => s + level);
    setFeedback({ sq, ok, right: pos[sq] });
    setTimeout(() => {
      setFeedback(null);
      if (qi + 1 >= questions.length) setState("level-done");
      else setQi(qi + 1);
    }, 900);
  };

  if (state === "done") return <Finish game="memory" score={score} onAgain={() => { setScore(0); setLevel(1); setState("ready"); }} />;
  const content = state === "show" ? Object.fromEntries(Object.entries(pos).map(([k, v]) => [k, GLYPH[v]])) : {};
  const marks = state === "ask" && questions[qi] ? { [questions[qi]]: feedback ? (feedback.ok ? "good" : "bad") : "ask" } : {};
  return (
    <div className="stack">
      <div className="row between"><span>{t("brain.level")} {level}</span><span>✓ {score}</span></div>
      <Grid content={content} marks={marks} coords />
      {state === "ready" && <button className="btn primary" onClick={start}>{t("brain.memorize", { s: showSeconds })}</button>}
      {state === "show" && <p className="muted">{t("brain.memorizing")}</p>}
      {state === "ask" && (
        <div className="stack">
          <p>{t("brain.whatWasOn", { sq: questions[qi] })}{feedback && !feedback.ok ? ` → ${feedback.right ? GLYPH[feedback.right] : t("brain.empty")}` : ""}</p>
          <div className="piece-picker">
            <button className="btn" onClick={() => answer("")}>{t("brain.empty")}</button>
            {Object.entries(GLYPH).map(([code, g]) => <button key={code} className="btn glyph" onClick={() => answer(code)}>{g}</button>)}
          </div>
        </div>
      )}
      {state === "level-done" && (
        <div className="row gap">
          <button className="btn primary" onClick={() => { setLevel(level + 1); setState("ready"); }}>{t("brain.nextLevel")}</button>
          <button className="btn" onClick={() => setState("done")}>{t("brain.finish")}</button>
        </div>
      )}
    </div>
  );
}

// 4. Οι 8 βασίλισσες
function attacks(a, b) {
  const fa = FILES.indexOf(a[0]), ra = Number(a[1]), fb = FILES.indexOf(b[0]), rb = Number(b[1]);
  return fa === fb || ra === rb || Math.abs(fa - fb) === Math.abs(ra - rb);
}

function Queens() {
  const { t } = useTranslation();
  const [queens, setQueens] = useState([]);
  const [start, setStart] = useState(Date.now());
  const [done, setDone] = useState(null);
  const conflicts = new Set();
  queens.forEach((a, i) => queens.forEach((b, j) => { if (i !== j && attacks(a, b)) { conflicts.add(a); conflicts.add(b); } }));
  const click = (sq) => {
    if (done !== null) return;
    const q = queens.includes(sq) ? queens.filter((x) => x !== sq) : queens.concat(sq);
    setQueens(q);
    const bad = q.some((a, i) => q.some((b, j) => i !== j && attacks(a, b)));
    if (q.length === 8 && !bad) setDone(Math.round((Date.now() - start) / 1000));
  };
  if (done !== null) {
    return <Finish game="queens" score={Math.max(1, 600 - done)} extra={<p>{t("brain.solvedIn", { s: done })}</p>}
      onAgain={() => { setQueens([]); setDone(null); setStart(Date.now()); }} />;
  }
  const content = Object.fromEntries(queens.map((q) => [q, "♛"]));
  const marks = Object.fromEntries([...conflicts].map((q) => [q, "bad"]));
  return (
    <div className="stack">
      <p className="muted small">{t("brain.queensIntro")} ({queens.length}/8)</p>
      <Grid content={content} marks={marks} onClick={click} />
      <button className="btn" onClick={() => setQueens([])}>{t("brain.clear")}</button>
    </div>
  );
}

// 5. Διαδρομή ίππου: φτάσε στον στόχο με τις λιγότερες κινήσεις
const KN = [[1, 2], [2, 1], [-1, 2], [-2, 1], [1, -2], [2, -1], [-1, -2], [-2, -1]];
function knightDist(a, b) {
  const start = [FILES.indexOf(a[0]), Number(a[1]) - 1];
  const goal = `${b}`;
  const seen = new Set([a]);
  let frontier = [start];
  for (let d = 0; d < 10; d++) {
    if (frontier.some(([f, r]) => sqName(f, r) === goal)) return d;
    const nxt = [];
    for (const [f, r] of frontier) {
      for (const [df, dr] of KN) {
        const nf = f + df, nr = r + dr;
        if (nf < 0 || nf > 7 || nr < 0 || nr > 7) continue;
        const n = sqName(nf, nr);
        if (!seen.has(n)) { seen.add(n); nxt.push([nf, nr]); }
      }
    }
    frontier = nxt;
  }
  return 99;
}

function Knight() {
  const { t } = useTranslation();
  const [state, setState] = useState("ready");
  const [cur, setCur] = useState("b1");
  const [goal, setGoal] = useState("e5");
  const [moves, setMoves] = useState(0);
  const [opt, setOpt] = useState(0);
  const [score, setScore] = useState(0);
  const left = useTimer(60, state === "play", () => setState("done"));
  const newRound = () => {
    let a, b;
    do { a = sqName(rnd(8), rnd(8)); b = sqName(rnd(8), rnd(8)); } while (a === b || knightDist(a, b) < 2);
    setCur(a);
    setGoal(b);
    setOpt(knightDist(a, b));
    setMoves(0);
  };
  const click = (sq) => {
    if (state !== "play") return;
    const df = Math.abs(FILES.indexOf(sq[0]) - FILES.indexOf(cur[0]));
    const dr = Math.abs(Number(sq[1]) - Number(cur[1]));
    if (!((df === 1 && dr === 2) || (df === 2 && dr === 1))) return;
    const m = moves + 1;
    setCur(sq);
    setMoves(m);
    if (sq === goal) {
      setScore((s) => s + (m <= opt ? 2 : 1));
      setTimeout(newRound, 200);
    }
  };
  if (state === "done") return <Finish game="knight" score={score} onAgain={() => { setScore(0); setState("ready"); }} />;
  return (
    <div className="stack">
      <div className="row between"><span>{t("brain.knightGoal", { a: cur, b: goal })}</span><span>⏱ {left}s · {score}</span></div>
      <Grid content={state === "play" ? { [cur]: "♞", [goal]: "◎" } : {}} onClick={click} coords />
      {state === "ready" && <button className="btn primary" onClick={() => { newRound(); setState("play"); }}>{t("brain.start")}</button>}
      {state === "play" && <p className="muted small">{t("brain.knightMoves", { n: moves })}</p>}
    </div>
  );
}

const GAMES = { squares: Squares, colors: Colors, memory: Memory, queens: Queens, knight: Knight };

export default function Brain() {
  const { t } = useTranslation();
  const [game, setGame] = useState(null);
  const [stats, setStats] = useState({});
  useEffect(() => { if (!game) api.get("/brain/stats").then(setStats).catch(() => {}); }, [game]);
  if (game) {
    const G = GAMES[game];
    return (
      <div className="stack">
        <div className="row between"><button className="link" onClick={() => setGame(null)}>← {t("common.back")}</button><b>{t(`brain.games.${game}`)}</b></div>
        <G />
      </div>
    );
  }
  return (
    <div className="stack">
      <h2>🧠 {t("nav.brain")}</h2>
      <div className="grid2">
        {Object.keys(GAMES).map((g) => (
          <button key={g} className="card tile" onClick={() => setGame(g)}>
            <b>{t(`brain.games.${g}`)}</b>
            <span className="muted small">{t(`brain.hints.${g}`)}</span>
            {stats[g] && stats[g].best != null && <span className="small">🏆 {Math.round(stats[g].best)} · {stats[g].plays}×</span>}
          </button>
        ))}
      </div>
    </div>
  );
}
