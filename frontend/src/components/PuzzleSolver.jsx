import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Chess } from "chess.js";
import Board from "./Board.jsx";
import { api } from "../lib/api.js";
import { flipTurn, tryMove, uciToMove } from "../lib/chess.js";

/**
 * Επίλυση puzzle (Lichess ή από τις παρτίδες σου).
 * puzzle: { id, fen, setup, solution[], source, threat }
 * shield: Blunder Shield, πρώτα «τι απειλεί ο αντίπαλος;»
 * onDone({ correct, timeMs })
 */
export default function PuzzleSolver({ puzzle, shield = false, onDone, checkRemote, children }) {
  const { t } = useTranslation();
  const [fen, setFen] = useState(puzzle.fen);
  const [phase, setPhase] = useState("setup");
  const [index, setIndex] = useState(0);
  const [lastMove, setLastMove] = useState(null);
  const [shapes, setShapes] = useState([]);
  const [msg, setMsg] = useState(null);
  const failed = useRef(false);
  const started = useRef(Date.now());
  const chessRef = useRef(new Chess(puzzle.fen));

  const solverColor = (() => {
    const turn = new Chess(puzzle.fen).turn();
    const c = puzzle.setup ? (turn === "w" ? "b" : "w") : turn;
    return c === "w" ? "white" : "black";
  })();

  useEffect(() => {
    const c = new Chess(puzzle.fen);
    chessRef.current = c;
    failed.current = false;
    setFen(c.fen());
    setIndex(0);
    setShapes([]);
    setMsg(null);
    setLastMove(null);
    setPhase("setup");
    const timer = setTimeout(() => {
      if (puzzle.setup) {
        const m = tryMove(c, uciToMove(puzzle.setup));
        if (m) setLastMove([m.from, m.to]);
        setFen(c.fen());
      }
      started.current = Date.now();
      if (shield && puzzle.threat) {
        setPhase("shield");
        setMsg({ kind: "info", text: t("puzzle.shieldAsk") });
      } else {
        setPhase("solve");
      }
    }, puzzle.setup ? 600 : 50);
    return () => clearTimeout(timer);
  }, [puzzle.id]);

  const finish = (correct) => {
    setPhase("done");
    onDone && onDone({ correct, timeMs: Date.now() - started.current });
  };

  const onShieldMove = (from, to) => {
    const guess = from + to;
    const ok = puzzle.threat && guess === puzzle.threat.slice(0, 4);
    setShapes([{ orig: puzzle.threat.slice(0, 2), dest: puzzle.threat.slice(2, 4), brush: ok ? "green" : "red" }]);
    setMsg({ kind: ok ? "ok" : "warn", text: ok ? t("puzzle.shieldRight") : t("puzzle.shieldWrong") });
    setPhase("shield-result");
  };

  const onMove = async (from, to) => {
    if (phase === "shield") return onShieldMove(from, to);
    if (phase !== "solve") return;
    const c = chessRef.current;
    const before = c.fen();
    const expected = puzzle.solution[index];
    const promo = expected && expected.slice(0, 4) === from + to && expected.length > 4 ? expected[4] : "q";
    const mv = tryMove(c, { from, to, promotion: promo });
    if (!mv) { setFen(c.fen()); return; }
    const uci = mv.from + mv.to + (mv.promotion || "");
    setFen(c.fen());
    setLastMove([mv.from, mv.to]);
    setShapes([]);
    let res;
    if (puzzle.source === "lichess" && !checkRemote) {
      const ok = uci === expected || c.isCheckmate();
      res = ok ? { correct: true, done: c.isCheckmate() || index + 1 >= puzzle.solution.length, reply: puzzle.solution[index + 1] } : { correct: false };
    } else {
      try {
        res = await api.post(`/puzzles/${puzzle.id}/check`, { fen: before, move: uci, index });
      } catch {
        res = { correct: uci === expected, done: true };
      }
    }
    if (!res.correct) {
      failed.current = true;
      setMsg({ kind: "warn", text: t("puzzle.wrong") });
      setTimeout(() => {
        c.undo();
        setFen(c.fen());
        setLastMove(null);
      }, 500);
      return;
    }
    setMsg({ kind: "ok", text: res.alternative ? t("puzzle.alsoGood") : t("puzzle.correct") });
    if (res.done || !res.reply) return finish(!failed.current);
    setTimeout(() => {
      const r = tryMove(c, uciToMove(res.reply));
      if (r) setLastMove([r.from, r.to]);
      setFen(c.fen());
      setIndex(index + 2);
      if (index + 2 >= puzzle.solution.length) finish(!failed.current);
    }, 350);
  };

  const hint = () => {
    const e = puzzle.solution[index];
    if (!e) return;
    failed.current = true;
    setShapes([{ orig: e.slice(0, 2), brush: "blue" }]);
  };

  const showSolution = () => {
    const e = puzzle.solution[index];
    if (!e) return;
    failed.current = true;
    setShapes([{ orig: e.slice(0, 2), dest: e.slice(2, 4), brush: "green" }]);
  };

  const boardFen = phase === "shield" ? flipTurn(fen) : fen;
  return (
    <div className="puzzle">
      <div className="to-move">
        <span className={`dot ${solverColor}`} /> {t(solverColor === "white" ? "puzzle.whiteToMove" : "puzzle.blackToMove")}
        {phase === "shield" && <span className="tag">{t("puzzle.shield")}</span>}
      </div>
      <Board fen={boardFen} orientation={solverColor} movable={phase === "solve" || phase === "shield"}
        onMove={onMove} lastMove={lastMove} shapes={shapes} />
      {msg && <div className={`msg ${msg.kind}`}>{msg.text}</div>}
      <div className="row gap">
        {phase === "shield-result" && <button className="btn primary" onClick={() => { setShapes([]); setMsg(null); setPhase("solve"); }}>{t("puzzle.continue")}</button>}
        {phase === "solve" && <button className="btn" onClick={hint}>{t("puzzle.hint")}</button>}
        {phase === "solve" && <button className="btn" onClick={showSolution}>{t("puzzle.solution")}</button>}
        {children}
      </div>
    </div>
  );
}
