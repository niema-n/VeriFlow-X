"""Create CVAT review tasks (images + pre-annotations) with a temporary access token.

The token is read from the CVAT_TOKEN environment variable or a file given with
--token-file. It is only placed in the Authorization header: it is never printed,
logged or written to any report. Use a short-lived, non-admin token.
"""

import argparse
import json
import os
from pathlib import Path
import sys
import time

import requests

HOST = "http://localhost:8088"
POLYGON_ATTRIBUTES = [
    {"name": "visible_extent_correct", "mutable": False, "input_type": "checkbox", "default_value": "false", "values": ["false"]},
    {"name": "low_light", "mutable": False, "input_type": "checkbox", "default_value": "false", "values": ["false"]},
    {"name": "strong_perspective", "mutable": False, "input_type": "checkbox", "default_value": "false", "values": ["false"]},
    {"name": "blur", "mutable": False, "input_type": "checkbox", "default_value": "false", "values": ["false"]},
    {"name": "cluttered_background", "mutable": False, "input_type": "checkbox", "default_value": "false", "values": ["false"]},
]
LABELS = [{"name": "document_page_extent", "type": "polygon", "attributes": POLYGON_ATTRIBUTES}] + [
    {"name": name, "type": "any", "attributes": []} for name in ("screen", "book", "box", "tablet")]


def session(token):
    s = requests.Session()
    s.headers["Authorization"] = f"Bearer {token}"
    return s


def check(response, what):
    if not response.ok:
        raise RuntimeError(f"{what}: HTTP {response.status_code} {response.text[:300]}")
    return response


def wait(s, rq_id, what, timeout=900):
    deadline = time.time() + timeout
    while time.time() < deadline:
        data = check(s.get(f"{HOST}/api/requests/{rq_id}"), what).json()
        if data["status"] == "finished":
            return data
        if data["status"] == "failed":
            raise RuntimeError(f"{what} failed: {data.get('message')}")
        time.sleep(2)
    raise TimeoutError(what)


def create_task(s, name, zip_path, xml_path, expected_images):
    existing = check(s.get(f"{HOST}/api/tasks", params={"search": name}), "list").json()["results"]
    if any(t["name"] == name for t in existing):
        raise FileExistsError(f"CVAT task already exists: {name}")
    task = check(s.post(f"{HOST}/api/tasks", json={"name": name, "labels": LABELS}), "create task").json()
    with open(zip_path, "rb") as stream:
        reply = check(s.post(f"{HOST}/api/tasks/{task['id']}/data", data={"image_quality": 100},
                             files={"client_files[0]": (Path(zip_path).name, stream)}), "upload images")
    wait(s, reply.json()["rq_id"], "image processing")
    size = check(s.get(f"{HOST}/api/tasks/{task['id']}"), "task").json()["size"]
    if size != expected_images:
        raise RuntimeError(f"CVAT holds {size} images, expected {expected_images}")
    with open(xml_path, "rb") as stream:
        reply = check(s.post(f"{HOST}/api/tasks/{task['id']}/annotations", params={"format": "CVAT 1.1"},
                             files={"annotation_file": (Path(xml_path).name, stream)}), "import annotations")
    if reply.status_code == 202:
        wait(s, reply.json()["rq_id"], "annotation import")
    shapes = check(s.get(f"{HOST}/api/tasks/{task['id']}/annotations"), "read back").json()["shapes"]
    return {"task_id": task["id"], "name": name, "images": size, "polygons_imported": len(shapes),
            "url": f"{HOST}/tasks/{task['id']}"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", action="append", nargs=4, metavar=("NAME", "ZIP", "XML", "N_IMAGES"), required=True)
    parser.add_argument("--token-file", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    token = os.environ.get("CVAT_TOKEN") or (args.token_file.read_text().strip() if args.token_file else "")
    if not token:
        sys.exit("No token: set CVAT_TOKEN or pass --token-file")
    s = session(token)
    results = [create_task(s, name, zip_path, xml, int(n)) for name, zip_path, xml, n in args.task]
    report = json.dumps(results, indent=2)
    if args.output:
        args.output.write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
