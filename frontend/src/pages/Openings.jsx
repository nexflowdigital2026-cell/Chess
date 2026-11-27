import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api } from "../lib/api.js";
import OpeningReview from "../components/OpeningReview.jsx";

export default function Openings() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [list, setList] = useState(null);
  const [creating, setCreating] = useState(false);
  const [review, setReview] = useState(params.get("review") === "1");

  const load = () => api.get("/openings").then(setList);
  useEffect(() => { load(); }, []);

  if (review) return <OpeningReview onExit={() => { setReview(false); load(); }} />;
  if (!list) return <div className="loading">…</div>;
  const mine = list.filter((o) => o.mine);
  const others = list.filter((o) => !o.mine);
  const totalDue = mine.reduce((s, o) => s + (o.due || 0), 0);
  return (
    <div className="stack">
      <div className="row between">
        <h2>{t("train.openings")}</h2>
        <button className="btn primary small" onClick={() => setCreating(!creating)}>+ {t("openings.new")}</button>
      </div>
      {creating && <CreateOpening onCreated={(id) => navigate(`/train/openings/${id}`)} />}
      {totalDue > 0 && <button className="btn primary" onClick={() => setReview(true)}>{t("openings.reviewAll", { n: totalDue })}</button>}
      <h3>{t("openings.mine")}</h3>
      {mine.length === 0 && <p className="muted">{t("openings.none")}</p>}
      <div className="list">
        {mine.map((o) => (
          <Link key={o.id} to={`/train/openings/${o.id}`} className="game-row">
            <span className={`dot ${o.color}`} />
            <span className="grow">{o.name}<span className="muted small block">{o.eco || ""} · {t(`openings.status.${o.status}`, { defaultValue: o.status })} · {o.nodes} {t("openings.positions")}</span></span>
            <span className="right small">{o.learned}/{o.cards}{o.due ? <span className="badge">{o.due}</span> : null}</span>
          </Link>
        ))}
      </div>
      {others.length > 0 && (
        <>
          <h3>{t("openings.shared")}</h3>
          <div className="list">
            {others.map((o) => (
              <Link key={o.id} to={`/train/openings/${o.id}`} className="game-row">
                <span className={`dot ${o.color}`} />
                <span className="grow">{o.name}<span className="muted small block">{o.nodes} {t("openings.positions")}</span></span>
              </Link>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

function CreateOpening({ onCreated }) {
  const { t } = useTranslation();
  const [src, setSrc] = useState("name");
  const [q, setQ] = useState("");
  const [names, setNames] = useState([]);
  const [form, setForm] = useState({ color: "white", name: "", opening_name_id: null, moves: "", pgn: "", study_url: "", mode: "explorer", max_ply: 20 });
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (src !== "name") return;
    const tm = setTimeout(() => api.get(`/opening-names?q=${encodeURIComponent(q)}`).then(setNames), 250);
    return () => clearTimeout(tm);
  }, [q, src]);

  const submit = async () => {
    setErr(null);
    setBusy(true);
    const body = { color: form.color, name: form.name || undefined, mode: form.mode, max_ply: Number(form.max_ply) };
    if (src === "name") body.opening_name_id = form.opening_name_id;
    if (src === "moves") body.moves = form.moves;
    if (src === "pgn") body.pgn = form.pgn;
    if (src === "study") body.study_url = form.study_url;
    try {
      const r = await api.post("/openings", body);
      onCreated(r.id);
    } catch (e) {
      setErr(t(`errors.${e.detail}`, { defaultValue: e.detail }));
    } finally {
      setBusy(false);
    }
  };

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  return (
    <div className="card stack">
      <div className="segmented">
        {["name", "moves", "pgn", "study"].map((s) => (
          <button key={s} className={src === s ? "active" : ""} onClick={() => setSrc(s)}>{t(`openings.src.${s}`)}</button>
        ))}
      </div>
      <div className="segmented">
        <button className={form.color === "white" ? "active" : ""} onClick={() => setForm({ ...form, color: "white" })}>{t("openings.asWhite")}</button>
        <button className={form.color === "black" ? "active" : ""} onClick={() => setForm({ ...form, color: "black" })}>{t("openings.asBlack")}</button>
      </div>
      {src === "name" && (
        <>
          <input placeholder={t("openings.searchName")} value={q} onChange={(e) => setQ(e.target.value)} />
          <div className="pick-list">
            {names.map((n) => (
              <button key={n.id} className={form.opening_name_id === n.id ? "active" : ""} onClick={() => setForm({ ...form, opening_name_id: n.id, name: n.name })}>
                <b>{n.eco}</b> {n.name}<span className="muted small block">{n.pgn}</span>
              </button>
            ))}
          </div>
        </>
      )}
      {src === "moves" && <input placeholder="1. e4 c5 2. Nf3 d6" value={form.moves} onChange={set("moves")} />}
      {src === "pgn" && <textarea rows={6} placeholder={t("openings.pgnHint")} value={form.pgn} onChange={set("pgn")} />}
      {src === "study" && <input placeholder="https://lichess.org/study/…" value={form.study_url} onChange={set("study_url")} />}
      <input placeholder={t("openings.name")} value={form.name} onChange={set("name")} />
      {(src === "name" || src === "moves") && (
        <div className="row gap wrap">
          <label className="small">{t("openings.source")}
            <select value={form.mode} onChange={set("mode")}>
              <option value="explorer">{t("openings.modeExplorer")}</option>
              <option value="engine">{t("openings.modeEngine")}</option>
            </select>
          </label>
          <label className="small">{t("openings.depth")}
            <select value={form.max_ply} onChange={set("max_ply")}>
              {[12, 16, 20, 24].map((d) => <option key={d} value={d}>{d / 2}</option>)}
            </select>
          </label>
        </div>
      )}
      {err && <div className="msg warn">{err}</div>}
      <button className="btn primary" onClick={submit} disabled={busy || (src === "name" && !form.opening_name_id)}>{t("openings.create")}</button>
    </div>
  );
}
