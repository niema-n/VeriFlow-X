from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select, func, text
from sqlalchemy.orm import Session
from backend.app.api.routes.invoices import require_local_corrections
from backend.app.db.database import get_db
from backend.app.models import ExportRun
from backend.app.services import export_delivery as delivery, anomaly_center_service

router = APIRouter(prefix="/exports", tags=["Export (local)"], dependencies=[Depends(require_local_corrections)])


def filters(status: str | None = None, q: str = Query('', max_length=200), currency: str | None = Query(None, pattern=r'^[A-Z]{3}$'), ids: str | None = Query(None, max_length=20000)):
    parsed = None
    if ids:
        try:
            parsed = sorted(set(int(i) for i in ids.split(',')))
            if not parsed or len(parsed) > 1000 or min(parsed) < 1: raise ValueError()
        except ValueError: raise HTTPException(422, "Sélection invalide (1000 documents maximum).") from None
    result = dict(status=status, q=q, currency=currency, ids=parsed)
    try: delivery.query(result)
    except ValueError as exc: raise HTTPException(422, str(exc)) from None
    return result


@router.get('/documents')
def documents(f: dict = Depends(filters), page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100), sort: str = Query('id', pattern='^(id|supplier|date)$'), db: Session = Depends(get_db)):
    from backend.app.models import Invoice, Document
    order = {'id': Invoice.id, 'supplier': Invoice.supplier_name, 'date': Invoice.invoice_date}[sort]
    items = db.execute(delivery.query(f).add_columns(Document.filename).order_by(order, Invoice.id).offset((page-1)*size).limit(size)).all()
    return dict(total=delivery.count(db, f), page=page, size=size, items=[dict(document_id=i.document_id, filename=name, supplier=i.supplier_name, reference=i.invoice_number, currency=i.currency, status=i.validation_status) for i, name in items])


@router.get('/history')
def history(request: Request, page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    principal = getattr(request.state, 'principal', None)
    stmt = select(ExportRun)
    if principal and principal.role != 'admin': stmt = stmt.where(ExportRun.actor == principal.username)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(ExportRun.id.desc()).offset((page-1)*size).limit(size))
    return dict(total=total, items=[{c.name: getattr(row, c.name) for c in ExportRun.__table__.columns} for row in rows])


def download(fmt, request, db, f, limit):
    principal = getattr(request.state, 'principal', None)
    run = ExportRun(actor=getattr(principal, 'username', '(local)'), format=fmt, filters={**f, 'limit':limit}, outcome='running', count=0)
    db.add(run); db.commit(); db.refresh(run)
    run_id = run.id
    output = None
    try:
        anomaly_center_service.synchronise(db)
        if db.get_bind().dialect.name == 'postgresql':
            db.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ'))
        output, total = delivery.generate(db, f, fmt, limit)
        run.count, run.outcome = total, 'generated'
        db.commit()
    except Exception as exc:
        if output is not None:
            output.close()
        db.rollback()
        run = db.get(ExportRun, run_id)
        run.outcome, run.error = 'failed', type(exc).__name__
        db.commit()
        raise HTTPException(422 if isinstance(exc, ValueError) else 500, 'Export impossible. Consultez l’historique et réessayez.') from None
    def stream():
        try:
            while chunk := output.read(65536): yield chunk
        finally: output.close()
    media = {'json':'application/json', 'csv':'text/csv; charset=utf-8', 'xlsx':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}[fmt]
    return StreamingResponse(stream(), media_type=media, headers={'Content-Disposition':f'attachment; filename="veriflow-invoices.{fmt}"', 'Cache-Control':'no-store', 'X-Content-Type-Options':'nosniff', 'X-Export-Count':str(total), 'X-Export-Id':str(run_id)})


@router.get('/invoices.json')
def export_json(request: Request, f: dict = Depends(filters), limit: int | None = Query(None, ge=1), db: Session = Depends(get_db)):
    return download('json', request, db, f, limit)


@router.get('/invoices.csv')
def export_csv(request: Request, f: dict = Depends(filters), limit: int | None = Query(None, ge=1), db: Session = Depends(get_db)):
    return download('csv', request, db, f, limit)


@router.get('/invoices.xlsx')
def export_xlsx(request: Request, f: dict = Depends(filters), limit: int | None = Query(None, ge=1), db: Session = Depends(get_db)):
    return download('xlsx', request, db, f, limit)
