from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from backend.app.api.routes.invoices import require_local_corrections
from backend.app.db.database import get_db
from backend.app.services import anomaly_center_service, export_service

# Même garde que les routes locales de correction : APP_ENV=local, drapeau explicite, boucle locale, même origine.
router = APIRouter(prefix="/exports", tags=["Export (local)"], dependencies=[Depends(require_local_corrections)])


def _records(db: Session, status: str | None, limit: int):
    try:
        records = export_service.build_records(db, status=status, limit=limit)
        return anomaly_center_service.annotate_export(db, records)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/invoices.json", summary="Export JSON des factures structurées")
def export_json(status: str | None = Query(None), limit: int = Query(1000, ge=1, le=5000), db: Session = Depends(get_db)):
    body = export_service.to_json_document(_records(db, status, limit))
    return JSONResponse(body, headers={"Content-Disposition": 'attachment; filename="veriflow-invoices.json"', "Cache-Control": "no-store"})


@router.get("/invoices.csv", summary="Export CSV des factures structurées (formules neutralisées)")
def export_csv(status: str | None = Query(None), limit: int = Query(1000, ge=1, le=5000), db: Session = Depends(get_db)):
    return Response(export_service.to_csv(_records(db, status, limit)), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="veriflow-invoices.csv"', "Cache-Control": "no-store",
                             "X-Content-Type-Options": "nosniff"})


@router.get("/invoices.xlsx", summary="Export XLSX des factures et lignes")
def export_xlsx(status: str | None = Query(None), limit: int = Query(1000, ge=1, le=5000), db: Session = Depends(get_db)):
    content = export_service.to_xlsx(_records(db, status, limit))
    return Response(content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="veriflow-invoices.xlsx"', "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
