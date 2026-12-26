"""Preflight and optionally download the official SmartDoc 2015 archive.

The download command requires an explicit --authorized flag; it is never run
as part of tests or proxy preparation.
"""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
from urllib.request import Request, urlopen


API = "https://zenodo.org/api/records/1230218"
NAME = "testDataset.tar.gz"
BYTES = 1516923675
MD5 = "4b4c2e94fb1b8d9180d7ad07c4acffa5"
URL = f"{API}/files/{NAME}/content"


def preflight(destination):
    destination = Path(destination)
    with urlopen(Request(API, headers={"User-Agent": "VeriFlowX-P212/1.0"}), timeout=30) as response:
        record = json.load(response)
    matches = [f for f in record["files"] if f["key"] == NAME]
    if (record["id"] != 1230218 or record["metadata"]["license"]["id"] != "cc-by-4.0" or
            len(matches) != 1 or matches[0]["size"] != BYTES or
            matches[0]["checksum"] != f"md5:{MD5}" or
            matches[0]["links"]["self"] != URL):
        raise ValueError("Zenodo metadata diverges from the pinned source")
    free = shutil.disk_usage(destination.parent).free
    if free < 5 * 1024**3:
        raise OSError("At least 5 GiB free required for archive and extraction")
    return {"url": URL, "bytes": BYTES, "md5": MD5, "license": "CC-BY-4.0",
            "free_bytes": free, "destination": str(destination)}


def _hash_prefix(path):
    md5, sha256, count = hashlib.md5(), hashlib.sha256(), 0
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            md5.update(chunk)
            sha256.update(chunk)
            count += len(chunk)
    return md5, sha256, count


def download(destination, authorized=False, attempts=60):
    """Resumable download (HTTP Range) with official size and MD5 verification."""
    import time
    if not authorized:
        raise PermissionError("Explicit authorization required before the 1.5 GB download")
    destination = Path(destination)
    evidence = preflight(destination)
    if destination.exists():
        raise FileExistsError(destination)
    partial = destination.with_suffix(destination.suffix + ".partial")
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial.touch(exist_ok=True)
    for attempt in range(1, attempts + 1):
        md5, sha256, count = _hash_prefix(partial)
        if count > BYTES:
            raise ValueError("Partial file larger than official size")
        if count == BYTES:
            break
        headers = {"User-Agent": "VeriFlowX-P212/1.0"}
        if count:
            headers["Range"] = f"bytes={count}-"
        try:
            with urlopen(Request(URL, headers=headers), timeout=60) as response:
                if count and response.status != 206:
                    raise OSError(f"Server ignored Range (status {response.status})")
                window_start, window_bytes = time.time(), 0
                with partial.open("ab") as output:
                    while chunk := response.read(256 * 1024):
                        window_bytes += len(chunk)
                        if time.time() - window_start >= 20:
                            if window_bytes / 20 < 400 * 1024:  # throttled: reconnect and resume
                                raise OSError("throughput below 400 KiB/s over 20 s")
                            window_start, window_bytes = time.time(), 0
                        output.write(chunk)
                        count += len(chunk)
                        if count > BYTES:
                            raise ValueError("Archive larger than official size")
                        if count % (64 * 1024 * 1024) < 1024 * 1024:
                            print(f"{count / BYTES:.1%}", flush=True)
        except ValueError:
            raise
        except OSError as exc:
            print(f"interruption attempt {attempt}: {exc}; resuming", flush=True)
            time.sleep(min(5 * attempt, 30))
    md5, sha256, count = _hash_prefix(partial)
    if count != BYTES or md5.hexdigest() != MD5:
        raise ValueError(f"SmartDoc official size/MD5 mismatch (got {count} bytes, {md5.hexdigest()}); partial kept")
    partial.replace(destination)
    return {**evidence, "sha256": sha256.hexdigest(), "md5_measured": md5.hexdigest(), "verified_bytes": count}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("preflight", "download"))
    parser.add_argument("destination", type=Path)
    parser.add_argument("--authorized", action="store_true")
    args = parser.parse_args()
    result = preflight(args.destination) if args.command == "preflight" else download(args.destination, args.authorized)
    print(json.dumps(result, indent=2))
