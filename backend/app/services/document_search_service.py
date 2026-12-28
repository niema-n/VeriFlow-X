"""DOC.03 — recherche, filtres, tri et pagination de la liste des documents, exécutés par PostgreSQL.

Seules les factures de la page demandée sont construites. Sous SQLite (tests), `search_python` applique les mêmes
règles en Python : c'est aussi la référence de `tests/test_document_search.py`.
"""

from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from backend.app.services import anomaly_center_service
from backend.app.models import Document, Invoice
from backend.app.services import dashboard_sql
from backend.app.services.export_service import UNCONFIRMED_SUPPLIER, build_records

SORTS = ("recent", "oldest", "supplier", "total", "anomalies")
AMOUNT_WARNINGS = ("Champ ambigu ou invalide : subtotal_ht.", "Champ ambigu ou invalide : vat_amount.",
                   "Champ ambigu ou invalide : total_ttc.")


def _document(row) -> dict:
    return {"id": row.id, "filename": row.filename, "supplier": row.supplier, "document_type": row.document_type,
            "status": row.status, "created_at": row.created_at}


# ------------------------------------------------------------------------------------------------ PostgreSQL

# Factures corrigées : mêmes avertissements encore ouverts que le tableau de bord et l'approbation.
_CORRECTED = dashboard_sql.FACTS[dashboard_sql.FACTS.index("corrected as (select distinct invoice_id"):
                                 dashboard_sql.FACTS.index("raw_open as (")].rstrip().rstrip(",")  # inclut « accepted »

_BASE = f"""
with {_CORRECTED},
rows as (
  select d.id, d.filename, d.supplier, d.document_type, d.status, d.created_at, i.id as invoice_id,
         i.invoice_number, i.supplier_name, i.customer_name, i.total_ttc, i.currency, i.validation_status,
         i.requires_review
  from documents d left join invoices i on i.document_id = d.id)
"""
# Dernière analyse d'un document : une lecture d'index par ligne examinée.
_LATEST = """left join lateral (select e.warnings::jsonb as warnings, e.extracted_fields::jsonb as fields
    from extraction_results e where e.document_id = r.id and e.run_kind = 'analysis'
    order by e.id desc limit 1) l on true"""
# pour les compteurs sur TOUTE la base : une seule passe et une jointure, au lieu d'une lecture par document
_LATEST_ALL = """left join (select distinct on (e.document_id) e.document_id, e.warnings::jsonb as warnings
    from extraction_results e where e.run_kind = 'analysis' order by e.document_id, e.id desc) l on l.document_id = r.id"""
# Anomalie acceptée ; accepter l'écart HT + TVA couvre aussi les alertes de montants qu'il regroupe.
_ACCEPTED = """(exists(select 1 from accepted x where x.invoice_id = r.invoice_id and x.message = {m})
    or (exists(select 1 from accepted x where x.invoice_id = r.invoice_id and x.message = :inconsistent)
        and ({m} = any(:amount_warnings) or ({m} like 'Champs non détectés ou non fiables : %'
             and regexp_replace(substr({m}, 37), '(subtotal_ht|vat_amount|total_ttc|[ ,.])', '', 'g') = ''))))"""
# ANO.FIN.01 : anomalies ouvertes du registre (celles du centre, du tableau de bord et des exports).
_OPEN = """(select count(*) from anomalies n where n.status in ('open', 'in_progress')
    and (n.document_id = r.id or n.related_document_ids::jsonb @> to_jsonb(r.id)))"""
_SOURCE = "coalesce(l.fields -> 'verification' ->> 'text_source', 'unknown')"
_ENGINES = """(case when jsonb_typeof(l.fields -> 'provenance' -> 'pages') = 'array'
    then l.fields -> 'provenance' -> 'pages' else '[]'::jsonb end)"""

_ORDER = {"recent": "r.created_at desc, r.id desc", "oldest": "r.created_at asc, r.id asc",
          "supplier": 'lower(r.supplier) collate "C", r.created_at desc, r.id desc',
          "total": "r.total_ttc desc nulls last, r.created_at desc, r.id desc",
          "anomalies": "open_count desc, r.created_at desc, r.id desc"}


def _query(filters: dict) -> tuple[str, dict, bool]:
    """Clauses présentes seulement pour les filtres demandés : pas de calcul inutile."""
    where, parameters, latest = [], {}, False

    def add(clause, **values):
        where.append(clause)
        parameters.update(values)

    if filters.get("q"):
        add("strpos(lower(concat_ws(chr(10), r.id::text, r.supplier, r.filename, r.invoice_number, r.supplier_name,"
            " r.customer_name)), lower(:q)) > 0", q=filters["q"])
    if filters.get("type"):
        add("r.document_type = :type", type=filters["type"])
    if filters.get("supplier"):
        add("r.supplier = :supplier", supplier=filters["supplier"])
    if filters.get("currency"):
        add("r.currency = :currency", currency=filters["currency"])
    if filters.get("status"):
        add("r.validation_status = :status", status=filters["status"])
    if filters.get("review") == "1":
        add("r.requires_review is true")
    if filters.get("review") == "0":
        add("r.requires_review is false")
    shift = timedelta(minutes=filters.get("offset_minutes") or 0)
    if filters.get("date_from"):
        add("r.created_at >= :start",
            start=datetime.combine(filters["date_from"], time.min, timezone.utc) + shift)
    if filters.get("date_to"):
        add("r.created_at < :end",
            end=datetime.combine(filters["date_to"], time.min, timezone.utc) + timedelta(days=1) + shift)
    if filters.get("source"):
        latest = True
        add(f"r.invoice_id is not null and {_SOURCE} = :source", source=filters["source"])
    if filters.get("engine"):
        latest = True
        add(f"r.invoice_id is not null and exists(select 1 from jsonb_array_elements({_ENGINES}) p"
            " where coalesce(p ->> 'method', '') <> 'pymupdf'"
            " and coalesce(nullif(p ->> 'ocr_engine', ''), p ->> 'method') = :engine)", engine=filters["engine"])
    if filters.get("anomalies") in ("0", "1"):
        latest = True
        add(f"{_OPEN} > 0" if filters["anomalies"] == "1" else f"r.invoice_id is not null and {_OPEN} = 0")
    return " and ".join(where) or "true", parameters, latest


def search_sql(db: Session, filters: dict, sort: str, page: int, size: int, facets: bool = True) -> dict:
    anomaly_center_service.synchronise(db)
    clause, parameters, latest = _query(filters)
    common = {**dashboard_sql.SUMMARY_PARAMETERS, "amount_warnings": list(AMOUNT_WARNINGS)}
    db.execute(dashboard_sql.SETTINGS)
    total = db.execute(text(f"{_BASE} select count(*) from rows r {_LATEST if latest else ''} where {clause}"),
                       {**common, **parameters}).scalar_one()
    page = min(page, max(1, -(-total // size)))
    sorted_by_anomalies = sort == "anomalies"
    join = _LATEST if latest or sorted_by_anomalies else ""
    count = f", {_OPEN} as open_count" if sorted_by_anomalies else ""
    chosen = db.execute(text(
        f"{_BASE} select r.id, r.filename, r.supplier, r.document_type, r.status, r.created_at{count} "
        f"from rows r {join} where {clause} order by {_ORDER[sort]} limit :size offset :skip"),
        {**common, **parameters, "size": size, "skip": (page - 1) * size}).all()
    if not facets:  # compteurs et listes de choix demandés à part : ils ne dépendent pas de la page
        return _page(db, chosen, total, page, size, None, None)
    summary = db.execute(text(f"""{_BASE} select count(*) as documents,
        count(*) filter (where r.validation_status = 'pending' and r.requires_review) as to_correct,
        count(*) filter (where r.validation_status = 'pending' and not r.requires_review) as to_approve,
        count(*) filter (where {_OPEN} > 0) as with_anomaly from rows r {_LATEST_ALL}"""), common).one()
    options = db.execute(text(f"""select
        (select coalesce(json_agg(s order by s), '[]') from (select distinct supplier s from documents where supplier <> 'Fournisseur à confirmer') a),
        (select coalesce(json_agg(c order by c), '[]') from (select distinct currency c from invoices
                                                            where coalesce(currency, '') <> '') b),
        (select coalesce(json_agg(e order by e), '[]') from (
            select distinct coalesce(nullif(p ->> 'ocr_engine', ''), p ->> 'method') e from extraction_results x
            cross join lateral jsonb_array_elements({_ENGINES.replace('l.fields', 'x.extracted_fields::jsonb')}) p
            where x.run_kind = 'analysis' and coalesce(p ->> 'method', '') <> 'pymupdf') d)""")).one()
    return _page(db, chosen, total, page, size, dict(summary._mapping), dict(zip(("suppliers", "currencies", "engines"),
                                                                             options)))


def _page(db, rows, total, page, size, summary, options) -> dict:
    ids = [row.id for row in rows]
    records = {r["document_id"]: r for r in build_records(db, document_ids=ids)} if ids else {}
    counts = anomaly_center_service.open_counts(db, [row.id for row in rows]) if rows else {}
    return {"total": total, "page": page, "size": size, "summary": summary, "options": options,
            "items": [{"document": _document(row), "invoice": records.get(row.id),
                       "open_anomaly_count": counts.get(row.id, 0)} for row in rows]}


# --------------------------------------------------------------------------------------------- référence

def _matches(document, record, filters: dict, opened: int = 0) -> bool:
    fields = record["fields"] if record else {}
    validation = record["validation"] if record else {}
    provenance = record["provenance"] if record else {}
    shift = timedelta(minutes=filters.get("offset_minutes") or 0)
    created = document.created_at if document.created_at.tzinfo else document.created_at.replace(tzinfo=timezone.utc)
    day: date = (created - shift).astimezone(timezone.utc).date()
    needle = (filters.get("q") or "").lower()
    haystack = [str(document.id), document.supplier, document.filename, fields.get("invoice_number"),
                fields.get("supplier"), fields.get("customer")]
    checks = (
        not needle or any(needle in (value or "").lower() for value in haystack),
        not filters.get("type") or document.document_type == filters["type"],
        not filters.get("supplier") or document.supplier == filters["supplier"],
        not filters.get("currency") or fields.get("currency") == filters["currency"],
        not filters.get("status") or validation.get("status") == filters["status"],
        filters.get("review") != "1" or validation.get("requires_review") is True,
        filters.get("review") != "0" or validation.get("requires_review") is False,
        not filters.get("date_from") or day >= filters["date_from"],
        not filters.get("date_to") or day <= filters["date_to"],
        not filters.get("source") or (record is not None and provenance.get("text_source") == filters["source"]),
        not filters.get("engine") or filters["engine"] in (provenance.get("ocr_engines") or []),
        filters.get("anomalies") != "1" or opened > 0,
        filters.get("anomalies") != "0" or (record is not None and not opened),
    )
    return all(checks)


def search_python(db: Session, filters: dict, sort: str, page: int, size: int, facets: bool = True) -> dict:
    anomaly_center_service.synchronise(db)
    documents = list(db.scalars(select(Document)))
    ids = [d.id for d in documents]
    counts = anomaly_center_service.open_counts(db)
    records = {r["document_id"]: r for start in range(0, len(ids), 500)
               for r in build_records(db, document_ids=ids[start:start + 500])}
    chosen = [d for d in documents if _matches(d, records.get(d.id), filters, counts.get(d.id, 0))]
    recent = sorted(chosen, key=lambda d: (d.created_at, d.id), reverse=True)
    totals = dict(db.execute(select(Invoice.document_id, Invoice.total_ttc)).all())
    opened = lambda d: counts.get(d.id, 0)
    if sort == "oldest":
        recent.reverse()
    elif sort == "supplier":
        recent.sort(key=lambda d: d.supplier.lower())
    elif sort == "total":
        recent.sort(key=lambda d: (totals.get(d.id) is None, -(totals.get(d.id) or 0)))
    elif sort == "anomalies":
        recent.sort(key=lambda d: -opened(d))
    total = len(recent)
    page = min(page, max(1, -(-total // size)))
    values = list(records.values())
    summary = {"documents": len(documents),
               "to_correct": sum(r["validation"]["status"] == "pending" and r["validation"]["requires_review"] for r in values),
               "to_approve": sum(r["validation"]["status"] == "pending" and not r["validation"]["requires_review"] for r in values),
               "with_anomaly": sum(counts.get(d.id, 0) > 0 for d in documents)}
    options = {"suppliers": sorted({d.supplier for d in documents} - {UNCONFIRMED_SUPPLIER}),
               "currencies": sorted({r["fields"]["currency"] for r in values if r["fields"]["currency"]}),
               "engines": sorted({e for r in values for e in r["provenance"]["ocr_engines"] or []})}
    rows = recent[(page - 1) * size:page * size]
    if not facets:
        summary = options = None
    counts = anomaly_center_service.open_counts(db, [row.id for row in rows]) if rows else {}
    return {"total": total, "page": page, "size": size, "summary": summary, "options": options,
            "items": [{"document": _document(row), "invoice": records.get(row.id),
                       "open_anomaly_count": counts.get(row.id, 0)} for row in rows]}


def search(db: Session, filters: dict, sort: str, page: int, size: int, facets: bool = True) -> dict:
    run = search_sql if db.get_bind().dialect.name == "postgresql" else search_python
    return run(db, filters, sort, page, size, facets)
