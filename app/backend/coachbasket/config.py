"""Constantes et seuils partagés par la pré-annotation, l'API et l'entraînement."""

CONFIG = {
    "analysis_max_side": 640,      # redimensionnement avant analyse (px)
    "stride": 2,                   # analyse 1 image sur N
    "cut_threshold": 0.55,         # corrélation d'histogramme sous laquelle on détecte un changement de plan
    "min_visibility": 0.5,         # visibilité minimale des articulations clés
    "release_min_elbow": 150,      # angle du coude minimal au lâcher (bras tendu), en degrés
    "release_above_nose": 0.10,    # poignet au-dessus du nez d'au moins x longueurs de tronc
    "set_max_elbow": 110,          # angle du coude maximal au point de chargement (bras plié)
    "max_rise_seconds": 6.0,       # durée maximale recherchée entre le bas du geste et le lâcher
    "min_gap_seconds": 1.0,        # écart minimal entre deux tirs
    "min_valid_ratio": 0.8,        # proportion minimale d'images avec squelette dans le tir
    "multi_person_ratio": 0.3,     # au-delà, le tir est signalé "plusieurs personnes"
    # Erreurs (règles provisoires, à recaler sur les annotations)
    "knee_min_flexion": 140,
    "low_release": 0.35,
    "follow_ratio": 0.3,
    "balance_shift": 0.5,
    "frontal_shoulder_ratio": 0.5,
    "elbow_out": 0.25,
    "jump_height": 0.10,
    "runup_shift": 1.0,
    "min_torso_frame": 0.06,
}

# Indices MediaPipe Pose (33 points)
NOSE = 0
L_SH, R_SH = 11, 12
L_EL, R_EL = 13, 14
L_WR, R_WR = 15, 16
L_HIP, R_HIP = 23, 24
L_KN, R_KN = 25, 26
L_AN, R_AN = 27, 28
KEY_JOINTS = [L_SH, R_SH, L_EL, R_EL, L_WR, R_WR, L_HIP, R_HIP, L_KN, R_KN, L_AN, R_AN]
# Articulations transmises au front pour le tracé du squelette
DRAW_JOINTS = [NOSE, L_SH, R_SH, L_EL, R_EL, L_WR, R_WR, L_HIP, R_HIP, L_KN, R_KN, L_AN, R_AN]

GESTES = ["Tir en suspension", "Lancer franc", "Autre geste", "Inexploitable"]
ERREURS = ["Coude écarté", "Flexion des genoux insuffisante", "Lâcher trop bas",
           "Déséquilibre à la réception", "Absence d'accompagnement"]
PHASES = ["Préparation", "Montée", "Lâcher", "Accompagnement"]

# Corrections affichées au joueur, et poids de chaque erreur dans la note
CORRECTIONS = {
    "Coude écarté": {
        "poids": 20,
        "texte": "Garde le coude du bras tireur sous le ballon, aligné avec le poignet et le panier.",
        "phase": "Montée",
    },
    "Flexion des genoux insuffisante": {
        "poids": 20,
        "texte": "Fléchis davantage les genoux avant de monter : la force du tir vient des jambes.",
        "phase": "Préparation",
    },
    "Lâcher trop bas": {
        "poids": 20,
        "texte": "Lâche le ballon plus haut, au-dessus du front, bras presque tendu.",
        "phase": "Lâcher",
    },
    "Déséquilibre à la réception": {
        "poids": 15,
        "texte": "Retombe à l'endroit où tu as sauté, le buste droit, sans partir en arrière ni sur le côté.",
        "phase": "Accompagnement",
    },
    "Absence d'accompagnement": {
        "poids": 15,
        "texte": "Garde le bras tendu vers le panier après le lâcher, poignet cassé, une seconde.",
        "phase": "Accompagnement",
    },
}

FEATURES = [
    "duree_montee_s", "coude_min_chargement", "coude_lacher", "genou_min_montee",
    "hauteur_lacher_tronc", "largeur_epaules_tronc", "ecart_coude_poignet_tronc",
    "elan_bassin_tronc", "deplacement_reception_tronc", "tronc_hauteur_image",
    "saut_tronc", "accompagnement_ratio",
]
