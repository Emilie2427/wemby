import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api";
import { useAuth } from "../auth";
import { pct } from "../util";

export default function Admin() {
  const { user } = useAuth();
  const [d, setD] = useState(null);
  const [error, setError] = useState(null);
  const [msg, setMsg] = useState(null);

  const load = () => api.get("/api/stats/admin").then(setD).catch((e) => setError(e.message));
  useEffect(() => { load(); const t = setInterval(load, 15000); return () => clearInterval(t); }, []);

  if (user.role !== "admin") return <div className="alert info">Page réservée à l'administrateur.</div>;
  if (error) return <div className="alert error">{error}</div>;
  if (!d) return <div className="empty">Chargement…</div>;

  const reload = async () => {
    const r = await api.post("/api/models/reload");
    setMsg(`Modèle actif : ${r.version}`);
    load();
  };
  const total = Object.values(d.seances).reduce((a, b) => a + b, 0);
  const ag = d.accord_validations;
  const gestes = Object.entries(d.tirs_par_geste).map(([geste, n]) => ({ geste, n }));

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Administration</h1>
          <div className="muted">Usage de l'application, performance des modèles en production, dérive des données.</div>
        </div>
        <button className="btn" onClick={reload}>Recharger le modèle</button>
      </div>
      {msg && <div className="alert info">{msg}</div>}
      <div className="grid grid-4" style={{ marginBottom: 16 }}>
        <div className="panel kpi"><span className="label">Utilisateurs</span><span className="value">{d.utilisateurs}</span></div>
        <div className="panel kpi"><span className="label">Séances</span><span className="value">{total}</span>
          <span className="sub">{d.seances.en_attente || 0} en attente · {d.seances.echec || 0} en échec</span></div>
        <div className="panel kpi"><span className="label">Temps de traitement</span><span className="value">{d.temps_traitement.moyen ?? "–"} s</span>
          <span className="sub">95e centile : {d.temps_traitement.p95 ?? "–"} s</span></div>
        <div className="panel kpi"><span className="label">Modèle actif</span><span className="value" style={{ fontSize: 16 }}>{d.modele_actif}</span>
          <span className="sub">Accord avec les entraîneurs : {pct(ag.accord_geste)}</span></div>
      </div>
      <div className="grid grid-2">
        <div className="panel">
          <h2>Séances importées (30 derniers jours)</h2>
          <div style={{ height: 240 }}>
            <ResponsiveContainer>
              <BarChart data={d.seances_par_jour} margin={{ top: 8, right: 8, bottom: 4, left: -16 }}>
                <CartesianGrid stroke="#eef0f4" vertical={false} />
                <XAxis dataKey="jour" tick={{ fontSize: 11 }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="nombre" name="Séances" fill="#1b2a41" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
        <div className="panel">
          <h2>Tirs détectés par geste</h2>
          <div style={{ height: 240 }}>
            <ResponsiveContainer>
              <BarChart data={gestes} margin={{ top: 8, right: 8, bottom: 4, left: -16 }}>
                <CartesianGrid stroke="#eef0f4" vertical={false} />
                <XAxis dataKey="geste" tick={{ fontSize: 11 }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="n" name="Tirs" fill="#e8702a" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
        <div className="panel">
          <h2>Diagnostic face aux validations</h2>
          {!ag.nb_validations ? <div className="empty">Aucune validation d'entraîneur pour l'instant.</div> : (
            <>
              <p className="small muted">{ag.nb_validations} tir(s) validé(s). Geste correctement reconnu : <strong>{pct(ag.accord_geste)}</strong>.</p>
              <table>
                <thead><tr><th>Erreur</th><th>Précision</th><th>Rappel</th><th>Cas réels</th></tr></thead>
                <tbody>
                  {Object.entries(ag.par_erreur).map(([e, m]) => (
                    <tr key={e}><td>{e}</td><td>{pct(m.precision)}</td><td>{pct(m.rappel)}</td><td>{m.positifs}</td></tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </div>
        <div className="panel">
          <h2>Dérive des données</h2>
          {!d.derive.disponible ? <div className="empty">{d.derive.raison}</div> : (
            <>
              <p className="small muted">{d.derive.nb_tirs} tirs sur {d.derive.periode_jours} jours, comparés aux données d'entraînement. Alerte au-delà d'un score z de 3.</p>
              <table>
                <thead><tr><th>Mesure</th><th>Référence</th><th>Récent</th><th>Score z</th></tr></thead>
                <tbody>
                  {d.derive.mesures.map((m) => (
                    <tr key={m.mesure}>
                      <td className="small">{m.mesure}</td><td>{m.moyenne_reference}</td><td>{m.moyenne_recente}</td>
                      <td><span className={`badge ${m.alerte ? "bad" : "good"}`}>{m.score_z}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </div>
      </div>
    </>
  );
}
