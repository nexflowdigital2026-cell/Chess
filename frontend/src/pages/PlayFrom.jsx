import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import PlayVsEngine from "../components/PlayVsEngine.jsx";
import { api } from "../lib/api.js";

/** «Πέρασε να παίξεις από εδώ» εναντίον Stockfish. */
export default function PlayFrom() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const fen = params.get("fen");
  const [color, setColor] = useState(params.get("color") || "white");
  const [elo, setElo] = useState("");
  const [key, setKey] = useState(0);
  if (!fen) return <p>—</p>;
  return (
    <div className="stack">
      <div className="row between">
        <button className="link" onClick={() => navigate(-1)}>← {t("common.back")}</button>
        <div className="row gap">
          <select value={color} onChange={(e) => { setColor(e.target.value); setKey(key + 1); }}>
            <option value="white">{t("color.white")}</option>
            <option value="black">{t("color.black")}</option>
          </select>
          <select value={elo} onChange={(e) => { setElo(e.target.value); setKey(key + 1); }}>
            <option value="">Stockfish</option>
            {[1320, 1500, 1700, 1900, 2100, 2400].map((x) => <option key={x} value={x}>{x}</option>)}
          </select>
        </div>
      </div>
      <PlayVsEngine key={key} startFen={fen} userColor={color} elo={elo ? Number(elo) : null}
        onEnd={(r, pgn) => api.post("/sparring/games", { kind: "from_game", start_fen: fen, user_color: color, pgn, result: r, ref: params.get("ref"), bot_elo: elo ? Number(elo) : null })}
        extraButtons={<button className="btn" onClick={() => setKey(key + 1)}>{t("play.restart")}</button>} />
    </div>
  );
}
