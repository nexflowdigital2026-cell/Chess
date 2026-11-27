import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Chess } from "chess.js";
import { api } from "../lib/api.js";
import PlayVsEngine from "../components/PlayVsEngine.jsx";

const START = new Chess().fen();

export default function Sparring() {
  const { t } = useTranslation();
  const [bots, setBots] = useState(null);
  const [game, setGame] = useState(null);

  const load = () => api.get("/sparring/bots").then(setBots);
  useEffect(() => { load(); }, []);

  if (game) {
    return (
      <div className="stack">
        <div className="row between">
          <button className="link" onClick={() => { setGame(null); load(); }}>← {t("common.back")}</button>
          <b>{game.bot.name} {game.bot.elo ? `(${game.bot.elo})` : ""}</b>
        </div>
        <PlayVsEngine key={game.key} startFen={START} userColor={game.color} elo={game.bot.elo} movetime={game.bot.elo ? 0.3 : 1.0}
          onEnd={(r, pgn) => api.post("/sparring/games", { kind: "bot", bot_elo: game.bot.elo, user_color: game.color, pgn, result: r })}
          extraButtons={<button className="btn" onClick={() => setGame({ ...game, key: game.key + 1, color: game.color === "white" ? "black" : "white" })}>{t("sparring.rematch")}</button>} />
      </div>
    );
  }
  if (!bots) return <div className="loading">…</div>;
  return (
    <div className="stack">
      <h2>🤖 {t("train.sparring")}</h2>
      <p className="muted small">{t("sparring.intro")}</p>
      <div className="list">
        {bots.map((b) => (
          <div key={b.id} className="game-row">
            <span className="grow"><b>{b.name}</b> <span className="muted">{b.elo || "∞"}</span>
              <span className="muted small block">{t("sparring.record", { w: b.wins, d: b.draws, l: b.losses })}</span></span>
            <button className="btn small" onClick={() => setGame({ bot: b, color: "white", key: 0 })}>♔</button>
            <button className="btn small" onClick={() => setGame({ bot: b, color: "black", key: 0 })}>♚</button>
          </div>
        ))}
      </div>
    </div>
  );
}
