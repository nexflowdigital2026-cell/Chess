import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api } from "../lib/api.js";
import { useAuth } from "../App.jsx";
import GameRow from "../components/GameRow.jsx";

export default function Games() {
  const { t } = useTranslation();
  const { user } = useAuth();
  const navigate = useNavigate();
  const [filters, setFilters] = useState({ result: "", color: "", time_class: "", q: "" });
  const [data, setData] = useState({ items: [], total: 0 });
  const [offset, setOffset] = useState(0);
  const [importText, setImportText] = useState("");
  const [showImport, setShowImport] = useState(false);
  const [msg, setMsg] = useState(null);

  const load = (off = 0) => {
    const p = new URLSearchParams({ offset: off, limit: 30 });
    Object.entries(filters).forEach(([k, v]) => v && p.set(k, v));
    api.get(`/games?${p}`).then((d) => {
      setData((prev) => (off ? { items: prev.items.concat(d.items), total: d.total } : d));
      setOffset(off);
    });
  };
  useEffect(() => { load(0); }, [JSON.stringify(filters)]);

  const doImport = async () => {
    setMsg(null);
    try {
      const r = await api.post("/games/import", { text: importText });
      setImportText("");
      setShowImport(false);
      if (r.game_ids.length === 1) navigate(`/games/${r.game_ids[0]}`);
      else { setMsg(t("games.imported", { n: r.game_ids.length })); load(0); }
    } catch (e) {
      setMsg(t(`errors.${e.detail}`, { defaultValue: e.detail }));
    }
  };

  const sync = async (source) => {
    try {
      await api.post("/games/sync", { source });
      setMsg(t("games.syncStarted"));
    } catch (e) {
      setMsg(t(`errors.${e.detail}`, { defaultValue: e.detail }));
    }
  };

  const set = (k) => (e) => setFilters({ ...filters, [k]: e.target.value });
  return (
    <div className="stack">
      <div className="row between">
        <h2>{t("nav.games")}</h2>
        <div className="row gap">
          {user.chesscom_username && <button className="btn small" onClick={() => sync("chesscom")}>Chess.com ⟳</button>}
          {user.lichess_username && <button className="btn small" onClick={() => sync("lichess")}>Lichess ⟳</button>}
          <button className="btn small primary" onClick={() => setShowImport(!showImport)}>{t("games.import")}</button>
        </div>
      </div>
      {showImport && (
        <div className="card stack">
          <textarea rows={6} placeholder={t("games.importHint")} value={importText} onChange={(e) => setImportText(e.target.value)} />
          <button className="btn primary" onClick={doImport} disabled={!importText.trim()}>{t("games.importButton")}</button>
        </div>
      )}
      {msg && <div className="msg info">{msg}</div>}
      <div className="filters">
        <input placeholder={t("games.search")} value={filters.q} onChange={set("q")} />
        <select value={filters.result} onChange={set("result")}>
          <option value="">{t("games.allResults")}</option>
          {["win", "loss", "draw"].map((r) => <option key={r} value={r}>{t(`result.${r}`)}</option>)}
        </select>
        <select value={filters.color} onChange={set("color")}>
          <option value="">{t("games.allColors")}</option>
          <option value="white">{t("color.white")}</option>
          <option value="black">{t("color.black")}</option>
        </select>
        <select value={filters.time_class} onChange={set("time_class")}>
          <option value="">{t("games.allTc")}</option>
          {["bullet", "blitz", "rapid", "classical", "daily"].map((c) => <option key={c} value={c}>{t(`tc.${c}`)}</option>)}
        </select>
      </div>
      <p className="muted small">{t("games.total", { n: data.total })} · <button className="link small" onClick={() => api.post("/games/analyze-all").then((r) => setMsg(t("games.queued", { n: r.queued })))}>{t("games.analyzeAll")}</button></p>
      <div className="list">{data.items.map((g) => <GameRow key={g.id} g={g} />)}</div>
      {data.items.length < data.total && <button className="btn" onClick={() => load(offset + 30)}>{t("common.more")}</button>}
    </div>
  );
}
