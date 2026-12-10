import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Logo } from "../App";
import { useAuth } from "../auth";

export default function Login() {
  const { login, register } = useAuth();
  const nav = useNavigate();
  const [mode, setMode] = useState("login");
  const [form, setForm] = useState({ email: "", password: "", name: "", role: "joueur", team_code: "" });
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      if (mode === "login") await login(form.email, form.password);
      else await register({ ...form, team_code: form.team_code || null });
      nav("/");
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="auth-wrap">
      <form className="auth-card" onSubmit={submit}>
        <div className="brand"><Logo />Wemby, coach de basket</div>
        <div className="tabs">
          <button type="button" className={mode === "login" ? "active" : ""} onClick={() => setMode("login")}>Connexion</button>
          <button type="button" className={mode === "register" ? "active" : ""} onClick={() => setMode("register")}>Créer un compte</button>
        </div>
        {error && <div className="alert error">{error}</div>}
        {mode === "register" && (
          <>
            <div className="field"><label>Nom</label><input required value={form.name} onChange={set("name")} /></div>
            <div className="field">
              <label>Je suis</label>
              <select value={form.role} onChange={set("role")}>
                <option value="joueur">Joueur</option>
                <option value="entraineur">Entraîneur</option>
              </select>
            </div>
            {form.role === "joueur" && (
              <div className="field">
                <label>Code d'équipe (facultatif)</label>
                <input value={form.team_code} onChange={set("team_code")} placeholder="Fourni par ton entraîneur" />
              </div>
            )}
          </>
        )}
        <div className="field"><label>Adresse e-mail</label><input type="email" required value={form.email} onChange={set("email")} /></div>
        <div className="field">
          <label>Mot de passe</label>
          <input type="password" required minLength={mode === "register" ? 6 : undefined} value={form.password} onChange={set("password")} />
        </div>
        <button className="btn primary" style={{ width: "100%" }} disabled={busy}>
          {busy ? "Un instant…" : mode === "login" ? "Se connecter" : "Créer mon compte"}
        </button>
      </form>
    </div>
  );
}
