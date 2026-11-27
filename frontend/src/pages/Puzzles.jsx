import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api } from "../lib/api.js";
import PuzzleSolver from "../components/PuzzleSolver.jsx";
import Sparkline from "../components/Sparkline.jsx";

export default function Puzzles() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const mode = params.get("mode") === "daily" ? "daily" : "rated";
  const theme = params.get("theme") || "";
  const [puzzle, setPuzzle] = useState(null);
  const [result, setResult] = useState(null);
  const [rating, setRating] = useState(null);
  const [themes, setThemes] = useState([]);
  const [err, setErr] = useState(null);

  const loadRating = () => api.get("/puzzles/rating").then(setRating).catch(() => {});
  const next = async () => {
    setResult(null);
    setErr(null);
    try {
      const p = mode === "daily" ? await api.get("/puzzles/daily") : await api.get(`/puzzles/next${theme ? `?theme=${theme}` : ""}`);
      setPuzzle(p);
    } catch (e) {
      setPuzzle(null);
      setErr(t(`errors.${e.detail}`, { defaultValue: e.detail }));
    }
  };
  useEffect(() => { next(); loadRating(); }, [mode, theme]);
  useEffect(() => { api.get("/puzzles/themes").then(setThemes).catch(() => {}); }, []);

  const onDone = async ({ correct, timeMs }) => {
    const r = await api.post(`/puzzles/${puzzle.id}/attempt`, { correct, time_ms: timeMs, mode: mode === "daily" ? "daily" : "puzzle" });
    setResult({ correct, ...r });
    loadRating();
  };

  return (
    <div className="stack">
      <div className="segmented">
        <button className={mode === "daily" ? "active" : ""} onClick={() => setParams({ mode: "daily" })}>📅 {t("train.daily")}</button>
        <button className={mode === "rated" ? "active" : ""} onClick={() => setParams({})}>🧩 {t("puzzle.rated")}</button>
      </div>
      {rating && (
        <div className="row between small">
          <span>{t("puzzle.rating")}: <b>{rating.rating}</b> · {t("home.streak")}: <b>{rating.streak}🔥</b> · {t("puzzle.solved", { n: rating.solved })}</span>
          <Sparkline values={rating.history.map((h) => h.rating)} />
        </div>
      )}
      {mode === "rated" && (
        <select value={theme} onChange={(e) => setParams(e.target.value ? { theme: e.target.value } : {})}>
          <option value="">{t("puzzle.allThemes")}</option>
          {themes.slice(0, 60).map((x) => <option key={x.theme} value={x.theme}>{t(`themes.${x.theme}`, { defaultValue: x.theme })}</option>)}
        </select>
      )}
      {err && <div className="msg warn">{err}</div>}
      {puzzle && (
        <PuzzleSolver puzzle={puzzle} onDone={onDone}>
          {(result || (mode === "daily" && puzzle.solved_today)) && mode !== "daily" && <button className="btn primary" onClick={next}>{t("common.next")} →</button>}
        </PuzzleSolver>
      )}
      {result && (
        <div className={`msg ${result.correct ? "ok" : "warn"}`}>
          {result.correct ? t("puzzle.solvedIt") : t("puzzle.failed")}
          {result.rating_change ? ` (${result.rating_change > 0 ? "+" : ""}${result.rating_change})` : ""}
        </div>
      )}
      {puzzle && (
        <p className="muted small">
          #{puzzle.id} · {puzzle.rating} · {puzzle.themes.map((x) => t(`themes.${x}`, { defaultValue: x })).join(", ")}
          {puzzle.opening ? ` · ${puzzle.opening}` : ""}
        </p>
      )}
    </div>
  );
}
