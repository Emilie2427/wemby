"""Générateur de squelettes de tirs synthétiques, avec erreurs injectées de façon contrôlée.

Sert au simulateur (joueurs et séances fictifs), aux tests et à l'augmentation des données d'entraînement.
"""
import numpy as np

from .config import L_AN, L_EL, L_HIP, L_KN, L_SH, L_WR, NOSE, R_AN, R_EL, R_HIP, R_KN, R_SH, R_WR

W, H = 640, 360
ERROR_KEYS = {
    "Coude écarté": "coude",
    "Flexion des genoux insuffisante": "genoux",
    "Lâcher trop bas": "lacher_bas",
    "Déséquilibre à la réception": "desequilibre",
    "Absence d'accompagnement": "accompagnement",
}


def _key(t, pts):
    xs, ys = zip(*pts)
    return np.interp(t, xs, ys)


def shot_sequence(erreurs=(), geste="Tir en suspension", fps=30.0, rng=None, idle=0.6):
    """Retourne (N,33,3) en pixels pour un tir, plus le temps total."""
    rng = rng or np.random.default_rng()
    e = {ERROR_KEYS[x] for x in erreurs}
    jump = 0 if geste == "Lancer franc" else rng.uniform(22, 34)
    d0 = idle                       # début de la flexion
    dip = d0 + rng.uniform(0.35, 0.5)   # point bas
    setp = dip + rng.uniform(0.25, 0.35)  # chargement (ballon devant le front)
    rel = setp + rng.uniform(0.15, 0.22)  # lâcher
    follow = 0.0 if "accompagnement" in e else rng.uniform(0.5, 0.7)
    end = rel + follow + 0.6
    t = np.arange(0, end, 1 / fps)
    n = len(t)

    kmax = rng.uniform(0.12, 0.2) if "genoux" in e else rng.uniform(0.75, 1.0)
    k = _key(t, [(0, 0), (d0, 0), (dip, kmax), (setp, kmax * 0.5), (rel, 0), (end, 0)])
    h = _key(t, [(0, 0), (setp, 0), (rel, jump), (rel + 0.25, jump * 0.6), (rel + 0.45, 0), (end, 0)])
    shift = rng.uniform(70, 95) if "desequilibre" in e else rng.uniform(0, 6)
    sx = _key(t, [(0, 0), (rel, 0), (rel + 0.45, shift), (end, shift)])
    cx = W / 2 + rng.uniform(-40, 40) + sx

    top_y = rng.uniform(96, 104) if "lacher_bas" in e else rng.uniform(28, 40)  # hauteur du poignet au lâcher
    drop = 0.07 if "accompagnement" in e else 0.3
    wy = _key(t, [(0, 255), (d0, 255), (dip, 240), (setp, min(128, top_y + 60)), (rel, top_y), (rel + follow, top_y + 4),
                  (rel + follow + drop, 250), (end, 255)])
    elbow_bend = _key(t, [(0, 0.6), (d0, 0.6), (setp, 1.0), (rel, 0), (rel + follow, 0), (rel + follow + (0.02 if "accompagnement" in e else drop * 0.5), 1.0), (end, 0.6)])
    elbow_out = 26 if "coude" in e else rng.uniform(0, 4)

    kp = np.zeros((n, 33, 3), np.float32)
    kp[..., 2] = 0.95
    cxs = cx
    for i in range(n):
        cx = float(cxs[i])
        lift = h[i]
        ankle_y = 335 - lift
        knee_y = 295 - lift - 6 * k[i]
        hip_y = 250 - lift + 28 * k[i]
        sh_y = hip_y - 92
        P = {
            NOSE: (cx, sh_y - 36),
            L_SH: (cx - 26, sh_y), R_SH: (cx + 26, sh_y),
            L_HIP: (cx - 17, hip_y), R_HIP: (cx + 17, hip_y),
            L_KN: (cx - 18 - 34 * k[i], knee_y), R_KN: (cx + 18 + 34 * k[i], knee_y),
            L_AN: (cx - 18, ankle_y), R_AN: (cx + 18, ankle_y),
        }
        sh = np.array(P[R_SH])
        wr = np.array([cx + 12, wy[i] - lift])
        mid = (sh + wr) / 2
        # coude plié : sous le poignet, dans l'axe ; coude écarté : décalé vers l'extérieur
        el = np.array([wr[0] + 6 * elbow_bend[i] + elbow_out * (1 if t[i] <= rel else 0.3), mid[1] + 22 * elbow_bend[i]])
        P[R_EL], P[R_WR] = tuple(el), tuple(wr)
        P[L_WR] = (wr[0] - 22, wr[1] + 10)  # main d'appui sur le côté du ballon
        P[L_EL] = (cx - 45, (P[L_SH][1] + P[L_WR][1]) / 2)
        for j, (x, y) in P.items():
            kp[i, j, 0], kp[i, j, 1] = x, y
    # autres points du visage et des pieds proches de leur parent
    for j in range(1, 11):
        kp[:, j, :2] = kp[:, NOSE, :2] + rng.uniform(-4, 4, 2)
    for j, parent in ((17, L_WR), (18, R_WR), (19, L_WR), (20, R_WR), (21, L_WR), (22, R_WR),
                      (29, L_AN), (30, R_AN), (31, L_AN), (32, R_AN)):
        kp[:, j, :2] = kp[:, parent, :2] + rng.uniform(-3, 3, 2)
    kp[..., :2] += rng.normal(0, 0.8, kp[..., :2].shape)
    return kp


def session_sequence(n_shots=5, error_rate=0.4, fps=30.0, rng=None, free_throw_share=0.3):
    """Enchaîne plusieurs tirs : retourne kp (N,33,3) et la vérité terrain de chaque tir."""
    rng = rng or np.random.default_rng()
    seqs, truth = [], []
    for _ in range(n_shots):
        geste = "Lancer franc" if rng.random() < free_throw_share else "Tir en suspension"
        errs = [x for x in ERROR_KEYS if rng.random() < error_rate and not (geste == "Lancer franc" and x == "Déséquilibre à la réception")]
        seqs.append(shot_sequence(errs, geste, fps, rng))
        truth.append({"geste": geste, "erreurs": errs})
    return np.concatenate(seqs), truth
