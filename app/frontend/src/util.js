export const TIRS = ["Tir en suspension", "Lancer franc"];
export const PHASE_COLORS = {
  "Préparation": "var(--phase-prep)",
  "Montée": "var(--phase-montee)",
  "Lâcher": "var(--phase-lacher)",
  "Accompagnement": "var(--phase-accomp)",
};
export const STATUTS = {
  en_attente: { label: "En attente", cls: "" },
  en_cours: { label: "Analyse en cours", cls: "accent" },
  terminee: { label: "Terminée", cls: "good" },
  echec: { label: "Échec", cls: "bad" },
};

export function scoreClass(n) {
  if (n === null || n === undefined) return "na";
  return n >= 80 ? "good" : n >= 60 ? "warn" : "bad";
}

export function fmtDate(iso, withTime = false) {
  const d = new Date(iso);
  return d.toLocaleDateString("fr-FR", { day: "numeric", month: "short", year: "numeric",
    ...(withTime ? { hour: "2-digit", minute: "2-digit" } : {}) });
}

export function fmtTime(s) {
  if (s === null || s === undefined || isNaN(s)) return "–";
  const m = Math.floor(s / 60);
  const r = (s - m * 60).toFixed(1).padStart(4, "0");
  return `${m}:${r}`;
}

export const pct = (x) => (x === null || x === undefined ? "–" : `${Math.round(x * 100)} %`);
