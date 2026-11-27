import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { Chess } from "chess.js";
import { api } from "../lib/api.js";
import Board from "../components/Board.jsx";
import { evalText } from "../lib/chess.js";

/** Scan: φωτογραφία/screenshot σκακιέρας → FEN → ανάλυση. */
export default function Scan() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [fen, setFen] = useState("");
  const [res, setRes] = useState(null);
  const [ev, setEv] = useState(null);
  const [err, setErr] = useState(null);
  const [preview, setPreview] = useState(null);

  const upload = async (file) => {
    if (!file) return;
    setErr(null);
    setEv(null);
    setPreview(URL.createObjectURL(file));
    setBusy(true);
    const fd = new FormData();
    fd.append("file", file);
    try {
      const r = await api.upload("/scan", fd);
      setRes(r);
      setFen(r.fen);
    } catch (e) {
      setErr(t(`errors.${e.detail}`, { defaultValue: e.detail }));
    } finally {
      setBusy(false);
    }
  };

  let valid = false;
  try { valid = !!fen && !!new Chess(fen); } catch { valid = false; }
  const flipSide = () => {
    const p = fen.split(" ");
    p[1] = p[1] === "w" ? "b" : "w";
    setFen(p.join(" "));
    setEv(null);
  };
  const analyse = async () => {
    setErr(null);
    try { setEv(await api.post("/engine/eval", { fen, nodes: 2000000 })); } catch (e) { setErr(t(`errors.${e.detail}`, { defaultValue: e.detail })); }
  };

  return (
    <div className="stack">
      <h2>📷 {t("train.scan")}</h2>
      <p className="muted small">{t("scan.intro")}</p>
      <label className="btn primary file-btn">
        {busy ? t("scan.reading") : t("scan.choose")}
        <input type="file" accept="image/*" capture="environment" onChange={(e) => upload(e.target.files[0])} hidden />
      </label>
      {preview && <img src={preview} alt="" className="scan-preview" />}
      {err && <div className="msg warn">{err}</div>}
      {res && (
        <div className="stack">
          {res.confidence !== "high" && <div className="msg info">{t("scan.check")}</div>}
          {valid && <Board fen={fen} orientation={fen.split(" ")[1] === "w" ? "white" : "black"} viewOnly
            shapes={ev && ev.best ? [{ orig: ev.best.slice(0, 2), dest: ev.best.slice(2, 4), brush: "green" }] : []} />}
          <input value={fen} onChange={(e) => { setFen(e.target.value); setEv(null); }} className="mono" />
          <div className="row gap wrap">
            <button className="btn" onClick={flipSide}>{t("scan.sideToMove")}: {fen.split(" ")[1] === "w" ? t("color.white") : t("color.black")}</button>
            <button className="btn primary" disabled={!valid} onClick={analyse}>{t("scan.analyse")}</button>
            <button className="btn" disabled={!valid} onClick={() => navigate(`/play?fen=${encodeURIComponent(fen)}&color=${fen.split(" ")[1] === "w" ? "white" : "black"}`)}>{t("game.playFromHere")}</button>
            <button className="btn" disabled={!valid} onClick={() => navigate(`/coach?fen=${encodeURIComponent(fen)}`)}>{t("game.askCoach")}</button>
          </div>
          {ev && <div className="card"><b>{evalText(ev.cp, ev.mate)}</b> · {ev.best_san} <span className="muted small block">{ev.line}</span></div>}
        </div>
      )}
    </div>
  );
}
