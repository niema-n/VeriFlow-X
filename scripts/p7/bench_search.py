"""DOC.03 — temps de la liste paginée sur des volumes synthétiques ISOLÉS (PostgreSQL temporaire uniquement).

    python -m scripts.p7.bench_search <volume> [volume ...]
"""

import json
import random
import sys
import time
from datetime import date, timedelta

import sqlalchemy as sa
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy.orm import sessionmaker

from backend.app.core.config import settings
from backend.app.services import document_search_service as search
from scripts.p7.bench_dashboard import seed

SCENARIOS = {"page_1": ({}, "recent", 1), "page_100": ({}, "recent", 100), "recherche": ({"q": "bench-12"}, "recent", 1),
             "filtres_dashboard": ({"currency": "MAD", "status": "pending",
                                    "date_from": date.today() - timedelta(days=29), "date_to": date.today()}, "recent", 1),
             "avec_anomalie": ({"anomalies": "1"}, "recent", 1), "moteur_ocr": ({"engine": "tesseract"}, "total", 1),
             "tri_anomalies": ({}, "anomalies", 1)}


def main(volumes):
    if "veriflow_p11_test" not in settings.DATABASE_URL:
        raise SystemExit("Refusé : base temporaire « veriflow_p11_test » exigée.")
    for volume in volumes:
        schema = f"search_{volume}"
        engine = sa.create_engine(settings.DATABASE_URL, connect_args={"options": f"-c search_path={schema}"})
        with engine.begin() as connection:
            connection.execute(sa.text(f"drop schema if exists {schema} cascade; create schema {schema}"))
            with Operations.context(MigrationContext.configure(connection)):
                for revision in reversed(list(ScriptDirectory.from_config(Config("alembic.ini")).walk_revisions())):
                    revision.module.upgrade()
        sessions = sessionmaker(engine)
        with sessions() as db:
            seed(db, volume, random.Random(11))
            db.execute(sa.text("analyze"))
            db.commit()
        row = {"documents": volume}
        with sessions() as db:
            for name, (filters, sort, page) in SCENARIOS.items():
                times = []
                for _ in range(5):
                    started = time.perf_counter()
                    result = search.search_sql(db, filters, sort, page, 25, facets=False)
                    times.append((time.perf_counter() - started) * 1000)
                    db.rollback()
                    db.expunge_all()
                row[name + "_ms"] = round(sorted(times)[2])
                assert len(result["items"]) <= 25
            times = []
            for _ in range(3):
                started = time.perf_counter()
                search.search_sql(db, {}, "recent", 1, 1)
                times.append((time.perf_counter() - started) * 1000)
                db.rollback()
            row["compteurs_en_tete_ms"] = round(sorted(times)[1])
            plan = db.execute(sa.text(f"explain (analyze, format json) {search._BASE} select r.id from rows r "
                                      f"order by {search._ORDER['recent']} limit 25"),
                              {**search.dashboard_sql.SUMMARY_PARAMETERS}).scalar_one()[0]
            row["tri_page_ms"] = round(plan["Execution Time"], 1)
        with engine.begin() as connection:
            connection.execute(sa.text(f"drop schema {schema} cascade"))
        engine.dispose()
        print(json.dumps(row, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main([int(v) for v in sys.argv[1:]] or [1000, 10000, 50000])
