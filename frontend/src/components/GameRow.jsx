import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";

export default function GameRow({ g }) {
  const { t } = useTranslation();
  const opp = g.user_color === "white" ? g.black : g.white;
  const acc = g.user_color === "white" ? g.accuracy_white : g.accuracy_black;
  return (
    <Link to={`/games/${g.id}`} className={`game-row ${g.user_result || ""}`}>
      <span className={`res ${g.user_result || ""}`}>{g.user_result ? t(`result.${g.user_result}`) : "–"}</span>
      <span className="grow">
        <span className={`dot ${g.user_color}`} /> {opp}
        <span className="muted small block">{g.opening || "—"}</span>
      </span>
      <span className="right">
        {g.analysis_status === "done" ? <b>{acc != null ? acc.toFixed(1) : "–"}</b> : <span className="muted small">{t(`status.${g.analysis_status}`)}</span>}
        <span className="muted small block">{(g.played_at || "").slice(0, 10)} · {g.time_class ? t(`tc.${g.time_class}`) : ""}</span>
      </span>
    </Link>
  );
}
