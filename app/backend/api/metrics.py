from prometheus_client import Counter, Gauge, Histogram

UPLOADS = Counter("wemby_uploads_total", "Séances importées", ["source"])
ANALYSES = Counter("wemby_analyses_total", "Analyses terminées", ["statut"])
SHOTS = Counter("wemby_tirs_detectes_total", "Tirs détectés", ["geste"])
ERRORS = Counter("wemby_erreurs_detectees_total", "Erreurs détectées", ["erreur"])
DURATION = Histogram("wemby_analyse_duree_secondes", "Durée d'une analyse",
                     buckets=(1, 2, 5, 10, 20, 30, 60, 120, 300, 600))
QUEUE = Gauge("wemby_file_attente", "Séances en attente d'analyse")
FEEDBACKS = Counter("wemby_validations_total", "Validations par un entraîneur", ["accord_geste"])
HTTP = Counter("wemby_http_requests_total", "Requêtes HTTP de l'API", ["method", "status"])
HTTP_LATENCY = Histogram("wemby_http_duree_secondes", "Durée des requêtes HTTP de l'API",
                         buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10))
