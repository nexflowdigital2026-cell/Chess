import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../lib/api.js";
import { useAuth } from "../App.jsx";

export default function Settings() {
  const { t, i18n } = useTranslation();
  const { user, setUser, logout } = useAuth();
  const [form, setForm] = useState({
    name: user.name || "", chesscom_username: user.chesscom_username || "", lichess_username: user.lichess_username || "",
    lang: user.lang, blunder_shield: !!user.blunder_shield,
  });
  const [pw, setPw] = useState({ current_password: "", password: "" });
  const [msg, setMsg] = useState(null);

  const save = async () => {
    setMsg(null);
    try {
      const u = await api.patch("/me", form);
      setUser({ ...user, ...u });
      i18n.changeLanguage(u.lang);
      setMsg({ kind: "ok", text: t("settings.saved") });
    } catch (e) {
      setMsg({ kind: "warn", text: t(`errors.${e.detail}`, { defaultValue: e.detail }) });
    }
  };
  const changePw = async () => {
    try {
      await api.patch("/me", pw);
      setPw({ current_password: "", password: "" });
      setMsg({ kind: "ok", text: t("settings.saved") });
    } catch (e) {
      setMsg({ kind: "warn", text: t(`errors.${e.detail}`, { defaultValue: e.detail }) });
    }
  };
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });

  return (
    <div className="stack">
      <h2>{t("nav.settings")}</h2>
      <div className="card stack">
        <label>{t("login.name")}<input value={form.name} onChange={set("name")} /></label>
        <label>Chess.com username<input value={form.chesscom_username} onChange={set("chesscom_username")} autoCapitalize="none" /></label>
        <label>Lichess username<input value={form.lichess_username} onChange={set("lichess_username")} autoCapitalize="none" /></label>
        <p className="muted small">{t("settings.syncHint")}</p>
        <label>{t("settings.language")}
          <select value={form.lang} onChange={set("lang")}>
            <option value="el">Ελληνικά</option>
            <option value="en">English</option>
          </select>
        </label>
        <label className="row gap"><input type="checkbox" checked={form.blunder_shield} onChange={set("blunder_shield")} /> {t("puzzle.shield")}: {t("settings.shieldHint")}</label>
        <button className="btn primary" onClick={save}>{t("common.save")}</button>
      </div>
      {msg && <div className={`msg ${msg.kind}`}>{msg.text}</div>}
      <div className="card stack">
        <h3>{t("settings.password")}</h3>
        <input type="password" placeholder={t("settings.currentPassword")} value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} autoComplete="current-password" />
        <input type="password" placeholder={t("settings.newPassword")} minLength={8} value={pw.password} onChange={(e) => setPw({ ...pw, password: e.target.value })} autoComplete="new-password" />
        <button className="btn" onClick={changePw} disabled={pw.password.length < 8}>{t("settings.changePassword")}</button>
      </div>
      <div className="card">
        <p className="small">{t("settings.llmUsage", { c: (user.llm_month_cost || 0).toFixed(3), l: user.monthly_limit_usd == null ? "∞" : `$${user.monthly_limit_usd}` })}</p>
        <p className="muted small">{t("settings.install")}</p>
      </div>
      <button className="btn danger" onClick={logout}>{t("settings.logout")}</button>
    </div>
  );
}
