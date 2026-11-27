import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api } from "../lib/api.js";
import { useAuth } from "../App.jsx";
import PuzzleSolver from "../components/PuzzleSolver.jsx";

/** Blunder Training: οι θέσεις όπου έκανες λάθος, σε επανάληψη (FSRS), με Blunder Shield. */
export default function BlunderTraining() {
  const { t } = useTranslation();
  const { user, refresh } = useAuth();
  const [cards, setCards] = useState(null);
  const [i, setI] = useState(0);
  const [result, setResult] = useState(null);
  const [all, setAll] = useState(null);

  useEffect(() => {
    api.get("/review/due?kind=blunder&limit=30").then((c) => setCards(c.filter((x) => x.puzzle)));
    api.get("/puzzles/mine").then(setAll);
  }, []);

  if (!cards) return <div className="loading">…</div>;
  const card = cards[i];
  const toggleShield = async () => {
    await api.patch("/me", { blunder_shield: !user.blunder_shield });
    refresh();
  };

  return (
    <div className="stack">
      <div className="row between">
        <h2>🛡 {t("train.blunders")}</h2>
        <label className="small row gap"><input type="checkbox" checked={!!user.blunder_shield} onChange={toggleShield} /> {t("puzzle.shield")}</label>
      </div>
      {!card && (
        <div className="stack">
          <div className="msg ok">{cards.length ? t("review.done") : t("blunders.none")}</div>
          {all && all.length > 0 && <p className="muted small">{t("blunders.total", { n: all.length })}</p>}
        </div>
      )}
      {card && (
        <>
          <p className="muted small">{i + 1}/{cards.length} · {card.puzzle.source === "miss" ? t("blunders.miss") : t("blunders.blunder")}</p>
          <PuzzleSolver key={card.id} puzzle={card.puzzle} shield={!!user.blunder_shield} onDone={async ({ correct, timeMs }) => {
            const r = await api.post(`/puzzles/${card.puzzle.id}/attempt`, { correct, time_ms: timeMs, mode: "blunder" });
            setResult({ correct, ...r });
          }}>
            {result && <button className="btn primary" onClick={() => { setResult(null); setI(i + 1); }}>{t("common.next")} →</button>}
            {card.puzzle.game_id && <Link className="btn" to={`/games/${card.puzzle.game_id}`}>{t("blunders.toGame")}</Link>}
          </PuzzleSolver>
          {result && (
            <div className={`msg ${result.correct ? "ok" : "warn"}`}>
              {result.correct ? t("puzzle.solvedIt") : t("puzzle.failed")}
            </div>
          )}
        </>
      )}
    </div>
  );
}
