import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Chess } from "chess.js";
import Board from "./Board.jsx";
import { api } from "../lib/api.js";
import { evalText, tryMove, uciToMove } from "../lib/chess.js";

/**
 * Παιχνίδι εναντίον Stockfish (bots, Conversion Trainer, «παίξε από εδώ», sparring ανοιγμάτων).
 * opponentBook(chess) → uci ή null: κινήσεις του αντιπάλου από το ρεπερτόριο πριν μπει ο Stockfish.
 * onUserMove(chess, move): για έλεγχο ρεπερτορίου.
 */
export default function PlayVsEngine({ startFen, userColor = "white", elo = null, movetime = 0.5, onEnd,
  opponentBook, onUserMove, allowTakeback = true, extraButtons }) {
  const { t } = useTranslation();
  const chessRef = useRef(new Chess(startFen));
  const [fen, setFen] = useState(startFen);
  const [lastMove, setLastMove] = useState(null);
  const [thinking, setThinking] = useState(false);
  const [result, setResult] = useState(null);
  const [evalInfo, setEvalInfo] = useState(null);
  const [orientation, setOrientation] = useState(userColor);
  const [note, setNote] = useState(null);
  const ended = useRef(false);

  const userTurn = () => (chessRef.current.turn() === "w") === (userColor === "white");

  const checkEnd = () => {
    const c = chessRef.current;
    if (!c.isGameOver()) return false;
    let r = "draw";
    if (c.isCheckmate()) r = userTurn() ? "loss" : "win";
    end(r);
    return true;
  };

  const end = (r) => {
    if (ended.current) return;
    ended.current = true;
    setResult(r);
    onEnd && onEnd(r, chessRef.current.pgn());
  };

  const engineMove = async () => {
    const c = chessRef.current;
    if (c.isGameOver() || ended.current) return;
    setThinking(true);
    try {
      let uci = opponentBook ? opponentBook(c) : null;
      if (uci) {
        await new Promise((r) => setTimeout(r, 350));
      } else {
        const res = await api.post("/engine/move", { fen: c.fen(), elo, movetime });
        uci = res.uci;
      }
      const m = tryMove(c, uciToMove(uci));
      if (m) setLastMove([m.from, m.to]);
      setFen(c.fen());
      checkEnd();
    } catch (e) {
      setNote(String(e.message || e));
    } finally {
      setThinking(false);
    }
  };

  useEffect(() => {
    chessRef.current = new Chess(startFen);
    ended.current = false;
    setFen(startFen);
    setResult(null);
    setLastMove(null);
    setEvalInfo(null);
    setNote(null);
    setOrientation(userColor);
    if (!userTurn()) engineMove();
  }, [startFen, userColor]);

  const onMove = (from, to) => {
    const c = chessRef.current;
    const m = tryMove(c, { from, to, promotion: "q" });
    if (!m) { setFen(c.fen()); return; }
    setLastMove([m.from, m.to]);
    setFen(c.fen());
    setEvalInfo(null);
    if (onUserMove) {
      const n = onUserMove(c, m);
      setNote(n || null);
    }
    if (!checkEnd()) engineMove();
  };

  const takeback = () => {
    const c = chessRef.current;
    if (thinking || ended.current) return;
    c.undo();
    if (!userTurn()) c.undo();
    setFen(c.fen());
    setLastMove(null);
  };

  const evaluate = async () => {
    const res = await api.post("/engine/eval", { fen: chessRef.current.fen() });
    setEvalInfo(res);
  };

  return (
    <div className="play">
      <Board fen={fen} orientation={orientation} movable={!result && !thinking && userTurn()}
        movableColor={userColor} onMove={onMove} lastMove={lastMove}
        shapes={evalInfo && evalInfo.best ? [{ orig: evalInfo.best.slice(0, 2), dest: evalInfo.best.slice(2, 4), brush: "blue" }] : []} />
      <div className="status-line">
        {thinking ? t("play.thinking") : result ? t(`play.result.${result}`) : userTurn() ? t("play.yourMove") : ""}
        {evalInfo && <span className="eval-chip">{evalText(evalInfo.cp, evalInfo.mate)} · {evalInfo.line}</span>}
      </div>
      {note && <div className="msg info">{note}</div>}
      <div className="row gap wrap">
        {!result && <button className="btn" onClick={() => end("resigned")}>{t("play.resign")}</button>}
        {!result && allowTakeback && <button className="btn" onClick={takeback}>{t("play.takeback")}</button>}
        <button className="btn" onClick={() => setOrientation(orientation === "white" ? "black" : "white")}>{t("play.flip")}</button>
        <button className="btn" onClick={evaluate}>{t("play.evaluate")}</button>
        {extraButtons}
      </div>
    </div>
  );
}
