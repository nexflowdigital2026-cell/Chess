import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api } from "../lib/api.js";

export default function Train() {
  const { t } = useTranslation();
  const [counts, setCounts] = useState({ opening: 0, blunder: 0 });
  useEffect(() => { api.get("/review/counts").then(setCounts).catch(() => {}); }, []);
  const items = [
    ["/train/puzzles?mode=daily", "📅", "train.daily", "train.dailyHint"],
    ["/train/puzzles", "🧩", "train.puzzles", "train.puzzlesHint"],
    ["/train/openings", "📖", "train.openings", "train.openingsHint", counts.opening],
    ["/train/blunders", "🛡", "train.blunders", "train.blundersHint", counts.blunder],
    ["/train/woodpecker", "🪵", "train.woodpecker", "train.woodpeckerHint"],
    ["/train/sparring", "🤖", "train.sparring", "train.sparringHint"],
    ["/train/conversion", "🏁", "train.conversion", "train.conversionHint"],
    ["/report", "📊", "nav.report", "train.reportHint"],
    ["/train/scan", "📷", "train.scan", "train.scanHint"],
  ];
  return (
    <div className="stack">
      <h2>{t("nav.train")}</h2>
      <div className="grid2">
        {items.map(([to, icon, title, hint, badge]) => (
          <Link key={to} to={to} className="card tile">
            <b>{icon} {t(title)} {badge ? <span className="badge">{badge}</span> : null}</b>
            <span className="muted small">{t(hint)}</span>
          </Link>
        ))}
      </div>
    </div>
  );
}
