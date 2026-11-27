import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../lib/api.js";
import PuzzleSolver from "../components/PuzzleSolver.jsx";

function fmt(ms) {
  const s = Math.round(ms / 1000);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export default function Woodpecker() {
  const { t } = useTranslation();
  const [sets, setSets] = useState(null);
  const [active, setActive] = useState(null);
  const [form, setForm] = useState({ size: 100, name: "Woodpecker" });
  const [err, setErr] = useState(null);

  const load = () => api.get("/woodpecker").then(setSets);
  useEffect(() => { load(); }, []);

  const create = async () => {
    setErr(null);
    try {
      await api.post("/woodpecker", { name: form.name, size: Number(form.size) });
      load();
    } catch (e) {
      setErr(t(`errors.${e.detail}`, { defaultValue: e.detail }));
    }
  };

  if (active) {
    const cyc = active.current;
    return (
      <div className="stack">
        <div className="row between">
          <button className="link" onClick={() => { setActive(null); load(); }}>← {t("common.back")}</button>
          {cyc && <span className="small">{cyc.position + 1}/{active.puzzle_ids.length} · ✓ {cyc.correct} · ⏱ {fmt(cyc.time_ms)}</span>}
        </div>
        {active.puzzle ? (
          <PuzzleSolver key={active.puzzle.id} puzzle={active.puzzle} onDone={async ({ correct, timeMs }) => {
            const s = await api.post(`/woodpecker/${active.id}/answer`, { correct, time_ms: timeMs });
            setTimeout(() => setActive(s), correct ? 400 : 1500);
          }} />
        ) : (
          <div className="msg ok">{t("woodpecker.cycleDone")}</div>
        )}
      </div>
    );
  }

  if (!sets) return <div className="loading">…</div>;
  return (
    <div className="stack">
      <h2>🪵 {t("train.woodpecker")}</h2>
      <p className="muted small">{t("woodpecker.intro")}</p>
      {sets.map((s) => (
        <div key={s.id} className="card">
          <div className="row between">
            <b>{s.name} ({s.size})</b>
            <button className="btn small primary" onClick={() => api.post(`/woodpecker/${s.id}/start`).then(setActive)}>
              {s.cycles.some((c) => !c.finished_at) ? t("woodpecker.continue") : t("woodpecker.start")}
            </button>
          </div>
          <table className="small-table">
            <thead><tr><th>#</th><th>{t("woodpecker.solved")}</th><th>{t("woodpecker.accuracy")}</th><th>{t("woodpecker.time")}</th></tr></thead>
            <tbody>
              {s.cycles.map((c, i) => (
                <tr key={c.id}><td>{i + 1}</td><td>{c.solved}/{s.size}</td><td>{c.solved ? Math.round((100 * c.correct) / c.solved) : 0}%</td><td>{fmt(c.time_ms)}{c.finished_at ? "" : " …"}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
      <div className="card stack">
        <h3>{t("woodpecker.new")}</h3>
        <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
        <label className="small">{t("woodpecker.size")}
          <select value={form.size} onChange={(e) => setForm({ ...form, size: e.target.value })}>
            {[50, 100, 200, 300, 500].map((n) => <option key={n} value={n}>{n}</option>)}
          </select>
        </label>
        {err && <div className="msg warn">{err}</div>}
        <button className="btn primary" onClick={create}>{t("woodpecker.create")}</button>
      </div>
    </div>
  );
}
