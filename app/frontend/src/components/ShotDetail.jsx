import { useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api";
import { PHASE_COLORS, TIRS, fmtDate, fmtTime, pct, scoreClass } from "../util";

export function Timeline({ duration, shots, selected, time, onSeek }) {
  if (!duration) return null;
  const x = (t) => `${Math.max(0, Math.min(100, (t / duration) * 100))}%`;
  const sel = shots.find((s) => s.id === selected);
  return (
    <div>
      <div className="timeline" onClick={(e) => {
        const r = e.currentTarget.getBoundingClientRect();
        onSeek(((e.clientX - r.left) / r.width) * duration);
      }}>
        {shots.filter((s) => s.id !== selected).map((s) => (
          <div key={s.id} className="seg dim" style={{ left: x(s.debut), width: `calc(${x(s.fin)} - ${x(s.debut)})`, background: "#7a8496" }} />
        ))}
        {sel?.phases.map((p) => (
          <div key={p.phase} className="seg" title={p.phase}
            style={{ left: x(p.debut), width: `max(3px, calc(${x(p.fin)} - ${x(p.debut)}))`, background: PHASE_COLORS[p.phase] }} />
        ))}
        <div className="cursor" style={{ left: x(time) }} />
      </div>
      <div className="legend">
        {Object.entries(PHASE_COLORS).map(([k, c]) => <span key={k} style={{ "--c": c }}>{k}</span>)}
        <span style={{ "--c": "#7a8496" }}>Autres tirs</span>
      </div>
    </div>
  );
}

const CURVES = {
  coude: { label: "Coude", unit: "°" },
  genou: { label: "Genou", unit: "°" },
  poignet: { label: "Hauteur du poignet", unit: " troncs" },
};

function Comparison({ shot }) {
  const [curve, setCurve] = useState("coude");
  const ref = shot.comparaison?.reference?.[curve];
  const mine = shot.courbes?.[curve];
  if (!mine) return null;
  const data = mine.map((v, i) => ({ pct: Math.round((i / (mine.length - 1)) * 100), joueur: v, reference: ref?.[i] }));
  const dist = shot.comparaison?.distance?.[curve];
  return (
    <div className="panel">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
        <h3 style={{ margin: 0 }}>Comparaison au geste de référence</h3>
        <div className="tabs" style={{ margin: 0, border: "none" }}>
          {Object.entries(CURVES).map(([k, c]) => (
            <button key={k} className={curve === k ? "active" : ""} onClick={() => setCurve(k)}>{c.label}</button>
          ))}
        </div>
      </div>
      <div style={{ height: 220, marginTop: 8 }}>
        <ResponsiveContainer>
          <LineChart data={data} margin={{ top: 8, right: 12, bottom: 4, left: -8 }}>
            <CartesianGrid stroke="#eef0f4" />
            <XAxis dataKey="pct" unit=" %" tick={{ fontSize: 11 }} />
            <YAxis tick={{ fontSize: 11 }} domain={["auto", "auto"]} />
            <Tooltip formatter={(v) => (typeof v === "number" ? `${v.toFixed(1)}${CURVES[curve].unit}` : v)} labelFormatter={(l) => `${l} % du geste`} />
            <Legend wrapperStyle={{ fontSize: 12 }} />
            <Line type="monotone" dataKey="joueur" name="Ton tir" stroke="#e8702a" strokeWidth={2.5} dot={false} />
            {ref && <Line type="monotone" dataKey="reference" name="Référence (tirs NBA)" stroke="#1b2a41" strokeDasharray="5 4" strokeWidth={2} dot={false} />}
          </LineChart>
        </ResponsiveContainer>
      </div>
      <div className="small muted">
        {ref ? <>Écart à la référence après alignement temporel (DTW) : <strong>{dist?.toFixed(2)}</strong>. Plus il est faible, plus ton geste est proche.</>
          : "Pas de référence disponible pour ce geste."}
      </div>
    </div>
  );
}

function FeedbackForm({ shot, referentiel, onSaved }) {
  const last = shot.validations?.[shot.validations.length - 1];
  const detected = shot.erreurs.filter((e) => e.detectee).map((e) => e.label);
  const [geste, setGeste] = useState(last?.geste || shot.geste);
  const [erreurs, setErreurs] = useState(last?.erreurs || detected);
  const [resultat, setResultat] = useState(last?.resultat || "");
  const [commentaire, setCommentaire] = useState("");
  const [msg, setMsg] = useState(null);
  const toggle = (e) => setErreurs(erreurs.includes(e) ? erreurs.filter((x) => x !== e) : [...erreurs, e]);

  const save = async () => {
    setMsg(null);
    try {
      await api.post(`/api/shots/${shot.id}/feedback`, { geste, erreurs: TIRS.includes(geste) ? erreurs : [], resultat: resultat || null, commentaire: commentaire || null });
      setMsg({ ok: true, text: "Validation enregistrée. Elle servira au prochain réentraînement." });
      setCommentaire("");
      onSaved();
    } catch (e) {
      setMsg({ ok: false, text: e.message });
    }
  };

  return (
    <div className="panel">
      <h3>Valider ou corriger ce diagnostic</h3>
      <div className="field">
        <label>Geste</label>
        <select value={geste} onChange={(e) => setGeste(e.target.value)}>
          {referentiel.gestes.map((g) => <option key={g}>{g}</option>)}
        </select>
      </div>
      {TIRS.includes(geste) && (
        <div className="field">
          <label>Erreurs réellement présentes</label>
          {referentiel.erreurs.map((e) => (
            <label key={e} className="check"><input type="checkbox" checked={erreurs.includes(e)} onChange={() => toggle(e)} />{e}</label>
          ))}
        </div>
      )}
      <div className="field">
        <label>Résultat du tir</label>
        <select value={resultat} onChange={(e) => setResultat(e.target.value)}>
          <option value="">Non renseigné</option>
          <option>Réussi</option><option>Raté</option><option>Non visible</option>
        </select>
      </div>
      <div className="field"><label>Commentaire</label><textarea rows={2} value={commentaire} onChange={(e) => setCommentaire(e.target.value)} /></div>
      {msg && <div className={`alert ${msg.ok ? "info" : "error"}`}>{msg.text}</div>}
      <button className="btn primary" onClick={save}>Enregistrer la validation</button>
      {shot.validations?.length > 0 && (
        <div style={{ marginTop: 16 }}>
          <h3>Historique</h3>
          {shot.validations.map((v) => (
            <div key={v.id} className="small" style={{ marginBottom: 6 }}>
              <strong>{v.auteur}</strong> <span className="muted">({fmtDate(v.date, true)})</span> : {v.geste}
              {v.erreurs.length ? `, ${v.erreurs.join(", ")}` : ", aucune erreur"}{v.resultat ? `, ${v.resultat.toLowerCase()}` : ""}
              {v.commentaire && <div className="muted">« {v.commentaire} »</div>}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default function ShotDetail({ shot, referentiel, onSeek, onSaved, canValidate }) {
  const isShot = TIRS.includes(shot.geste);
  const detected = shot.erreurs.filter((e) => e.detectee);
  const fine = shot.erreurs.filter((e) => !e.detectee);
  return (
    <div className="grid">
      <div className="panel">
        <div style={{ display: "flex", gap: 16, alignItems: "center" }}>
          <div className={`score ${scoreClass(shot.note)}`}>{shot.note ?? "n.d."}</div>
          <div style={{ flex: 1 }}>
            <h2 style={{ margin: 0 }}>Tir {shot.index} · {shot.geste}</h2>
            <div className="small muted">
              {fmtTime(shot.debut)} à {fmtTime(shot.fin)} · bras {shot.cote === "droite" ? "droit" : "gauche"} ·
              confiance {pct(shot.geste_probabilites?.[shot.geste])} · {shot.version_modele}
            </div>
          </div>
          <button className="btn sm" onClick={() => onSeek(shot.debut, true)}>Revoir</button>
        </div>
        {shot.alertes?.length > 0 && <div className="alert warn small" style={{ marginTop: 12, marginBottom: 0 }}>{shot.alertes.join(" · ")} : diagnostic moins fiable.</div>}
        {!isShot && <p className="muted small">Ce geste n'est pas un tir analysable : pas de note ni de correction.</p>}
      </div>

      {isShot && (
        <div className="panel">
          <h3>{detected.length ? "Corrections prioritaires" : "Aucune erreur détectée"}</h3>
          {detected.map((e) => (
            <div key={e.label} className="error-item">
              <div className="row">
                <strong>{e.label}</strong>
                <span className="small muted">{pct(e.probabilite)}</span>
              </div>
              <div className="small">{e.correction}</div>
              <button className="btn sm" style={{ marginTop: 6 }} onClick={() => onSeek(e.instant)}>Voir la phase « {e.phase} »</button>
            </div>
          ))}
          {fine.length > 0 && (
            <div className="small muted" style={{ marginTop: 8 }}>Non détecté : {fine.map((e) => e.label.toLowerCase()).join(", ")}.</div>
          )}
        </div>
      )}

      {isShot && (
        <div className="panel">
          <h3>Mesures clés</h3>
          <table>
            <tbody>
              {Object.entries(shot.angles_cles || {}).map(([k, v]) => (
                <tr key={k}><td>{k}</td><td style={{ textAlign: "right", fontWeight: 600 }}>{v ?? "–"}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {isShot && <Comparison shot={shot} />}
      {canValidate && referentiel && <FeedbackForm key={shot.id} shot={shot} referentiel={referentiel} onSaved={onSaved} />}
      {!canValidate && shot.validations?.length > 0 && (
        <div className="panel small">
          <h3>Validé par {shot.validations[shot.validations.length - 1].auteur}</h3>
          {shot.validations[shot.validations.length - 1].commentaire || "Sans commentaire."}
        </div>
      )}
    </div>
  );
}
