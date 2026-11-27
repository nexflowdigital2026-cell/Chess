import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Chess } from "chess.js";
import Board from "./Board.jsx";
import { api } from "../lib/api.js";
import { tryMove } from "../lib/chess.js";

/** Επανάληψη (FSRS) των θέσεων του ρεπερτορίου: βρες τη δική σου κίνηση. */
export default function OpeningReview({ openingId, onExit }) {
  const { t } = useTranslation();
  const [cards, setCards] = useState(null);
  const [i, setI] = useState(0);
  const [fen, setFen] = useState(null);
  const [state, setState] = useState("ask"); // ask / wrong / right
  const [shapes, setShapes] = useState([]);
  const [lastMove, setLastMove] = useState(null);
  const [score, setScore] = useState({ ok: 0, bad: 0 });
  const failed = useRef(false);
  const started = useRef(Date.now());

  useEffect(() => {
    api.get(`/review/due?kind=opening${openingId ? `&opening_id=${openingId}` : ""}&limit=40`).then((c) => {
      setCards(c);
      setI(0);
    });
  }, [openingId]);

  const card = cards && cards[i];
  useEffect(() => {
    if (!card) return;
    setFen(card.fen);
    setState("ask");
    setShapes([]);
    setLastMove(null);
    failed.current = false;
    started.current = Date.now();
  }, [card && card.id]);

  if (!cards) return <div className="loading">…</div>;
  if (!card) {
    return (
      <div className="stack center-text">
        <h2>✓ {t("review.done")}</h2>
        <p>{t("review.score", score)}</p>
        <button className="btn primary" onClick={onExit}>{t("common.back")}</button>
      </div>
    );
  }

  const orientation = new Chess(card.fen).turn() === "w" ? "white" : "black";
  const onMove = async (from, to) => {
    const c = new Chess(fen);
    const m = tryMove(c, { from, to, promotion: "q" });
    if (!m) return;
    const uci = m.from + m.to + (m.promotion || "");
    const answer = card.answer_uci;
    if (uci === answer || (uci.slice(0, 4) === answer.slice(0, 4))) {
      setFen(c.fen());
      setLastMove([m.from, m.to]);
      setState("right");
      setShapes([]);
      if (!failed.current) setScore((s) => ({ ...s, ok: s.ok + 1 }));
      await api.post(`/review/${card.id}`, { correct: !failed.current, time_ms: Date.now() - started.current });
    } else {
      if (!failed.current) setScore((s) => ({ ...s, bad: s.bad + 1 }));
      failed.current = true;
      setState("wrong");
      setShapes([{ orig: answer.slice(0, 2), dest: answer.slice(2, 4), brush: "green" }]);
      setFen(card.fen + " ");
      setTimeout(() => setFen(card.fen), 10);
    }
  };

  return (
    <div className="stack">
      <div className="row between">
        <button className="link" onClick={onExit}>← {t("common.back")}</button>
        <span className="muted small">{i + 1}/{cards.length} · {card.name}</span>
      </div>
      <div className="to-move"><span className={`dot ${orientation}`} /> {t("review.findMove")}</div>
      <Board fen={fen} orientation={orientation} movable={state !== "right"} onMove={onMove} shapes={shapes} lastMove={lastMove} />
      {state === "wrong" && <div className="msg warn">{t("review.wrong", { san: card.move_san })}</div>}
      {state === "right" && (
        <div className="stack">
          <div className="msg ok">{failed.current ? t("review.nowRight") : t("review.right")} <b>{card.move_san}</b></div>
          {card.comment && <p className="explanation">{card.comment}</p>}
          {card.explanation && <p className="explanation">{card.explanation}</p>}
          <button className="btn primary" onClick={() => setI(i + 1)}>{t("common.next")} →</button>
        </div>
      )}
    </div>
  );
}
