"""P6.6 — modèle de données PostgreSQL (Mermaid erDiagram) généré depuis les modèles SQLAlchemy RÉELS : aucune table n'est dessinée à la main.
    python scripts/p6_gen_er.py -> docs/v3/uml/05-modele-de-donnees.md
"""
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("AUTH_ENABLED", "false")

import backend.app.models  # noqa: E402,F401  (enregistre toutes les tables)
from backend.app.db.database import Base  # noqa: E402


def kind(column) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "", str(column.type).split("(")[0].replace(" ", "_")) or "TYPE"


def main() -> None:
    lines = ["erDiagram"]
    relations = []
    for table in sorted(Base.metadata.sorted_tables, key=lambda t: t.name):
        lines.append(f"    {table.name} {{")
        for column in table.columns:
            marks = []
            if column.primary_key:
                marks.append("PK")
            if column.foreign_keys:
                marks.append("FK")
            if column.unique and not column.primary_key:
                marks.append("UK")
            lines.append(f"        {kind(column)} {column.name} {','.join(marks)}".rstrip())
            for fk in column.foreign_keys:
                relations.append(f"    {fk.column.table.name} ||--o{{ {table.name} : \"{column.name}\"")
        lines.append("    }")
    lines += sorted(set(relations))
    tables = sorted(t.name for t in Base.metadata.sorted_tables)
    doc = ["# Modèle de données PostgreSQL", "",
           f"Généré par `scripts/p6_gen_er.py` depuis les {len(tables)} tables déclarées par les modèles SQLAlchemy (migrations Alembic jusqu'à `c6e8f3a1d2b7`). "
           "Tables : " + ", ".join(f"`{t}`" for t in tables) + ".", "", "```mermaid", *lines, "```", "",
           "Particularités non visibles sur le schéma : `audit_events` est en ajout seul (déclencheurs PostgreSQL contre `UPDATE`, `DELETE` et `TRUNCATE`) et chaîné par hachage ; "
           "`connector_sync_runs` porte un index unique partiel (une seule exécution `running` par connecteur) ; les jetons OAuth ne sont **pas** en base (fichiers chiffrés hors base).", ""]
    (ROOT / "docs" / "v3" / "uml" / "05-modele-de-donnees.md").write_text("\n".join(doc), encoding="utf-8")
    print(len(tables), "tables")


if __name__ == "__main__":
    main()
