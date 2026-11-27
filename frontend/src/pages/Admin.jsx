import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../lib/api.js";

export default function Admin() {
  const { t } = useTranslation();
  const [users, setUsers] = useState([]);
  const [invites, setInvites] = useState([]);
  const [costs, setCosts] = useState(null);
  const [sys, setSys] = useState(null);
  const [th, setTh] = useState(null);
  const [note, setNote] = useState("");

  const load = () => {
    api.get("/admin/users").then(setUsers);
    api.get("/admin/invites").then(setInvites);
    api.get("/admin/costs").then(setCosts);
    api.get("/admin/system").then(setSys);
    api.get("/admin/thresholds").then(setTh);
  };
  useEffect(() => { load(); }, []);

  const setLimit = async (u, value) => {
    const body = value === "" ? { unlimited: true } : { monthly_limit_usd: Number(value) };
    await api.patch(`/admin/users/${u.id}`, body);
    load();
  };
  const removeUser = async (u) => {
    if (!window.confirm(t("admin.confirmDelete"))) return;
    await api.del(`/admin/users/${u.id}`);
    load();
  };
  const removeInvite = async (code) => {
    await api.del(`/admin/invites/${code}`);
    load();
  };
  const inviteLink = (code) => `${window.location.origin}/?invite=${code}`;

  return (
    <div className="stack">
      <h2>{t("nav.admin")}</h2>
      {costs && (
        <div className="card">
          <h3>{t("admin.costs")}</h3>
          <p>{t("admin.monthTotal")}: <b>${Number(costs.month_total).toFixed(3)}</b> · {t("admin.cached", { n: costs.explanations_cached })}</p>
          <div className="table-wrap">
            <table className="small-table">
              <thead><tr><th>{t("admin.user")}</th><th>{t("admin.purpose")}</th><th>{t("admin.model")}</th><th>{t("admin.calls")}</th><th>$</th></tr></thead>
              <tbody>{costs.by_user.map((r, i) => <tr key={i}><td>{r.email || "—"}</td><td>{r.purpose}</td><td>{r.model}</td><td>{r.calls}</td><td>{r.cost}</td></tr>)}</tbody>
            </table>
          </div>
          <p className="muted small">{costs.by_month.map((m) => `${m.month}: $${m.cost}`).join(" · ")}</p>
        </div>
      )}
      <div className="card">
        <h3>{t("admin.users")}</h3>
        <div className="table-wrap">
          <table className="small-table">
            <thead><tr><th>Email</th><th>{t("admin.games")}</th><th>{t("admin.thisMonth")}</th><th>{t("admin.limit")}</th><th /></tr></thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id}>
                  <td>{u.email}{u.is_admin ? " ★" : ""}</td>
                  <td>{u.games}</td>
                  <td>${u.month_cost}</td>
                  <td><input className="narrow" defaultValue={u.monthly_limit_usd ?? ""} placeholder="∞" onBlur={(e) => setLimit(u, e.target.value)} /></td>
                  <td>{!u.is_admin && <button className="link small" onClick={() => removeUser(u)}>✕</button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="muted small">{t("admin.limitHint")}</p>
      </div>
      <div className="card stack">
        <h3>{t("admin.invites")}</h3>
        <div className="row gap">
          <input placeholder={t("admin.note")} value={note} onChange={(e) => setNote(e.target.value)} />
          <button className="btn primary" onClick={() => api.post("/admin/invites", { note }).then(() => { setNote(""); load(); })}>{t("admin.newInvite")}</button>
        </div>
        <ul className="plain">
          {invites.map((i) => (
            <li key={i.code}>
              {i.used_by ? <span className="muted">{i.code} → {i.used_by_email}</span> : (
                <>
                  <code>{i.code}</code> {i.note && <span className="muted">({i.note})</span>}{" "}
                  <button className="link small" onClick={() => navigator.clipboard && navigator.clipboard.writeText(inviteLink(i.code))}>{t("admin.copyLink")}</button>{" "}
                  <button className="link small" onClick={() => removeInvite(i.code)}>✕</button>
                </>
              )}
            </li>
          ))}
        </ul>
      </div>
      {th && (
        <div className="card stack">
          <h3>{t("admin.thresholds")}</h3>
          <p className="muted small">{t("admin.thresholdsHint")}</p>
          <div className="grid2">
            {Object.entries(th).map(([k, v]) => (
              <label key={k} className="small">{k}<input type="number" step="0.5" value={v} onChange={(e) => setTh({ ...th, [k]: e.target.value })} /></label>
            ))}
          </div>
          <button className="btn" onClick={() => api.put("/admin/thresholds", th).then(setTh)}>{t("common.save")}</button>
        </div>
      )}
      {sys && (
        <div className="card">
          <h3>{t("admin.system")}</h3>
          <p className="small">LLM: {sys.llm ? "✓" : "✗"} · {t("admin.puzzles")}: {sys.puzzles} · {t("admin.openingNames")}: {sys.opening_names} · evals: {sys.evals} · {t("admin.games")}: {sys.games}</p>
          <p className="small">{sys.jobs.map((j) => `${j.kind}/${j.status}: ${j.n}`).join(" · ")}</p>
          {sys.recent_errors.length > 0 && <ul className="plain small">{sys.recent_errors.map((e) => <li key={e.id}>#{e.id} {e.kind}: {e.message}</li>)}</ul>}
        </div>
      )}
    </div>
  );
}
