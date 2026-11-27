import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { NavLink, Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api } from "./lib/api.js";
import Login from "./pages/Login.jsx";
import Home from "./pages/Home.jsx";
import Games from "./pages/Games.jsx";
import GameView from "./pages/GameView.jsx";
import Train from "./pages/Train.jsx";
import Openings from "./pages/Openings.jsx";
import OpeningView from "./pages/OpeningView.jsx";
import Puzzles from "./pages/Puzzles.jsx";
import Woodpecker from "./pages/Woodpecker.jsx";
import BlunderTraining from "./pages/BlunderTraining.jsx";
import Sparring from "./pages/Sparring.jsx";
import Conversion from "./pages/Conversion.jsx";
import PlayFrom from "./pages/PlayFrom.jsx";
import Report from "./pages/Report.jsx";
import Coach from "./pages/Coach.jsx";
import Brain from "./pages/Brain.jsx";
import Scan from "./pages/Scan.jsx";
import Settings from "./pages/Settings.jsx";
import Admin from "./pages/Admin.jsx";

const AuthCtx = createContext(null);
export const useAuth = () => useContext(AuthCtx);

function Icon({ name }) {
  const paths = {
    home: "M3 11l9-8 9 8v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z",
    train: "M4 19h16M6 16l2-9h8l2 9M9 7a3 3 0 1 1 6 0",
    coach: "M4 5h16v11H8l-4 4z",
    games: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",
    brain: "M9 4a3 3 0 0 0-3 3 3 3 0 0 0-2 5 3 3 0 0 0 2 5 3 3 0 0 0 6 1V5a3 3 0 0 0-3-1zM15 4a3 3 0 0 1 3 3 3 3 0 0 1 2 5 3 3 0 0 1-2 5 3 3 0 0 1-6 1",
  };
  return (
    <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={paths[name]} />
    </svg>
  );
}

function Layout({ children }) {
  const { t } = useTranslation();
  const { user } = useAuth();
  const tabs = [["/", "home", "nav.home"], ["/train", "train", "nav.train"], ["/coach", "coach", "nav.coach"],
    ["/games", "games", "nav.games"], ["/brain", "brain", "nav.brain"]];
  return (
    <div className="app">
      <header className="topbar">
        <NavLink to="/" className="brand">♞ Chess Coach</NavLink>
        <div className="row gap">
          {user.is_admin ? <NavLink to="/admin" className="top-link">{t("nav.admin")}</NavLink> : null}
          <NavLink to="/settings" className="top-link" aria-label={t("nav.settings")}>⚙</NavLink>
        </div>
      </header>
      <main className="content">{children}</main>
      <nav className="tabbar">
        {tabs.map(([to, icon, label]) => (
          <NavLink key={to} to={to} end={to === "/"} className={({ isActive }) => `tab ${isActive ? "active" : ""}`}>
            <Icon name={icon} />
            <span>{t(label)}</span>
          </NavLink>
        ))}
      </nav>
    </div>
  );
}

export default function App() {
  const { i18n } = useTranslation();
  const [user, setUser] = useState(undefined);
  const navigate = useNavigate();

  const refresh = useCallback(async () => {
    try {
      const me = await api.get("/me");
      setUser(me);
      if (me.lang && me.lang !== i18n.language) i18n.changeLanguage(me.lang);
    } catch {
      setUser(null);
    }
  }, [i18n]);

  useEffect(() => { refresh(); }, [refresh]);
  useEffect(() => {
    const h = () => setUser(null);
    window.addEventListener("auth-expired", h);
    return () => window.removeEventListener("auth-expired", h);
  }, []);

  const logout = async () => {
    try { await api.post("/auth/logout"); } catch { /* ignore */ }
    setUser(null);
    navigate("/");
  };

  if (user === undefined) return <div className="splash">♞</div>;
  if (user === null) return <Login onLogin={(u) => { setUser(u); if (u.lang) i18n.changeLanguage(u.lang); }} />;

  return (
    <AuthCtx.Provider value={{ user, setUser, refresh, logout }}>
      <Layout>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/games" element={<Games />} />
          <Route path="/games/:id" element={<GameView />} />
          <Route path="/train" element={<Train />} />
          <Route path="/train/openings" element={<Openings />} />
          <Route path="/train/openings/:id" element={<OpeningView />} />
          <Route path="/train/puzzles" element={<Puzzles />} />
          <Route path="/train/woodpecker" element={<Woodpecker />} />
          <Route path="/train/blunders" element={<BlunderTraining />} />
          <Route path="/train/sparring" element={<Sparring />} />
          <Route path="/train/conversion" element={<Conversion />} />
          <Route path="/train/scan" element={<Scan />} />
          <Route path="/play" element={<PlayFrom />} />
          <Route path="/report" element={<Report />} />
          <Route path="/coach" element={<Coach />} />
          <Route path="/brain" element={<Brain />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="/admin" element={user.is_admin ? <Admin /> : <Navigate to="/" />} />
          <Route path="*" element={<Navigate to="/" />} />
        </Routes>
      </Layout>
    </AuthCtx.Provider>
  );
}
