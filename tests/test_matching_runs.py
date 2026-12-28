"""DASH.16 / DASH.23 : un rapprochement n'est compté que s'il a été enregistré, à partir d'un calcul du serveur."""

from backend.app.models.matching_run import MatchingRun
from backend.app.security import rbac
from backend.app.services import dashboard_summary, matching_run_service
from test_matching_c1 import docs, preview  # noqa: F401  (docs : fixture)
from test_matching_b2 import local, local_app  # noqa: F401


URL = "/api/v1/matching/runs"


def rows(isolated_app):
    with isolated_app["sessions"]() as db:
        return db.query(MatchingRun).order_by(MatchingRun.id).all()


def test_preview_still_records_nothing(local, isolated_app, docs):  # noqa: F811
    assert preview(local, docs)["persisted"] is False
    assert rows(isolated_app) == []


def test_recording_stores_the_server_result_without_any_decision(local, isolated_app, docs):  # noqa: F811
    expected = preview(local, docs)
    response = local.post(URL, json=docs)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["persisted"] is True and body["financial_approval"] is False and body["status"] == expected["status"]
    (run,) = rows(isolated_app)
    assert run.id == body["run_id"] and run.status == expected["status"]
    assert run.invoice_document_id == docs["invoice_document_id"]
    assert run.lines_total == len(expected["lines"]) > 0


def test_client_cannot_supply_a_result(local, isolated_app, docs):  # noqa: F811
    assert local.post(URL, json={**docs, "status": "consistent"}).status_code == 422
    assert rows(isolated_app) == []


def test_statistics_count_the_latest_run_of_each_invoice_in_scope(local, isolated_app, docs):  # noqa: F811
    assert local.post(URL, json=docs).status_code == 201
    # SM.33 : relancer le même dossier inchangé n'ajoute rien ; un dossier différent ajoute un enregistrement.
    assert local.post(URL, json=docs).status_code == 200
    assert len(rows(isolated_app)) == 1
    assert local.post(URL, json={**docs, "delivery_note_document_ids": []}).status_code == 201
    invoice = docs["invoice_document_id"]
    with isolated_app["sessions"]() as db:
        counted = matching_run_service.statistics(db, [invoice])
        assert counted["invoices"] == 1 and len(rows(isolated_app)) == 2
        assert counted["lines"]["total"] == rows(isolated_app)[-1].lines_total
        assert matching_run_service.statistics(db, [])["invoices"] == 0
        assert dashboard_summary.summary(db, dashboard_summary.Filters())["matching"] == counted
        other = dashboard_summary.summary(db, dashboard_summary.Filters(supplier="Fournisseur absent"))
        assert other["matching"]["invoices"] == 0


def test_only_roles_allowed_to_match_can_record():
    assert rbac.classify("POST", "/matching/runs")[1] == "matching:use"
    assert [role for role in rbac.ROLES if rbac.allowed(role, "matching:use")] == ["operator", "validator"]
