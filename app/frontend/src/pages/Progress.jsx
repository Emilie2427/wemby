import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api";
import { useAuth } from "../auth";
import { fmtDate, pct } from "../util";

function Kpi({ label, value, sub }) {
  return (
    <div className="panel kpi">
      <span className="label">{label}</span>
      <span className="value">{value ?? "–"}</span>
      {sub && <span className="sub">{sub}</span>}
    </div>
  );
}

export default function Progress() {
  const { playerId } = useParams();
  const { user } = useAuth();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    setData(null);
    api.get(`/api/stats/player${playerId ? `?player_id=${playerId}` : ""}`).then(setData).catch((e) => setError(e.message));
  }, [playerId]);

  if (error) return <div className="alert error">{error}</div>;
  if (!data) return <div className="empty">Chargement…</div>;
  const own = !playerId || Number(playerId) === user.id;
  const sessions = data.seances.filter((s) => s.nb_tirs > 0).map((s) => ({ ...s, jour: fmtDate(s.date) }));
  const evo = data.evolution;

  return (
    <>
      <div className="page-head">
        <div>
          <h1>{own ? "Ma progression" : `Progression de ${data.joueur.nom}`}</h1>
          <div className="muted">Évolution de la note et des mesures clés, séance après séance.</div>
        </div>
        {!own && <Link className="btn" to={`/joueurs/${playerId}/seances`}>Voir ses séances</Link>}
      </div>
      <div className="grid grid-4" style={{ marginBottom: 16 }}>
        <Kpi label="Séances analysées" value={data.nb_seances} />
        <Kpi label="Tirs analysés" value={data.nb_tirs} />
        <Kpi label="Note moyenne" value={data.note_moyenne !== null ? `${data.note_moyenne}/100` : null}
          sub={data.derniere_note !== null ? `Dernière séance : ${data.derniere_note}/100` : null} />
        <Kpi label="Évolution" value={evo !== null ? `${evo > 0 ? "+" : ""}${evo} pts` : null} sub="Entre la première et la dernière séance" />
      </div>
      {!sessions.length ? (
        <div className="panel empty">Pas encore de tir analysé. Importe une vidéo depuis « Mes séances ».</div>
      ) : (
        <div className="grid grid-2">
          <div className="panel">
            <h2>Note moyenne par séance</h2>
            <div style={{ height: 260 }}>
              <ResponsiveContainer>
                <LineChart data={sessions} margin={{ top: 8, right: 16, bottom: 4, left: -12 }}>
                  <CartesianGrid stroke="#eef0f4" />
                  <XAxis dataKey="jour" tick={{ fontSize: 11 }} />
                  <YAxis domain={[0, 100]} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Line type="monotone" dataKey="note_moyenne" name="Note /100" stroke="#e8702a" strokeWidth={2.5} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>
          <div className="panel">
            <h2>Angles clés par séance</h2>
            <div style={{ height: 260 }}>
              <ResponsiveContainer>
                <LineChart data={sessions} margin={{ top: 8, right: 16, bottom: 4, left: -12 }}>
                  <CartesianGrid stroke="#eef0f4" />
                  <XAxis dataKey="jour" tick={{ fontSize: 11 }} />
                  <YAxis tick={{ fontSize: 11 }} unit="°" domain={["auto", "auto"]} />
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Line type="monotone" dataKey="coude_lacher" name="Coude au lâcher" stroke="#1b2a41" strokeWidth={2} />
                  <Line type="monotone" dataKey="genou_min_montee" name="Flexion des genoux" stroke="#3b7dd8" strokeWidth={2} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </div>
          <div className="panel">
            <h2>Erreurs les plus fréquentes</h2>
            {!data.erreurs_frequentes.length ? <div className="empty">Aucune erreur détectée.</div> : (
              <div style={{ height: 260 }}>
                <ResponsiveContainer>
                  <BarChart data={data.erreurs_frequentes.map((e) => ({ ...e, part100: Math.round(e.part * 100) }))} layout="vertical"
                    margin={{ top: 4, right: 24, bottom: 4, left: 8 }}>
                    <CartesianGrid stroke="#eef0f4" horizontal={false} />
                    <XAxis type="number" unit=" %" tick={{ fontSize: 11 }} />
                    <YAxis type="category" dataKey="erreur" width={170} tick={{ fontSize: 12 }} />
                    <Tooltip formatter={(v) => `${v} % des tirs`} />
                    <Bar dataKey="part100" name="Part des tirs" fill="#c0392b" radius={[0, 4, 4, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>
          <div className="panel">
            <h2>Détail des séances</h2>
            <table>
              <thead><tr><th>Séance</th><th>Tirs</th><th>Note</th><th>Erreur principale</th></tr></thead>
              <tbody>
                {[...sessions].reverse().map((s) => {
                  const top = Object.entries(s.erreurs).sort((a, b) => b[1] - a[1])[0];
                  return (
                    <tr key={s.video_id}>
                      <td><Link to={`/seances/${s.video_id}`}>{s.titre}</Link><div className="small muted">{s.jour}</div></td>
                      <td>{s.nb_tirs}</td>
                      <td>{s.note_moyenne ?? "–"}</td>
                      <td className="small">{top ? `${top[0]} (${pct(top[1] / s.nb_tirs)})` : "aucune"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  );
}
