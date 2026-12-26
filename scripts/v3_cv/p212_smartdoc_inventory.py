"""Safe inventory and selective extraction of the official SmartDoc 2015 archive.

The archive is untrusted data: member names are validated (no absolute path, no
traversal, no link or device), extraction goes into a new empty directory and
only requested members are written. Run with `python -I`.
"""

import argparse
import collections
import hashlib
import json
from pathlib import Path, PurePosixPath
import tarfile


def unsafe_reason(member):
    name = PurePosixPath(member.name)
    if name.is_absolute() or ".." in name.parts or "\\" in member.name or ":" in member.name:
        return "path"
    if member.issym() or member.islnk() or member.isdev() or member.isfifo():
        return "special"
    return None


def inventory(archive):
    members, unsafe = [], []
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            reason = unsafe_reason(member)
            if reason:
                unsafe.append({"name": member.name, "reason": reason})
            elif member.isfile():
                members.append({"name": member.name, "size": member.size})
    by_ext = collections.Counter(PurePosixPath(m["name"]).suffix.lower() for m in members)
    return {"files": len(members), "unsafe_members": unsafe, "by_extension": dict(by_ext),
            "total_uncompressed_bytes": sum(m["size"] for m in members), "members": members}


def extract(archive, destination, wanted):
    """Extract only member names satisfying wanted(name) into a new empty directory."""
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    if any(destination.iterdir()):
        raise FileExistsError(f"destination not empty: {destination}")
    root = destination.resolve()
    written = {}
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            if unsafe_reason(member) or not member.isfile() or not wanted(member.name):
                continue
            target = (root / PurePosixPath(member.name)).resolve()
            if not target.is_relative_to(root):
                raise ValueError(f"path escape: {member.name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256()
            with tar.extractfile(member) as source, target.open("xb") as output:
                while chunk := source.read(1 << 20):
                    output.write(chunk)
                    digest.update(chunk)
            written[member.name] = {"size": member.size, "sha256": digest.hexdigest()}
    return written


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    report = inventory(args.archive)
    args.output.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "members"}, indent=1))
