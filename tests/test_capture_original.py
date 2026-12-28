"""L'image d'origine d'une capture : conservée une seule fois, avec sa provenance, jamais remplacée."""

import io
import json

from PIL import Image

from backend.app.security import rbac

BASE = "/api/v1/documents"


def jpeg(color=(10, 20, 30), size=(64, 48)):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, "JPEG")
    return buffer.getvalue()


def document(client, name="capture-phone-2026-01-01T00-00-00.jpg"):
    """Comme la page Capture : un lot d'un fichier."""
    response = client.post("/api/v1/batches", files=[("files", (name, jpeg(), "image/jpeg"))],
                           data={"document_type": "invoice", "supplier": "Comptoir Essai"})
    assert response.status_code == 202, response.text
    return client.get(f"/api/v1/batches/{response.json()['id']}/items").json()["items"][0]["document_id"]


def send(client, identifier, content, **data):
    return client.post(f"{BASE}/{identifier}/capture-original", files={"file": ("o.jpg", content, "image/jpeg")},
                       data={"source": "phone", **data})


def test_original_is_kept_once_with_its_provenance(client, isolated_app):
    identifier = document(client)
    original = jpeg((200, 100, 50), (320, 240))
    response = send(client, identifier, original, corners=json.dumps([[1, 2], [3, 4], [5, 6], [7, 8]]),
                    full_resolution="true")
    assert response.status_code == 201, response.text
    record = client.get(f"{BASE}/{identifier}/capture-provenance").json()["capture"]
    assert (record["source"], record["width"], record["height"], record["full_resolution"]) == ("phone", 320, 240, True)
    assert record["corners"][2] == [5.0, 6.0] and record["sha256"] and record["recorded_at"]
    assert client.get(f"{BASE}/{identifier}/capture-original").content == original
    assert send(client, identifier, jpeg()).status_code == 409
    assert client.get(f"{BASE}/{identifier}/capture-original").content == original
    folder = isolated_app["storage"] / ".originaux"
    assert sorted(p.name for p in folder.iterdir()) == [f"{identifier}.jpg", f"{identifier}.json"]


def test_only_captures_receive_an_original(client):
    identifier = document(client, "facture.jpg")
    assert send(client, identifier, jpeg()).status_code == 409
    assert client.get(f"{BASE}/{identifier}/capture-provenance").json()["capture"] is None
    assert client.get(f"{BASE}/{identifier}/capture-original").status_code == 404


def test_invalid_original_leaves_nothing_behind(client, isolated_app):
    identifier = document(client)
    assert send(client, identifier, b"pas une image").status_code == 422
    assert send(client, identifier, jpeg(), corners="[[1,2]]").status_code == 422
    assert client.post(f"{BASE}/{identifier}/capture-original", files={"file": ("o.jpg", jpeg(), "image/jpeg")},
                       data={"source": "scanner"}).status_code == 422
    folder = isolated_app["storage"] / ".originaux"
    assert not folder.exists() or not list(folder.iterdir())


def test_routes_are_classified_and_writing_is_reserved():
    write = rbac.classify("POST", "/documents/7/capture-original")
    read = rbac.classify("GET", "/documents/7/capture-original")
    assert write and read
    assert rbac.allowed("operator", "documents:write") and not rbac.allowed("auditor", "documents:write")
