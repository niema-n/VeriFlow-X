"""P3.13 : parcours de bout en bout avec un FOURNISSEUR SIMULÉ (aucune connexion réelle) :
connecteur -> synchronisation -> lot -> worker -> OCR hybride -> extraction -> contrôles financiers -> facture « pending » -> exports JSON/CSV.
Aucune décision humaine n'est prise ni simulée."""
import csv
import io
import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.api.routes import exports
from backend.app.api.routes.invoices import require_local_corrections
from backend.app.db.database import get_db
from backend.app.models import Invoice
from backend.app.models.ingestion_job import IngestionJob
from backend.app.services import ingestion_worker
from test_connector_control import GOOGLE, SECRET_ACCESS, api, connect_flow, secrets_dir, store  # noqa: F401


def test_simulated_connector_documents_reach_pending_invoices_and_exports(api, isolated_app):
    client, upstream, server, store_ = api
    sessions, storage = isolated_app["sessions"], isolated_app["storage"]
    cid = connect_flow(client)
    client.post(f"/api/v1/connectors/{cid}/sync")                       # 1re synchronisation : ligne de base seulement
    assert client.get(f"/api/v1/connectors/{cid}/runs").json()[0]["created"] == 0
    with sessions() as db:
        assert db.scalars(select(IngestionJob)).all() == []              # aucun import historique silencieux
    client.post(f"/api/v1/connectors/{cid}/sync")                       # 2e : les nouveautés
    assert client.get(f"/api/v1/connectors/{cid}/runs").json()[0]["created"] >= 1
    while ingestion_worker.process_one(sessions, worker_id="p3-e2e", upload_dir=Path(storage)):
        pass
    with sessions() as db:
        jobs = db.scalars(select(IngestionJob)).all()
        invoices = db.scalars(select(Invoice)).all()
        assert len(jobs) == 2 and {j.status for j in jobs} == {"succeeded"}          # états de traitement explicites
        assert invoices and {i.validation_status for i in invoices} == {"pending"}   # jamais approuvée automatiquement
        assert all(j.result["financial_approval"] is False for j in jobs if j.result)
        assert all(j.source == "google_drive" for j in jobs)                          # provenance conservée
    app = FastAPI()
    app.include_router(exports.router, prefix="/api/v1")

    def db():
        with sessions() as session:
            yield session
    app.dependency_overrides[get_db] = db
    app.dependency_overrides[require_local_corrections] = lambda: None
    with TestClient(app) as http:
        body = http.get("/api/v1/exports/invoices.json")
        text = http.get("/api/v1/exports/invoices.csv").text
        assert body.status_code == 200
        records = body.json()["invoices"]
        assert len(records) == len(invoices) and {r["validation"]["status"] for r in records} == {"pending"}
        assert all(r["validation"]["requires_review"] and r["anomalies"] for r in records)  # revue humaine obligatoire, anomalies exposées
        assert len(list(csv.DictReader(io.StringIO(text)))) == len(records)
        assert http.get("/api/v1/exports/invoices.json?status=approved").json()["invoices"] == []  # rien n'est approuvé
    for blob in (body.text, text, json.dumps(client.get(f"/api/v1/connectors/{cid}").json())):
        assert SECRET_ACCESS not in blob
