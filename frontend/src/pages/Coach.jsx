import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api } from "../lib/api.js";
import { useAuth } from "../App.jsx";

// Απλή απόδοση: παράγραφοι, λίστες και **έντονα**
function Rich({ text }) {
  return text.split(/\n{2,}/).map((para, i) => {
    const lines = para.split("\n");
    const isList = lines.every((l) => /^\s*([-*]|\d+\.)\s/.test(l));
    const fmt = (s) => s.split(/(\*\*[^*]+\*\*)/).map((part, j) => part.startsWith("**") ? <b key={j}>{part.slice(2, -2)}</b> : part);
    if (isList) return <ul key={i}>{lines.map((l, j) => <li key={j}>{fmt(l.replace(/^\s*([-*]|\d+\.)\s/, ""))}</li>)}</ul>;
    return <p key={i}>{lines.map((l, j) => <span key={j}>{fmt(l.replace(/^#+\s*/, ""))}{j < lines.length - 1 ? <br /> : null}</span>)}</p>;
  });
}

export default function Coach() {
  const { t } = useTranslation();
  const { user } = useAuth();
  const [params] = useSearchParams();
  const [convs, setConvs] = useState([]);
  const [cid, setCid] = useState(null);
  const [msgs, setMsgs] = useState([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const gameId = params.get("game");
  const fen = params.get("fen");
  const endRef = useRef(null);

  const loadConvs = () => api.get("/coach/conversations").then((c) => {
    setConvs(c);
    return c;
  });
  useEffect(() => {
    loadConvs().then((c) => {
      if (gameId || !c.length) setCid(null);
      else setCid(c[0].id);
    });
  }, []);
  useEffect(() => {
    if (cid) api.get(`/coach/conversations/${cid}/messages`).then(setMsgs);
    else setMsgs([]);
  }, [cid]);
  useEffect(() => { endRef.current && endRef.current.scrollIntoView({ behavior: "smooth" }); }, [msgs.length, busy]);

  const send = async (q) => {
    const body = (q || text).trim();
    if (!body) return;
    setErr(null);
    setBusy(true);
    let id = cid;
    try {
      if (!id) {
        id = (await api.post("/coach/conversations")).id;
        setCid(id);
      }
      setMsgs((m) => m.concat({ id: `tmp${Date.now()}`, role: "user", text: body }));
      setText("");
      const r = await api.post(`/coach/conversations/${id}/messages`, {
        text: body, game_id: gameId ? Number(gameId) : null, fen: fen || null,
      });
      setMsgs((m) => m.concat({ id: `a${Date.now()}`, role: "assistant", text: r.text }));
      loadConvs();
    } catch (e) {
      setErr(t(`errors.${e.detail}`, { defaultValue: e.detail }));
    } finally {
      setBusy(false);
    }
  };

  const suggestions = gameId
    ? [t("coach.sGame"), t("coach.sPosition")]
    : [t("coach.sWeak"), t("coach.sOpenings"), t("coach.sPlan"), t("coach.sBlunders")];

  if (!user.llm_available) return <div className="msg warn">{t("errors.llm_unavailable")}</div>;
  return (
    <div className="coach">
      <div className="row between">
        <select value={cid || ""} onChange={(e) => setCid(e.target.value ? Number(e.target.value) : null)}>
          <option value="">+ {t("coach.new")}</option>
          {convs.map((c) => <option key={c.id} value={c.id}>{c.title || `#${c.id}`}</option>)}
        </select>
        {cid && <button className="link small" onClick={() => api.del(`/coach/conversations/${cid}`).then(() => { setCid(null); loadConvs(); })}>{t("common.delete")}</button>}
      </div>
      {gameId && <div className="msg info small">{t("coach.context")} <Link to={`/games/${gameId}`}>#{gameId}</Link></div>}
      <div className="chat">
        {msgs.length === 0 && (
          <div className="stack">
            <p className="muted">{t("coach.intro")}</p>
            <div className="row gap wrap">{suggestions.map((s) => <button key={s} className="chip" onClick={() => send(s)}>{s}</button>)}</div>
          </div>
        )}
        {msgs.map((m) => (
          <div key={m.id} className={`bubble ${m.role}`}>{m.role === "assistant" ? <Rich text={m.text} /> : m.text}</div>
        ))}
        {busy && <div className="bubble assistant typing">{t("coach.thinking")}</div>}
        {err && <div className="msg warn">{err}</div>}
        <div ref={endRef} />
      </div>
      <form className="composer" onSubmit={(e) => { e.preventDefault(); send(); }}>
        <textarea rows={2} value={text} placeholder={t("coach.placeholder")} onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} />
        <button className="btn primary" disabled={busy || !text.trim()}>➤</button>
      </form>
      <p className="muted small">{t("coach.cost", { c: (user.llm_month_cost || 0).toFixed(2), l: user.monthly_limit_usd == null ? "∞" : user.monthly_limit_usd })}</p>
    </div>
  );
}
