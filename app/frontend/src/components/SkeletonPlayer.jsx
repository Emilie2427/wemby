import { forwardRef, useCallback, useEffect, useImperativeHandle, useRef, useState } from "react";
import { videoFileUrl } from "../api";
import { fmtTime } from "../util";

// Indices dans la liste DRAW_JOINTS du back-end :
// 0 nez, 1 épaule G, 2 épaule D, 3 coude G, 4 coude D, 5 poignet G, 6 poignet D,
// 7 hanche G, 8 hanche D, 9 genou G, 10 genou D, 11 cheville G, 12 cheville D
const EDGES = [[1, 2], [1, 3], [3, 5], [2, 4], [4, 6], [1, 7], [2, 8], [7, 8], [7, 9], [9, 11], [8, 10], [10, 12]];
const SHOOT_ARM = { droite: [[2, 4], [4, 6]], gauche: [[1, 3], [3, 5]] };

function frameAt(times, t) {
  let lo = 0, hi = times.length - 1;
  if (hi < 0) return -1;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (times[mid] < t) lo = mid + 1;
    else hi = mid;
  }
  if (lo > 0 && Math.abs(times[lo - 1] - t) < Math.abs(times[lo] - t)) lo -= 1;
  return Math.abs(times[lo] - t) < 0.25 ? lo : -1;
}

function draw(canvas, overlay, t, shotSide, solo) {
  if (!canvas || !overlay) return;
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.clientWidth, h = canvas.clientHeight;
  if (canvas.width !== Math.round(w * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr); }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  if (solo) {
    ctx.fillStyle = "#0d131c";
    ctx.fillRect(0, 0, w, h);
    ctx.strokeStyle = "rgba(255,255,255,0.08)";
    ctx.beginPath(); ctx.moveTo(0, h * 0.92); ctx.lineTo(w, h * 0.92); ctx.stroke();
  }
  const i = frameAt(overlay.t, t);
  if (i < 0) return;
  const pts = overlay.points[i];
  const highlight = new Set((SHOOT_ARM[shotSide] || []).map((e) => e.join("-")));
  ctx.lineCap = "round";
  for (const [a, b] of EDGES) {
    const p = pts[a], q = pts[b];
    if (!p || !q || p[2] < 0.3 || q[2] < 0.3) continue;
    ctx.strokeStyle = highlight.has(`${a}-${b}`) ? "#e8702a" : "rgba(80, 220, 255, 0.95)";
    ctx.lineWidth = highlight.has(`${a}-${b}`) ? 5 : 3.5;
    ctx.beginPath();
    ctx.moveTo(p[0] * w, p[1] * h);
    ctx.lineTo(q[0] * w, q[1] * h);
    ctx.stroke();
  }
  for (const p of pts) {
    if (!p || p[2] < 0.3) continue;
    ctx.fillStyle = "#ffffff";
    ctx.beginPath();
    ctx.arc(p[0] * w, p[1] * h, 3.5, 0, Math.PI * 2);
    ctx.fill();
  }
}

const SkeletonPlayer = forwardRef(function SkeletonPlayer({ video, overlay, shotSide, onTime }, ref) {
  const videoEl = useRef();
  const canvasEl = useRef();
  const [show, setShow] = useState(true);
  const [rate, setRate] = useState(1);
  const solo = !video.a_video;
  // Horloge interne pour les séances simulées (pas de fichier vidéo)
  const clock = useRef({ t: 0, playing: false, last: 0 });
  const [soloTime, setSoloTime] = useState(0);
  const [soloPlaying, setSoloPlaying] = useState(false);
  const duration = video.duree || (overlay?.t?.length ? overlay.t[overlay.t.length - 1] : 0);

  const currentTime = useCallback(() => (solo ? clock.current.t : videoEl.current?.currentTime || 0), [solo]);

  useImperativeHandle(ref, () => ({
    seek(t, play = false) {
      if (solo) {
        clock.current.t = Math.max(0, Math.min(duration, t));
        setSoloTime(clock.current.t);
        if (play) { clock.current.playing = true; setSoloPlaying(true); }
      } else if (videoEl.current) {
        videoEl.current.currentTime = t;
        if (play) videoEl.current.play().catch(() => {});
      }
    },
    pause() {
      if (solo) { clock.current.playing = false; setSoloPlaying(false); } else videoEl.current?.pause();
    },
  }), [solo, duration]);

  useEffect(() => {
    let raf;
    const loop = (ts) => {
      const c = clock.current;
      if (solo && c.playing) {
        const dt = c.last ? (ts - c.last) / 1000 : 0;
        c.t += dt * rate;
        if (c.t >= duration) { c.t = duration; c.playing = false; setSoloPlaying(false); }
        setSoloTime(c.t);
      }
      c.last = ts;
      const t = currentTime();
      if (show || solo) draw(canvasEl.current, show ? overlay : null, t, shotSide, solo);
      else canvasEl.current?.getContext("2d").clearRect(0, 0, canvasEl.current.width, canvasEl.current.height);
      onTime?.(t);
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [overlay, show, shotSide, solo, rate, duration, currentTime, onTime]);

  useEffect(() => { if (videoEl.current) videoEl.current.playbackRate = rate; }, [rate]);

  const ratio = video.largeur && video.hauteur ? `${video.largeur} / ${video.hauteur}` : "16 / 9";
  return (
    <div>
      <div className="player">
        {solo ? (
          <canvas ref={canvasEl} className="solo" style={{ aspectRatio: ratio }} />
        ) : (
          <>
            <video ref={videoEl} src={videoFileUrl(video.id)} controls playsInline preload="metadata" />
            <canvas ref={canvasEl} className="overlay" />
          </>
        )}
      </div>
      <div className="player-controls">
        {solo && (
          <>
            <button className="btn sm" onClick={() => {
              const c = clock.current;
              if (c.t >= duration) c.t = 0;
              c.playing = !c.playing;
              setSoloPlaying(c.playing);
            }}>{soloPlaying ? "Pause" : "Lecture"}</button>
            <input type="range" min={0} max={duration || 1} step={0.01} value={soloTime}
              onChange={(e) => { clock.current.t = Number(e.target.value); setSoloTime(clock.current.t); }} />
            <span className="small muted">{fmtTime(soloTime)} / {fmtTime(duration)}</span>
          </>
        )}
        <label className="check" style={{ margin: 0 }}>
          <input type="checkbox" checked={show} onChange={(e) => setShow(e.target.checked)} /> Squelette
        </label>
        <select value={rate} onChange={(e) => setRate(Number(e.target.value))} style={{ width: "auto" }}>
          <option value={0.25}>Vitesse × 0,25</option>
          <option value={0.5}>Vitesse × 0,5</option>
          <option value={1}>Vitesse normale</option>
        </select>
        {solo && <span className="small muted">Séance simulée : squelette seul, sans vidéo.</span>}
      </div>
    </div>
  );
});

export default SkeletonPlayer;
