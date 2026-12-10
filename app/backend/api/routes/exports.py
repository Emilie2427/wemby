import csv
import io

from coachbasket.config import ERREURS, FEATURES
from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Shot, User, Video
from ..security import current_user, require_role
from .videos import get_video

router = APIRouter(prefix="/api", tags=["Exports"])


@router.get("/videos/{video_id}/report.csv")
def report_csv(video_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    v = get_video(video_id, user, db)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["tir", "debut_s", "fin_s", "geste", "note", *ERREURS, *FEATURES, "validation_geste", "validation_erreurs"])
    for s in v.shots:
        det = {e["label"]: e["probabilite"] for e in s.data.get("erreurs", [])}
        fb = s.feedbacks[-1] if s.feedbacks else None
        w.writerow([s.index, s.debut, s.fin, s.geste, s.note, *[det.get(e, "") for e in ERREURS],
                    *[s.data.get("mesures", {}).get(k, "") for k in FEATURES],
                    fb.geste if fb else "", ", ".join(fb.erreurs) if fb else ""])
    name = f"seance_{v.id}.csv"
    return Response(buf.getvalue().encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/videos/{video_id}/report.pdf")
def report_pdf(video_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    v = get_video(video_id, user, db)
    buf = io.BytesIO()
    st = getSampleStyleSheet()
    doc = SimpleDocTemplate(buf, pagesize=A4, title=f"Rapport de séance {v.id}")
    tirs = [s for s in v.shots if s.note is not None]
    moy = round(sum(s.note for s in tirs) / len(tirs), 1) if tirs else "n.d."
    els = [Paragraph(f"Rapport de séance : {v.title}", st["Title"]),
           Paragraph(f"Joueur : {v.owner.name}. Date : {v.created_at:%d/%m/%Y}. "
                     f"Tirs analysés : {len(v.shots)}. Note moyenne : {moy}/100.", st["Normal"]), Spacer(1, 12)]
    rows = [["Tir", "Geste", "Note", "Erreurs détectées"]]
    for s in v.shots:
        errs = [e["label"] for e in s.data.get("erreurs", []) if e.get("detectee")]
        rows.append([str(s.index), s.geste, "" if s.note is None else str(s.note), Paragraph(", ".join(errs) or "aucune", st["Normal"])])
    t = Table(rows, colWidths=[30, 110, 40, 300])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f3a5f")),
                           ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                           ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    els.append(t)
    advice = {}
    for s in v.shots:
        for e in s.data.get("erreurs", []):
            if e.get("detectee"):
                advice.setdefault(e["label"], e.get("correction"))
    if advice:
        els += [Spacer(1, 16), Paragraph("Corrections prioritaires", st["Heading2"])]
        els += [Paragraph(f"<b>{k}</b> : {c}", st["Normal"]) for k, c in advice.items()]
    doc.build(els)
    return Response(buf.getvalue(), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="seance_{v.id}.pdf"'})


@router.get("/feedback/export")
def export_validated(user: User = Depends(require_role("entraineur")), db: Session = Depends(get_db)):
    """Tirs validés par un entraîneur, avec leurs mesures : données de réentraînement."""
    out = []
    q = select(Shot).join(Video).where(Shot.feedbacks.any())
    if user.role != "admin":
        q = q.join(User, Video.owner_id == User.id).where(User.team_id == user.team_id)
    for s in db.scalars(q).all():
        fb = s.feedbacks[-1]
        out.append({"shot_id": s.id, "video_id": s.video_id, "mesures": s.data.get("mesures", {}),
                    "geste": fb.geste, "erreurs": fb.erreurs, "resultat": fb.resultat,
                    "geste_predit": s.geste, "version_modele": s.model_version})
    return out
