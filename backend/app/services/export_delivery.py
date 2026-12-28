"""Lecture par pages et fichiers temporaires : la taille du jeu exporté n'est pas bornée à 5000."""
import csv
import io
import json
import tempfile
import zipfile
from datetime import datetime, timezone
from xml.sax.saxutils import escape
from sqlalchemy import select, or_, func
from backend.app.models import Invoice, Document
from backend.app.models.matching_run import MatchingRun
from backend.app.services import export_service as core, anomaly_center_service as anomalies


def query(filters):
    stmt = select(Invoice).join(Document, Invoice.document_id == Document.id)
    if filters.get("status"):
        if filters["status"] not in core.STATUSES: raise ValueError("Statut invalide")
        stmt = stmt.where(Invoice.validation_status == filters["status"])
    if filters.get("ids"): stmt = stmt.where(Invoice.document_id.in_(filters["ids"]))
    if filters.get("q"):
        term = "%" + filters["q"].replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.where(or_(*[col.ilike(term, escape="\\") for col in (Document.filename, Invoice.supplier_name, Invoice.customer_name, Invoice.invoice_number)]))
    if filters.get("currency"): stmt = stmt.where(Invoice.currency == filters["currency"])
    return stmt


def count(db, filters):
    return db.scalar(select(func.count()).select_from(query(filters).subquery()))


def records(db, filters, limit=None):
    last, sent = 0, 0
    # Figer l'ensemble des identifiants au démarrage; les nouvelles factures sont exclues.
    ceiling = db.scalar(select(func.max(Invoice.id))) or 0
    while True:
        size = min(100, limit - sent) if limit else 100
        if size <= 0: break
        ids = list(db.scalars(query(filters).with_only_columns(Invoice.id).where(Invoice.id > last, Invoice.id <= ceiling).order_by(Invoice.id).limit(size)))
        if not ids: break
        document_ids = list(db.scalars(select(Invoice.document_id).where(Invoice.id.in_(ids))))
        batch = core.build_records(db, document_ids=document_ids, limit=100)
        # Le registre est synchronisé une fois par requête, avant cette lecture.
        batch = anomalies.annotate_export(db, batch, refresh=False)
        matches = {}
        for run in db.scalars(select(MatchingRun).where(MatchingRun.invoice_document_id.in_(document_ids)).order_by(MatchingRun.id)):
            matches.setdefault(run.invoice_document_id, []).append({c.name: (getattr(run, c.name).isoformat() if hasattr(getattr(run, c.name), "isoformat") else getattr(run, c.name)) for c in MatchingRun.__table__.columns})
        for row in batch:
            row["matching_runs"] = matches.get(row["document_id"], [])
            yield row
            sent += 1
        last = ids[-1]
        db.expire_all()


EXTRA = ("items_json", "validation_json", "provenance_json", "anomalies_json", "matching_runs_json")


def csv_rows(row):
    basic = list(csv.reader(io.StringIO(core.to_csv([row]).lstrip("\ufeff"))))[1]
    return basic + [core.safe_cell(json.dumps(row.get(key, []), ensure_ascii=False)) for key in ("items", "validation", "provenance", "register", "matching_runs")]


def column(n):
    out = ""
    while n:
        n, rem = divmod(n - 1, 26); out = chr(65 + rem) + out
    return out


def xml_row(values, index):
    if any(len(str(value)) > 32767 for value in values):
        raise ValueError("Cellule XLSX trop longue : utiliser JSON ou CSV.")
    # Toute donnée est une chaîne OOXML, jamais une formule; les décimaux restent exacts.
    return '<row r="%s">%s</row>' % (index, ''.join('<c r="%s%s" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (column(i), index, escape(''.join(c for c in str(v if v is not None else '') if ord(c) >= 32 or c in '\t\n\r'))) for i, v in enumerate(values, 1)))


def generate(db, filters, fmt, limit=None):
    output = tempfile.TemporaryFile(mode="w+b")
    total = 0
    try:
        if fmt == "xlsx":
            # Réutilise la structure OOXML validée, remplace les feuilles par une écriture incrémentale.
            with zipfile.ZipFile(io.BytesIO(core.to_xlsx([]))) as template, zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as book:
                for name in template.namelist():
                    if not name.startswith('xl/worksheets/'): book.writestr(name, template.read(name))
                with book.open('xl/worksheets/sheet1.xml', 'w') as sheet, tempfile.TemporaryFile() as lines:
                    header = '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                    sheet.write(header.encode()); lines.write(header.encode())
                    sheet.write(xml_row([*core.CSV_COLUMNS, *EXTRA], 1).encode())
                    keys = ('line_number', 'reference', 'description', 'quantity', 'unit', 'unit_price', 'discount_percent', 'vat_rate', 'vat_amount', 'line_total')
                    lines.write(xml_row(['invoice_id', *keys], 1).encode()); li = 1
                    for row in records(db, filters, limit):
                        total += 1
                        if total >= 1048576: raise ValueError("Limite XLSX atteinte; réduire les filtres.")
                        sheet.write(xml_row(csv_rows(row), total + 1).encode())
                        for item in row['items']:
                            li += 1
                            if li > 1048576: raise ValueError("Limite XLSX des lignes atteinte; réduire les filtres.")
                            lines.write(xml_row([row['invoice_id'], *[item[k] for k in keys]], li).encode())
                    sheet.write(b'</sheetData></worksheet>'); lines.write(b'</sheetData></worksheet>'); lines.seek(0)
                    # ZipFile n'autorise qu'une entrée ouverte à la fois.
                    sheet.close()
                    with book.open('xl/worksheets/sheet2.xml', 'w') as target:
                        import shutil
                        shutil.copyfileobj(lines, target)
        else:
            text = io.TextIOWrapper(output, encoding='utf-8', newline='', write_through=True)
            if fmt == 'json': text.write('{"schema_version":"veriflow-export-1","invoices":[')
            else:
                text.write('\ufeff'); writer = csv.writer(text); writer.writerow([*core.CSV_COLUMNS, *EXTRA])
            for row in records(db, filters, limit):
                if fmt == 'json':
                    if total: text.write(',')
                    json.dump(row, text, ensure_ascii=False)
                else: writer.writerow(csv_rows(row))
                total += 1
            if fmt == 'json': text.write('],"generated_at":%s,"count":%s}' % (json.dumps(datetime.now(timezone.utc).isoformat()), total))
            text.flush(); text.detach()
        output.seek(0)
        return output, total
    except BaseException:
        output.close()
        raise
