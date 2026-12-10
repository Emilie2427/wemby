import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, download } from "../api";
import { useAuth } from "../auth";
import ShotDetail, { Timeline } from "../components/ShotDetail";
import SkeletonPlayer from "../components/SkeletonPlayer";
import { STATUTS, fmtDate, fmtTime, scoreClass } from "../util";

export default function Analysis() {
  const { id } = useParams();
  const { user } = useAuth();
  const nav = useNavigate();
  const player = useRef();
  const [video, setVideo] = useState(null);
  const [overlay, setOverlay] = useState(null);
  const [referentiel, setReferentiel] = useState(null);
  const [selected, setSelected] = useState(null);
  const [time, setTime] = useState(0);
  const [error, setError] = useState(null);
  const lastTime = useRef(0);

  const load = useCallback(async () => {
    try {
      const v = await api.get(`/api/videos/${id}`);
      setVideo(v);
      setSelected((s) => s ?? v.tirs?.[0]?.id ?? null);
      if (v.statut === "terminee") setOverlay((o) => o);
      return v;
    } catch (e) {
      setError(e.message);
    }
  }, [id]);

  useEffect(() => { load(); api.get("/api/referentiel").then(setReferentiel).catch(() => {}); }, [load]);
  useEffect(() => {
    if (video?.statut === "terminee" && !overlay) api.get(`/api/videos/${id}/overlay`).then(setOverlay).catch(() => {});
    if (video && (video.statut === "en_attente" || video.statut === "en_cours")) {
      const t = setTimeout(load, 2000);
      return () => clearTimeout(t);
    }
  }, [video, overlay, id, load]);

  // Le lecteur appelle onTime à chaque image : on limite les rendus à ~10 par seconde
  const onTime = useCallback((t) => {
    if (Math.abs(t - lastTime.current) > 0.1) { lastTime.current = t; setTime(t); }
  }, []);
  const seek = (t, play = false) => player.current?.seek(t, play);

  if (error) return <div className="alert error">{error}</div>;
  if (!video) return <div className="empty">Chargement…</div>;
  const shot = video.tirs?.find((s) => s.id === selected);
  const own = video.joueur.id === user.id;
  const canValidate = user.role !== "joueur" || own;

  const remove = async () => {
    if (!window.confirm("Supprimer définitivement cette séance ?")) return;
    await api.del(`/api/videos/${id}`);
    nav("/");
  };
  const reanalyze = async () => { await api.post(`/api/videos/${id}/reanalyze`); setOverlay(null); setSelected(null); load(); };

  return (
    <>
      <div className="page-head">
        <div>
          <div className="small muted"><Link to={own ? "/" : `/joueurs/${video.joueur.id}/seances`}>← Séances{own ? "" : ` de ${video.joueur.nom}`}</Link></div>
          <h1>{video.titre}</h1>
          <div className="muted small">
            {video.joueur.nom} · {fmtDate(video.date, true)} · {video.nb_tirs} tir(s) détecté(s)
            {video.note_moyenne !== null && <> · note moyenne <span className={`badge ${scoreClass(video.note_moyenne)}`}>{video.note_moyenne}/100</span></>}
          </div>
        </div>
        {video.statut === "terminee" && (
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button className="btn" onClick={() => download(`/api/videos/${id}/report.pdf`, `seance_${id}.pdf`)}>Rapport PDF</button>
            <button className="btn" onClick={() => download(`/api/videos/${id}/report.csv`, `seance_${id}.csv`)}>Export CSV</button>
            {own && <button className="btn" onClick={reanalyze}>Relancer l'analyse</button>}
            {own && <button className="btn danger" onClick={remove}>Supprimer</button>}
          </div>
        )}
      </div>

      {video.statut !== "terminee" ? (
        <div className="panel">
          <h2><span className={`badge ${STATUTS[video.statut].cls}`}>{STATUTS[video.statut].label}</span></h2>
          {video.statut === "echec" ? (
            <>
              <div className="alert error">L'analyse a échoué : {video.erreur}</div>
              {own && <button className="btn" onClick={reanalyze}>Réessayer</button>}
            </>
          ) : (
            <>
              <p className="muted">Extraction du squelette et détection des tirs. Cette page se met à jour toute seule.</p>
              <div className="progress"><div style={{ width: `${Math.max(3, video.progression * 100)}%` }} /></div>
            </>
          )}
        </div>
      ) : (
        <div className="analysis-layout">
          <div className="grid">
            <div className="panel">
              <SkeletonPlayer ref={player} video={video} overlay={overlay} shotSide={shot?.cote} onTime={onTime} />
              <Timeline duration={video.duree} shots={video.tirs} selected={selected} time={time} onSeek={(t) => seek(t)} />
            </div>
            <div className="panel">
              <h2>Tirs de la séance</h2>
              {!video.tirs.length ? (
                <div className="empty">
                  Aucun tir détecté. Vérifie que le joueur est entièrement visible, seul dans le champ, et que le geste de tir va jusqu'au lâcher du ballon.
                </div>
              ) : (
                <div className="shot-list">
                  {video.tirs.map((s) => (
                    <button key={s.id} className={`shot-item ${s.id === selected ? "active" : ""}`}
                      onClick={() => { setSelected(s.id); seek(s.debut, true); }}>
                      <div className={`score ${scoreClass(s.note)}`} style={{ width: 40, height: 40, fontSize: 14, borderWidth: 3 }}>{s.note ?? "–"}</div>
                      <div className="meta">
                        <strong>Tir {s.index}</strong> · {s.geste}
                        <div className="small muted">
                          {fmtTime(s.debut)} · {s.erreurs.filter((e) => e.detectee).map((e) => e.label).join(", ") || (s.note !== null ? "aucune erreur" : "non noté")}
                        </div>
                      </div>
                      {s.validations?.length > 0 && <span className="badge good">validé</span>}
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>
          <div>
            {shot ? <ShotDetail shot={shot} referentiel={referentiel} onSeek={seek} onSaved={load} canValidate={canValidate} />
              : <div className="panel empty">Sélectionne un tir pour voir son analyse.</div>}
          </div>
        </div>
      )}
    </>
  );
}
