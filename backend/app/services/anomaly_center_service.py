"""Registre des anomalies : synchronisation, cycle de vie, affectation, historique, recherche et indicateurs.

La synchronisation compare les constats du détecteur au registre quand les données sources ont changé :
nouveau constat → anomalie ouverte ; constat disparu (correction, réanalyse, décision de rapprochement) → résolue
automatiquement ; anomalie fermée dont les valeurs ont changé → rouverte. Une décision humaine n'est jamais
effacée : elle reste dans l'historique. Fermer une anomalie ne modifie aucune valeur et ne lève aucun contrôle
d'approbation.
"""

from collections import Counter
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core import anomaly_rules
from backend.app.models import (
    Anomaly, AnomalyAcceptance, AnomalyEvent, AnomalySyncState, Document, ExtractionResult, IngestionJob, Invoice,
    InvoiceCorrection, InvoiceItem, InvoiceValidationEvent, MatchingRun, User,
)
from backend.app.security import rbac
from backend.app.services import anomaly_detection
from backend.app.services.export_service import UNCONFIRMED_SUPPLIER


ACTIVE, CLOSED = ("open", "in_progress"), ("resolved", "rejected")
MIN_REASON, MAX_BULK = 10, 100
GONE = "disparue"
SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}
DETAIL_FIELDS = ("rule", "origin", "category", "qualification", "severity", "title", "message", "document_id",
                 "related_document_ids", "run_id", "supplier", "details", "signature")
CATEGORY_LABELS = {"duplicate": "Doublon", "financial": "Financière", "field": "Champ manquant ou ambigu",
                   "matching": "Rapprochement", "technical": "Erreur technique", "unanalysed": "Non analysé"}


class Refused(ValueError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def now():
    return datetime.now(timezone.utc)


def document_path(filename: str):
    """Chemin lisible d'un document enregistré (mêmes contrôles que le téléchargement), sinon None."""
    from backend.app.api.routes import documents  # import tardif : la route lit elle-même ce registre
    try:
        return documents._file_path(SimpleNamespace(filename=filename))
    except Exception:
        return None


# --- Synchronisation (ANO.10, ANO.15) -----------------------------------------------------------------------------

def watermark(db: Session) -> str:
    """Change dès qu'une source change : import, analyse, correction, décision, rapprochement, traitement."""
    parts = [anomaly_rules.load()["version"], date.today().isoformat()]
    for model in (Document, Invoice, ExtractionResult, InvoiceCorrection, InvoiceItem, InvoiceValidationEvent,
                  AnomalyAcceptance, MatchingRun):
        parts.append(db.execute(select(func.count(model.id), func.max(model.id))).one())
    parts.append(db.execute(select(func.coalesce(func.sum(MatchingRun.row_version), 0))).scalar_one())
    parts.append(db.execute(select(func.count(IngestionJob.id)).where(IngestionJob.status == "failed")).scalar_one())
    parts.append(db.execute(select(func.count(IngestionJob.id), func.max(IngestionJob.id))).one())
    return "|".join(str(tuple(p) if not isinstance(p, (str, int)) else p) for p in parts)


def _locked_state(db: Session) -> AnomalySyncState:
    query = select(AnomalySyncState).where(AnomalySyncState.id == 1).with_for_update() \
        .execution_options(populate_existing=True)
    state = db.scalar(query)
    if state is None:
        try:
            with db.begin_nested():
                db.add(AnomalySyncState(id=1, watermark=""))
        except IntegrityError:
            pass
        state = db.scalar(query)
    return state


def _event(db, anomaly, action, actor=None, reason=None, **detail):
    db.add(AnomalyEvent(anomaly_id=anomaly.id, action=action, actor=actor, reason=reason, detail=detail or None))


def _touch(anomaly, status=None, resolution=None):
    moment = now()
    if status:
        anomaly.status, anomaly.resolution = status, resolution
        anomaly.closed_at = moment if status in CLOSED else None
    anomaly.updated_at = moment
    anomaly.row_version = (anomaly.row_version or 1) + 1


def synchronise(db: Session, *, force: bool = False) -> dict:
    """Idempotent et sérialisé : deux demandes simultanées ne créent jamais deux fois la même anomalie."""
    counts = Counter()
    try:
        current = watermark(db)
        known = db.scalar(select(AnomalySyncState.watermark).where(AnomalySyncState.id == 1))
        if known == current and not force:
            db.rollback()
            return dict(counts)
        state = _locked_state(db)
        current = watermark(db)  # relu sous verrou
        if state.watermark == current and not force:
            db.commit()
            return dict(counts)
        findings = {f["fingerprint"]: f for f in anomaly_detection.detect(db, path_of=document_path)}
        # Lignes verrouillées : une décision humaine simultanée attend, elle n'est jamais écrasée.
        existing = {a.fingerprint: a for a in db.scalars(select(Anomaly).order_by(Anomaly.id).with_for_update()
                                                         .execution_options(populate_existing=True))}
        created = []
        for fingerprint, found in findings.items():
            values = {name: found[name] for name in DETAIL_FIELDS}
            anomaly = existing.get(fingerprint)
            if anomaly is None:
                anomaly = Anomaly(fingerprint=fingerprint, status="open", row_version=1, **values)
                db.add(anomaly)
                created.append(anomaly)
                counts["created"] += 1
                continue
            changed = anomaly.signature != found["signature"]
            reopen = anomaly.status in CLOSED and (changed or anomaly.resolution == "auto")
            if not changed and not reopen:
                anomaly.run_id = found["run_id"]  # même constat, rapprochement plus récent
                continue
            previous = anomaly.status
            for name, value in values.items():
                setattr(anomaly, name, value)
            if reopen:
                _touch(anomaly, "open")
                _event(db, anomaly, "reopened", reason="La situation a changé ou l'anomalie est réapparue.",
                       previous=previous)
                counts["reopened"] += 1
            else:
                _touch(anomaly)
                if anomaly.status in ACTIVE:
                    _event(db, anomaly, "updated", reason="Valeurs actualisées.")
                counts["updated"] += 1
        db.flush()
        for anomaly in created:
            _event(db, anomaly, "detected")
        for fingerprint, anomaly in existing.items():
            if fingerprint not in findings and anomaly.status in ACTIVE:
                _touch(anomaly, "resolved", "auto")
                _event(db, anomaly, "auto_resolved", reason="N'est plus constatée : correction, nouvelle analyse, "
                                                            "décision ou document retiré du périmètre.")
                counts["auto_resolved"] += 1
            elif fingerprint not in findings and anomaly.status in CLOSED and anomaly.signature != GONE:
                anomaly.signature = GONE  # la cause a disparu : si elle revient, même à l'identique, on le signale
        state.watermark = current
        db.commit()
    except Exception:
        db.rollback()
        raise
    return dict(counts)


# --- Lecture (ANO.20 à ANO.26, ANO.30) ----------------------------------------------------------------------------

def decisions(db: Session, ids) -> dict:
    """Dernière décision (résolution, rejet, réouverture) de chaque anomalie : qui, quand, pourquoi."""
    found = {}
    if ids:
        for e in db.scalars(select(AnomalyEvent).where(
                AnomalyEvent.anomaly_id.in_(ids),
                AnomalyEvent.action.in_(("resolved", "rejected", "reopened", "auto_resolved"))).order_by(AnomalyEvent.id)):
            found[e.anomaly_id] = {"action": e.action, "actor": e.actor, "reason": e.reason, "at": e.at.isoformat()}
    return found


def view(anomaly: Anomaly, decision: dict | None = None) -> dict:
    return {"decision": decision, "id": anomaly.id, "origin": anomaly.origin, "category": anomaly.category, "rule": anomaly.rule,
            "qualification": anomaly.qualification, "severity": anomaly.severity, "title": anomaly.title,
            "message": anomaly.message, "document_id": anomaly.document_id,
            "related_document_ids": anomaly.related_document_ids, "run_id": anomaly.run_id,
            "supplier": anomaly.supplier, "details": anomaly.details, "status": anomaly.status,
            "resolution": anomaly.resolution, "assignee": anomaly.assignee,
            "created_at": anomaly.created_at.isoformat(), "updated_at": anomaly.updated_at.isoformat(),
            "closed_at": anomaly.closed_at.isoformat() if anomaly.closed_at else None, "version": anomaly.row_version}


def scoped_documents(db: Session, scope: dict) -> set[int] | None:
    """Filtres transmis par le tableau de bord (date d'import, fournisseur, type, devise, statut, source)."""
    keys = ("date_from", "date_to", "supplier", "document_type", "currency", "status", "source")
    if not any(scope.get(k) for k in keys):
        return None
    query = select(Document.id, Document.created_at, Invoice.currency, Invoice.validation_status) \
        .outerjoin(Invoice, Invoice.document_id == Document.id)
    if scope.get("supplier"):
        query = query.where(Document.supplier == scope["supplier"])
    if scope.get("document_type"):
        query = query.where(Document.document_type == scope["document_type"])
    if scope.get("currency"):
        query = query.where(Invoice.currency == scope["currency"])
    if scope.get("status"):
        query = query.where(Invoice.validation_status == scope["status"])
    offset = timedelta(minutes=scope.get("offset_minutes") or 0)
    found = set()
    for document_id, created, _, _ in db.execute(query):
        moment = created if created.tzinfo else created.replace(tzinfo=timezone.utc)
        day = (moment.astimezone(timezone.utc) - offset).date()
        if (scope.get("date_from") and day < scope["date_from"]) or (scope.get("date_to") and day > scope["date_to"]):
            continue
        found.add(document_id)
    if scope.get("source"):
        sources = {}
        for row in db.execute(select(ExtractionResult.document_id, ExtractionResult.extracted_fields)
                              .where(ExtractionResult.run_kind == "analysis").order_by(ExtractionResult.id)):
            sources[row.document_id] = ((row.extracted_fields or {}).get("verification") or {}).get("text_source",
                                                                                                 "unknown")
        found = {i for i in found if sources.get(i) == scope["source"]}
    return found


def _concerns(anomaly_document, related, documents) -> bool:
    return documents is None or anomaly_document in documents or (bool(related) and bool(documents & set(related)))


def search(db: Session, *, q="", severity="", category="", origin="", state="active", qualification="",
           assignee="", sort="severity", page=1, size=20, scope=None, actor=None) -> dict:
    """Recherche, filtres combinés, tri et pagination côté serveur."""
    documents = scoped_documents(db, scope or {})
    facts = db.execute(select(
        Anomaly.id, Anomaly.document_id, Anomaly.related_document_ids, Anomaly.status, Anomaly.severity,
        Anomaly.category, Anomaly.origin, Anomaly.qualification, Anomaly.assignee, Anomaly.title, Anomaly.message,
        Anomaly.supplier, Anomaly.updated_at)).all()
    facts = [f for f in facts if _concerns(f.document_id, f.related_document_ids, documents)]
    needle = q.strip().casefold()
    number = int(needle[1:]) if needle.startswith("#") and needle[1:].isdigit() else None

    def keep(f):
        if state == "active" and f.status not in ACTIVE:
            return False
        if state not in ("", "active", "all") and f.status != state:
            return False
        if severity and not (f.severity in ("critical", "high") if severity == "urgent" else f.severity == severity):
            return False
        if (category and f.category != category) or (origin and f.origin != origin):
            return False
        if qualification == "to_review":
            if f.qualification not in ("suspicion", "insufficient"):
                return False
        elif qualification and f.qualification != qualification:
            return False
        if assignee == "none" and f.assignee is not None:
            return False
        if assignee == "me" and (actor is None or f.assignee != actor):
            return False
        if assignee not in ("", "none", "me") and f.assignee != assignee:
            return False
        if number is not None:
            return f.document_id == number or number in (f.related_document_ids or [])
        return not needle or needle in f"{f.title} {f.message} {f.supplier or ''}".casefold()

    kept = [f for f in facts if keep(f)]
    orders = {"severity": lambda f: (SEVERITY_ORDER[f.severity], f.document_id or 0, f.id),
              "recent": lambda f: (-f.updated_at.timestamp(), -f.id), "oldest": lambda f: f.id,
              "document": lambda f: (f.document_id or 0, f.id)}
    kept.sort(key=orders[sort])
    ids = [f.id for f in kept[(page - 1) * size:page * size]]
    rows = {a.id: a for a in db.scalars(select(Anomaly).where(Anomaly.id.in_(ids))
                                        .execution_options(populate_existing=True))}
    decided = decisions(db, ids)
    active = [f for f in facts if f.status in ACTIVE]
    return {"items": [view(rows[i], decided.get(i)) for i in ids], "total": len(kept), "page": page, "size": size,
            "stats": {
                "open": sum(f.status == "open" for f in facts),
                "in_progress": sum(f.status == "in_progress" for f in facts),
                "critical": sum(f.severity == "critical" for f in active),
                "resolved": sum(f.status == "resolved" for f in facts),
                "rejected": sum(f.status == "rejected" for f in facts),
                "to_review": sum(f.qualification in ("suspicion", "insufficient") for f in active),
                "duplicate_groups": sum(f.category == "duplicate" for f in active),
                "by_severity": dict(Counter(f.severity for f in active)),
                "by_category": dict(Counter(f.category for f in active)),
                "by_origin": dict(Counter(f.origin for f in active))}}


def detail(db: Session, anomaly_id: int) -> dict | None:
    anomaly = db.get(Anomaly, anomaly_id, populate_existing=True)
    if anomaly is None:
        return None
    events = db.scalars(select(AnomalyEvent).where(AnomalyEvent.anomaly_id == anomaly_id).order_by(AnomalyEvent.id))
    return {**view(anomaly, decisions(db, [anomaly_id]).get(anomaly_id)), "events": [{"action": e.action, "actor": e.actor, "reason": e.reason,
                                         "detail": e.detail, "at": e.at.isoformat()} for e in events]}


# --- Cycle de vie, affectation, décisions (ANO.11 à ANO.14, ANO.17) ------------------------------------------------

def assignees(db: Session) -> list[str]:
    roles = [role for role in rbac.ROLES if rbac.allowed(role, "anomalies:manage")]
    return list(db.scalars(select(User.username).where(User.is_active.is_(True), User.role.in_(roles))
                           .order_by(User.username)))


def sensitive(anomaly: Anomaly) -> bool:
    return anomaly.severity in ("critical", "high") or anomaly.qualification == "confirmed"


def act(db: Session, anomaly_id: int, action: str, *, actor: str | None, reason: str = "", assignee: str | None = None,
        expected_version: int | None = None, may_decide_sensitive: bool = True, bulk: bool = False) -> dict:
    reason = (reason or "").strip()
    try:
        anomaly = db.scalar(select(Anomaly).where(Anomaly.id == anomaly_id).with_for_update()
                            .execution_options(populate_existing=True))
        if anomaly is None:
            raise Refused(404, "Anomalie introuvable.")
        if expected_version is not None and anomaly.row_version != expected_version:
            raise Refused(409, "Cette anomalie a changé : rechargez la page.")
        closing = action in ("resolve", "reject")
        if action in ("resolve", "reject", "reopen", "comment") and len(reason) < MIN_REASON:
            raise Refused(422, f"Justification obligatoire ({MIN_REASON} caractères au moins).")
        if closing and sensitive(anomaly) and not may_decide_sensitive:
            raise Refused(403, "Décision sensible (gravité élevée ou anomalie confirmée) : réservée au validateur.")
        if bulk and closing and anomaly.severity in anomaly_rules.load()["bulk_forbidden_severities"]:
            raise Refused(403, "Une anomalie critique se traite une par une.")
        if action == "assign":
            if anomaly.status not in ACTIVE:
                raise Refused(409, "Une anomalie fermée ne s'affecte pas.")
            if assignee is not None and assignee not in assignees(db):
                raise Refused(422, "Cet utilisateur n'est pas autorisé à traiter des anomalies.")
            if anomaly.assignee != assignee:
                anomaly.assignee = assignee
                _touch(anomaly)
                _event(db, anomaly, "assigned", actor, reason or None, assignee=assignee)
        elif action == "start":
            if anomaly.status != "open":
                raise Refused(409, "Seule une anomalie ouverte peut être prise en charge.")
            anomaly.assignee = anomaly.assignee or actor
            _touch(anomaly, "in_progress")
            _event(db, anomaly, "started", actor, reason or None)
        elif closing:
            if anomaly.status not in ACTIVE:
                raise Refused(409, "Cette anomalie est déjà fermée.")
            status = "resolved" if action == "resolve" else "rejected"
            _touch(anomaly, status, "manual")
            _event(db, anomaly, status, actor, reason)
        elif action == "reopen":
            if anomaly.status not in CLOSED:
                raise Refused(409, "Seule une anomalie fermée peut être rouverte.")
            _touch(anomaly, "open")
            _event(db, anomaly, "reopened", actor, reason)
        elif action == "comment":
            _touch(anomaly)
            _event(db, anomaly, "commented", actor, reason)
        else:
            raise Refused(422, "Action inconnue.")
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(anomaly)
    return view(anomaly)


def act_many(db: Session, ids: list[int], action: str, **options) -> dict:
    """Résolution groupée : chaque anomalie est jugée selon les mêmes règles ; les refus sont rapportés."""
    results = []
    for anomaly_id in dict.fromkeys(ids):
        try:
            act(db, anomaly_id, action, bulk=True, **options)
            results.append({"id": anomaly_id, "ok": True, "message": None})
        except Refused as error:
            results.append({"id": anomaly_id, "ok": False, "message": str(error)})
    return {"results": results, "done": sum(r["ok"] for r in results), "refused": sum(not r["ok"] for r in results)}


# --- Documents et exports (ANO.FIN.01 à 03) ----------------------------------------------------------------------

def _by_document(db: Session, document_ids=None):
    wanted = None if document_ids is None else set(document_ids)
    for anomaly in db.scalars(select(Anomaly).order_by(Anomaly.id).execution_options(populate_existing=True)):
        for document_id in anomaly.related_document_ids or [anomaly.document_id]:
            if document_id is not None and (wanted is None or document_id in wanted):
                yield document_id, anomaly


def open_counts(db: Session, document_ids=None) -> Counter:
    return Counter(document_id for document_id, a in _by_document(db, document_ids) if a.status in ACTIVE)


def annotate_export(db: Session, records: list[dict], *, refresh: bool = True) -> list[dict]:
    """Ajoute à chaque facture exportée ses anomalies du registre et leurs décisions. Un avertissement d'extraction
    dont l'anomalie est fermée dans le registre n'est plus exporté comme ouvert."""
    if refresh:
        synchronise(db)
    ids = [r["document_id"] for r in records]
    found: dict[int, list] = {}
    for document_id, anomaly in _by_document(db, ids):
        found.setdefault(document_id, []).append(anomaly)
    decided = decisions(db, [a.id for items in found.values() for a in items])
    for record in records:
        items = found.get(record["document_id"], [])
        closed = {m for a in items if a.status in CLOSED for m in a.details.get("sources", [])}
        closed -= {m for a in items if a.status in ACTIVE for m in a.details.get("sources", [])}
        record["resolved_anomalies"] = list(dict.fromkeys(
            [*record["resolved_anomalies"], *[m for m in record["open_anomalies"] if m in closed]]))
        record["open_anomalies"] = [m for m in record["open_anomalies"] if m not in closed]
        record["register"] = [{
            "id": a.id, "rule": a.rule, "category": a.category, "severity": a.severity,
            "qualification": a.qualification, "title": a.title, "message": a.message, "status": a.status,
            "assignee": a.assignee, "documents": a.related_document_ids or [a.document_id],
            "decision": decided.get(a.id)} for a in items]
    return records


# --- Tableau de bord (ANO.28) -----------------------------------------------------------------------------------

def dashboard_block(db: Session, scope: dict) -> dict:
    """Compteurs du tableau de bord, lus dans le registre : les mêmes que ceux du centre pour le même périmètre."""
    documents = scoped_documents(db, scope)
    rows = [r for r in db.execute(select(Anomaly.document_id, Anomaly.related_document_ids, Anomaly.category,
                                         Anomaly.severity).where(Anomaly.status.in_(ACTIVE)))
            if _concerns(r.document_id, r.related_document_ids, documents)]
    names = dict(db.execute(select(Document.id, Document.supplier)).all())

    def tally(values):
        return [{"name": name, "value": value}
                for name, value in sorted(Counter(values).items(), key=lambda item: (-item[1], str(item[0])))]

    return {"total": len(rows), "high": sum(r.severity in ("critical", "high") for r in rows),
            "duplicates": sum(r.category == "duplicate" for r in rows),
            "financial": sum(r.category == "financial" for r in rows),
            "by_kind": tally(r.category for r in rows), "by_severity": tally(r.severity for r in rows),
            "top_suppliers": tally(names[r.document_id] for r in rows if r.document_id in names
                                   and names[r.document_id] != UNCONFIRMED_SUPPLIER)[:5]}
