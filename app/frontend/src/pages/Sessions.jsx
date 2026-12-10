import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, uploadVideos } from "../api";
import { useAuth } from "../auth";
import { STATUTS, fmtDate, scoreClass } from "../util";

function Upload({ onDone }) {
  const [over, setOver] = useState(false);
  const [progress, setProgress] = useState(null);
  const [error, setError] = useState(null);
  const input = useRef();

  const send = async (fileList) => {
    const files = [...fileList];
    if (!files.length) return;
    setError(null);
    setProgress(0);
    try {
      await uploadVideos(files, setProgress);
      onDone();
    } catch (e) {
      setError(e.message);
    } finally {
      setProgress(null);
    }
  };

  return (
    <div className="panel">
      <h2>Importer une vidéo</h2>
      <div
        className={`dropzone ${over ? "over" : ""}`}
        onClick={() => input.current.click()}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); send(e.dataTransfer.files); }}
      >
        <input ref={input} type="file" accept="video/*" multiple hidden onChange={(e) => send(e.target.files)} />
        <strong>Dépose une ou plusieurs vidéos ici</strong>
        <div className="muted small" style={{ marginTop: 6 }}>ou clique pour choisir un fichier (mp4, mov, webm…)</div>
      </div>
      {progress !== null && (
        <div style={{ marginTop: 12 }}>
          <div className="small muted">Envoi en cours… {Math.round(progress * 100)} %</div>
          <div className="progress"><div style={{ width: `${progress * 100}%` }} /></div>
        </div>
      )}
      {error && <div className="alert error" style={{ marginTop: 12 }}>{error}</div>}
      <div className="alert info small" style={{ marginTop: 14, marginBottom: 0 }}>
        Pour une analyse fiable : un seul joueur dans le champ, caméra fixe (posée ou tenue immobile),
        filmé de profil ou de trois quarts, corps entier visible de la tête aux pieds.
      </div>
    </div>
  );
}

export default function Sessions() {
  const { playerId } = useParams();
  const { user } = useAuth();
  const nav = useNavigate();
  const [videos, setVideos] = useState(null);
  const [error, setError] = useState(null);
  const own = !playerId || Number(playerId) === user.id;

  const load = useCallback(async () => {
    try {
      setVideos(await api.get(`/api/videos${playerId ? `?player_id=${playerId}` : ""}`));
    } catch (e) {
      setError(e.message);
    }
  }, [playerId]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!videos?.some((v) => v.statut === "en_attente" || v.statut === "en_cours")) return;
    const t = setInterval(load, 2500);
    return () => clearInterval(t);
  }, [videos, load]);

  const owner = videos?.[0]?.joueur?.nom;
  return (
    <>
      <div className="page-head">
        <div>
          <h1>{own ? "Mes séances" : `Séances de ${owner || "ce joueur"}`}</h1>
          <div className="muted">Chaque vidéo importée est analysée automatiquement : tirs détectés, note et corrections.</div>
        </div>
        {!own && <Link className="btn" to={`/joueurs/${playerId}`}>Voir sa progression</Link>}
      </div>
      {error && <div className="alert error">{error}</div>}
      <div className="grid" style={{ gridTemplateColumns: own ? "minmax(0,1fr) 360px" : "1fr" }}>
        <div className="panel">
          <h2>Historique</h2>
          {!videos ? <div className="empty">Chargement…</div> : !videos.length ? (
            <div className="empty">Aucune séance pour l'instant. Importe une première vidéo de tir.</div>
          ) : (
            <table>
              <thead><tr><th>Séance</th><th>Date</th><th>Statut</th><th>Tirs</th><th>Note moyenne</th></tr></thead>
              <tbody>
                {videos.map((v) => (
                  <tr key={v.id} className="clickable" onClick={() => nav(`/seances/${v.id}`)}>
                    <td>
                      <strong>{v.titre}</strong>
                      {v.source === "simulation" && <span className="badge" style={{ marginLeft: 8 }}>simulée</span>}
                    </td>
                    <td className="muted">{fmtDate(v.date, true)}</td>
                    <td>
                      <span className={`badge ${STATUTS[v.statut]?.cls}`}>{STATUTS[v.statut]?.label}</span>
                      {v.statut === "en_cours" && <span className="small muted"> {Math.round(v.progression * 100)} %</span>}
                    </td>
                    <td>{v.statut === "terminee" ? v.nb_tirs : "–"}</td>
                    <td>{v.note_moyenne !== null ? <span className={`badge ${scoreClass(v.note_moyenne)}`}>{v.note_moyenne}/100</span> : "–"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
        {own && <div><Upload onDone={load} /></div>}
      </div>
    </>
  );
}
