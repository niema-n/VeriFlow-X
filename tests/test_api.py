
from fastapi.testclient import TestClient

from backend.app.main import app


client = TestClient(app)


def test_home():
    response = client.get("/")

    assert response.status_code == 200

    data = response.json()
    assert data["application"] == "VeriFlow X"


def test_swagger_schema():
    response = client.get("/openapi.json")

    assert response.status_code == 200

    data = response.json()

    assert "/api/v1/documents/upload" in data["paths"]
    assert "/api/v1/documents/{document_id}/download" in data["paths"]


def test_upload_invalid_file():
    response = client.post(
        "/api/v1/documents/upload",
        files={
            "file": (
                "test.txt",
                b"Ce fichier n'est pas un PDF",
                "text/plain",
            )
        },
        data={
            "document_type": "invoice",
            "supplier": "Atlas Fournitures",
        },
    )

    assert response.status_code == 400
