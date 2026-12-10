import { NavLink, Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { useAuth } from "./auth";
import Admin from "./pages/Admin";
import Analysis from "./pages/Analysis";
import Login from "./pages/Login";
import Progress from "./pages/Progress";
import Sessions from "./pages/Sessions";
import Team from "./pages/Team";

export function Logo() {
  return (
    <svg viewBox="0 0 100 100" aria-hidden="true">
      <circle cx="50" cy="50" r="46" fill="#e8702a" />
      <path d="M4 50h92M50 4v92M18 18c20 18 20 46 0 64M82 18c-20 18-20 46 0 64" stroke="#1b2a41" strokeWidth="5" fill="none" />
    </svg>
  );
}

const ROLES = { joueur: "Joueur", entraineur: "Entraîneur", admin: "Administrateur" };

function Layout({ children }) {
  const { user, logout } = useAuth();
  const nav = useNavigate();
  const coach = user.role === "entraineur" || user.role === "admin";
  return (
    <>
      <header className="topbar">
        <NavLink to="/" className="brand"><Logo />Wemby</NavLink>
        <nav className="nav">
          <NavLink to="/" end>Mes séances</NavLink>
          <NavLink to="/progression">Progression</NavLink>
          {coach && <NavLink to="/equipe">Équipe</NavLink>}
          {user.role === "admin" && <NavLink to="/admin">Administration</NavLink>}
        </nav>
        <div className="userbox">
          <span>{user.name} · {ROLES[user.role]}</span>
          <button className="btn ghost sm" onClick={() => { logout(); nav("/connexion"); }}>Déconnexion</button>
        </div>
      </header>
      <main className="page">{children}</main>
    </>
  );
}

export default function App() {
  const { user, loading } = useAuth();
  if (loading) return <div className="empty">Chargement…</div>;
  if (!user) {
    return (
      <Routes>
        <Route path="/connexion" element={<Login />} />
        <Route path="*" element={<Navigate to="/connexion" replace />} />
      </Routes>
    );
  }
  return (
    <Layout>
      <Routes>
        <Route path="/" element={<Sessions />} />
        <Route path="/joueurs/:playerId/seances" element={<Sessions />} />
        <Route path="/seances/:id" element={<Analysis />} />
        <Route path="/progression" element={<Progress />} />
        <Route path="/joueurs/:playerId" element={<Progress />} />
        <Route path="/equipe" element={<Team />} />
        <Route path="/admin" element={<Admin />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  );
}
