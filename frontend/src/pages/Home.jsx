import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api } from "../lib/api.js";
import { useAuth } from "../App.jsx";
import GameRow from "../components/GameRow.jsx";

const TASK_LINKS = {
  daily_puzzle: "/train/puzzles?mode=daily",
  opening_review: "/train/openings?review=1",
  blunder_review: "/train/blunders",
  conversion: "/train/conversion",
  theme_puzzles: "/train/puzzles",
  puzzles: "/train/puzzles",
  sparring: "/train/sparring",
};

export default function Home() {
  const { t } = useTranslation();
  const { user } = useAuth();
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = () => api.get("/home").then(setData).catch(() => {});
  useEffect(() => {
    load();
    const iv = setInterval(load, 15000);
    return () => clearInterval(iv);
  }, []);

  const sync = async () => {
    setBusy(true);
    try {
      if (user.chesscom_username) await api.post("/games/sync", { source: "chesscom" });
      if (user.lichess_username) await api.post("/games/sync", { source: "lichess" });
      await load();
    } finally {
      setBusy(false);
    }
  };

  if (!data) return <div className="loading">…</div>;
  const noAccounts = !user.chesscom_username && !user.lichess_username;
  return (
    <div className="stack">
      <h2>{t("home.hello", { name: user.name || user.email.split("@")[0] })}</h2>
      {noAccounts && (
        <div className="card highlight">
          <p>{t("home.connect")}</p>
          <Link to="/settings" className="btn primary">{t("home.connectButton")}</Link>
        </div>
      )}
      <div className="stats-row">
        <Link to="/train/puzzles?mode=daily" className="stat"><b>{data.streak}🔥</b><span>{t("home.streak")}</span></Link>
        <Link to="/train/puzzles" className="stat"><b>{data.puzzle_rating}</b><span>{t("home.puzzleRating")}</span></Link>
        <Link to="/train/openings?review=1" className="stat"><b>{data.due.opening}</b><span>{t("home.dueOpenings")}</span></Link>
        <Link to="/train/blunders" className="stat"><b>{data.due.blunder}</b><span>{t("home.dueBlunders")}</span></Link>
      </div>

      <section className="card">
        <div className="row between">
          <h3>{t("home.plan")}</h3>
          <button className="link small" onClick={() => api.post("/plan/regenerate").then(load)}>{t("home.regenerate")}</button>
        </div>
        <ul className="tasks">
          {data.plan.tasks.map((task) => (
            <li key={task.id} className={task.done ? "done" : ""}>
              <Link to={task.type === "theme_puzzles" ? `/train/puzzles?theme=${task.theme}` : TASK_LINKS[task.type]}>
                <span className="check">{task.done ? "✓" : "○"}</span>
                <span className="grow">{t(`plan.${task.type}`, { n: task.target, theme: t(`themes.${task.theme}`, { defaultValue: task.theme }) })}</span>
                <span className="muted">{task.progress}/{task.target}</span>
              </Link>
            </li>
          ))}
        </ul>
      </section>

      <section className="card">
        <div className="row between">
          <h3>{t("home.recent")}</h3>
          {!noAccounts && <button className="btn small" onClick={sync} disabled={busy}>{t("games.sync")}</button>}
        </div>
        <p className="muted small">
          {t("home.analyzed", { a: data.games_analyzed, n: data.games_total })}
          {data.queue ? ` · ${t("home.queue", { n: data.queue })}` : ""}
        </p>
        {data.recent_games.length === 0 && <p className="muted">{t("home.noGames")}</p>}
        <div className="list">{data.recent_games.map((g) => <GameRow key={g.id} g={g} />)}</div>
        <Link to="/games" className="link">{t("home.allGames")} →</Link>
      </section>

      <div className="grid2">
        <Link to="/report" className="card tile"><b>📊 {t("nav.report")}</b><span className="muted small">{t("home.reportHint")}</span></Link>
        <Link to="/coach" className="card tile"><b>💬 {t("nav.coach")}</b><span className="muted small">{t("home.coachHint")}</span></Link>
      </div>
      {!data.has_puzzles && <p className="muted small">{t("home.noPuzzleDb")}</p>}
    </div>
  );
}
