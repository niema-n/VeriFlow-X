"""Isolation systématique : aucun accès à PostgreSQL ni aux modèles EasyOCR."""

import os
from unittest.mock import Mock

# Avant tout import de l'application : ne pas utiliser l'URL du fichier .env.
os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["DEBUG"] = "false"
os.environ["APP_ENV"] = "test"  # P5 : AUTH_ENABLED=false est refusé en production
os.environ["AUTH_ENABLED"] = "false"  # P5 : les tests historiques tournent en mode local sans authentification ; tests/test_p5_*.py l'activent
os.environ["API_PREFIX"] = "/api/v1"
os.environ["OCR_ENGINE_POLICY"] = "easyocr"  # les tests n'appellent jamais le binaire Tesseract
os.environ["DOCUMENT_ENGINE"] = "legacy"  # tests historiques ; tests/test_p7_*.py activent « p7 » explicitement

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import BigInteger, Integer, MetaData, create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.api.routes import documents
from backend.app.db.database import Base, get_db
from backend.app.main import app
from backend.app.services import ocr_service


@pytest.fixture(autouse=True)
def isolated_app(tmp_path, monkeypatch):
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    # SQLite n'auto-incrémente que les PK déclarées exactement INTEGER.
    # Adapter une copie de test ; conserver les BIGINT des modèles PostgreSQL.
    metadata = MetaData()
    for table in Base.metadata.sorted_tables:
        copied = table.to_metadata(metadata)
        for column in copied.c:
            if column.primary_key and isinstance(column.type, BigInteger):
                column.type = Integer()

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

    metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)

    def override_db():
        with sessions() as session:
            yield session

    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = override_db
    storage = tmp_path / "uploads"
    storage.mkdir()
    monkeypatch.setattr(documents, "UPLOAD_DIR", storage)
    reader = Mock()
    reader.readtext.return_value = ["Facture reconnue", "Total : 120 MAD"]
    getter = Mock(return_value=reader)
    monkeypatch.setattr(ocr_service, "get_ocr_reader", getter)
    try:
        yield {"storage": storage, "sessions": sessions, "reader": reader, "getter": getter,
               "metadata": metadata}
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)
        engine.dispose()


@pytest.fixture
def client(isolated_app):
    with TestClient(app) as test_client:
        yield test_client
