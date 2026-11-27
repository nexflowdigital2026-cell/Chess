import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { api } from "../lib/api.js";

export default function Login({ onLogin }) {
  const { t, i18n } = useTranslation();
  const [mode, setMode] = useState("login");
  const [form, setForm] = useState({ email: "", password: "", name: "", invite: "" });
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.get("/auth/status").then((s) => { if (s.needs_setup) setMode("setup"); }).catch(() => {});
    const inv = new URLSearchParams(window.location.search).get("invite");
    if (inv) { setMode("register"); setForm((f) => ({ ...f, invite: inv })); }
  }, []);

  const submit = async (e) => {
    e.preventDefault();
    setErr(null);
    setBusy(true);
    try {
      const path = mode === "login" ? "/auth/login" : mode === "setup" ? "/auth/setup" : "/auth/register";
      const u = await api.post(path, { ...form, lang: i18n.language });
      onLogin(u);
    } catch (e2) {
      setErr(t(`errors.${e2.detail}`, { defaultValue: e2.detail || t("errors.generic") }));
    } finally {
      setBusy(false);
    }
  };

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  return (
    <div className="login">
      <div className="card login-card">
        <h1>♞ Chess Coach</h1>
        <p className="muted">{t(`login.${mode}Intro`)}</p>
        <form onSubmit={submit} className="stack">
          {mode !== "login" && <input placeholder={t("login.name")} value={form.name} onChange={set("name")} autoComplete="name" />}
          <input type="email" required placeholder="Email" value={form.email} onChange={set("email")} autoComplete="email" />
          <input type="password" required minLength={8} placeholder={t("login.password")} value={form.password}
            onChange={set("password")} autoComplete={mode === "login" ? "current-password" : "new-password"} />
          {mode === "register" && <input required placeholder={t("login.invite")} value={form.invite} onChange={set("invite")} />}
          {err && <div className="msg warn">{err}</div>}
          <button className="btn primary" disabled={busy}>{t(`login.${mode}Button`)}</button>
        </form>
        {mode !== "setup" && (
          <button className="link" onClick={() => setMode(mode === "login" ? "register" : "login")}>
            {mode === "login" ? t("login.haveInvite") : t("login.haveAccount")}
          </button>
        )}
        <div className="row gap center lang-switch">
          <button className={`link ${i18n.language === "el" ? "active" : ""}`} onClick={() => i18n.changeLanguage("el")}>Ελληνικά</button>
          <button className={`link ${i18n.language === "en" ? "active" : ""}`} onClick={() => i18n.changeLanguage("en")}>English</button>
        </div>
      </div>
    </div>
  );
}
