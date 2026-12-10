import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { scoreClass } from "../util";

export default function Team() {
  const { user, refresh } = useAuth();
  const nav = useNavigate();
  const [data, setData] = useState(null);
  const [name, setName] = useState("");
  const [error, setError] = useState(null);

  const load = () => api.get("/api/stats/team").then(setData).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  const create = async (e) => {
    e.preventDefault();
    try {
      await api.post("/api/teams", { name });
      await refresh();
      load();
    } catch (err) {
      setError(err.message);
    }
  };

  if (user.role === "joueur") return <div className="alert info">Cette page est réservée aux entraîneurs.</div>;
  if (error) return <div className="alert error">{error}</div>;
  if (!data) return <div className="empty">Chargement…</div>;

  if (!data.equipe) {
    return (
      <div className="panel" style={{ maxWidth: 480 }}>
        <h2>Créer ton équipe</h2>
        <p className="muted">Tes joueurs la rejoindront avec un code d'invitation.</p>
        <form onSubmit={create}>
          <div className="field"><label>Nom de l'équipe</label><input required value={name} onChange={(e) => setName(e.target.value)} /></div>
          <button className="btn primary">Créer l'équipe</button>
        </form>
      </div>
    );
  }

  const players = data.joueurs;
  return (
    <>
      <div className="page-head">
        <div>
          <h1>{data.equipe.nom}</h1>
          <div className="muted">{players.length} joueur(s) · {data.tirs_a_valider} tir(s) en attente de validation</div>
        </div>
        <div style={{ textAlign: "right" }}>
          <div className="small muted">Code d'invitation à transmettre aux joueurs</div>
          <span className="code-box">{data.equipe.code}</span>
        </div>
      </div>
      <div className="panel">
        {!players.length ? (
          <div className="empty">Aucun joueur pour l'instant. Donne-leur le code {data.equipe.code} : ils le saisissent à l'inscription.</div>
        ) : (
          <table>
            <thead><tr><th>Joueur</th><th>Séances</th><th>Tirs</th><th>Note moyenne</th><th>Évolution</th><th>Erreur principale</th></tr></thead>
            <tbody>
              {[...players].sort((a, b) => (b.note_moyenne ?? -1) - (a.note_moyenne ?? -1)).map((p) => (
                <tr key={p.joueur.id} className="clickable" onClick={() => nav(`/joueurs/${p.joueur.id}`)}>
                  <td><strong>{p.joueur.nom}</strong></td>
                  <td>{p.nb_seances}</td>
                  <td>{p.nb_tirs}</td>
                  <td>{p.note_moyenne !== null ? <span className={`badge ${scoreClass(p.note_moyenne)}`}>{p.note_moyenne}/100</span> : "–"}</td>
                  <td>{p.evolution !== null ? <span className={p.evolution >= 0 ? "badge good" : "badge bad"}>{p.evolution > 0 ? "+" : ""}{p.evolution}</span> : "–"}</td>
                  <td className="small">{p.erreur_principale || "–"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  );
}
