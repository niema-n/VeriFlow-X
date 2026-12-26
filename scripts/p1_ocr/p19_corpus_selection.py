"""P1.9 : sélection du corpus public pour le sujet 4 (SROIE / Receipt OCR) SANS télécharger les données.

`inspect` interroge uniquement des métadonnées (API Hugging Face, serveur de visualisation, API GitHub) : licence, taille,
disponibilité, schéma. `fetch` télécharge le fichier retenu et n'existe que derrière --authorized (≈ 217 Mo)."""

import argparse
import hashlib
import json
from pathlib import Path

import requests

OUT = Path(__file__).resolve().parents[2] / "data" / "p1_ocr" / "p19-corpus-selection.json"
CANDIDATES = {
    "arvindrajan92/sroie_document_understanding": "SROIE 2019 (652 tickets) avec boîtes, textes et étiquettes company/date/address/total",
    "naver-clova-ix/cord-v2": "CORD v2 (tickets indonésiens), CC BY 4.0",
    "katanaml-org/invoices-donut-data-v1": "factures synthétiques (Donut), MIT",
    "rajistics/sroie": "SROIE, miroir sans licence déclarée",
}
GITHUB = ["zzzDavid/ICDAR-2019-SROIE"]


def hf(name):
    d = requests.get(f"https://huggingface.co/api/datasets/{name}?blobs=true", timeout=40).json()
    files = [s for s in d.get("siblings", []) if not s["rfilename"].startswith(".git")]
    return {"id": name, "sha": d.get("sha"), "license_tag": next((t[8:] for t in d.get("tags", []) if t.startswith("license:")), None),
            "gated": d.get("gated"), "private": d.get("private"), "files": [{"name": s["rfilename"], "bytes": s.get("size")} for s in files],
            "total_bytes": sum(s.get("size") or 0 for s in files), "downloads": d.get("downloads"), "last_modified": d.get("lastModified")}


def viewer(name):
    base = "https://datasets-server.huggingface.co"
    size = requests.get(f"{base}/size?dataset={name}", timeout=60).json().get("size", {}).get("dataset", {})
    rows = requests.get(f"{base}/first-rows?dataset={name}&config=default&split=train", timeout=60).json()
    return {"rows": size.get("num_rows"), "parquet_bytes": size.get("num_bytes_parquet_files"),
            "columns": [f["name"] for f in rows.get("features", [])]}


def inspect():
    out = {"method": "metadata only; nothing downloaded", "huggingface": [], "github": []}
    for name, note in CANDIDATES.items():
        try:
            entry = {**hf(name), "note": note}
            try:
                entry["viewer"] = viewer(name)
            except Exception as exc:
                entry["viewer"] = {"error": str(exc)[:80]}
        except Exception as exc:
            entry = {"id": name, "error": str(exc)[:120]}
        out["huggingface"].append(entry)
    for repo in GITHUB:
        try:
            r = requests.get(f"https://api.github.com/repos/{repo}", timeout=30).json()
            out["github"].append({"repo": repo, "license": (r.get("license") or {}).get("spdx_id"), "size_kb": r.get("size"), "archived": r.get("archived"),
                                  "pushed_at": r.get("pushed_at")})
        except Exception as exc:
            out["github"].append({"repo": repo, "error": str(exc)[:100]})
    OUT.write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


def fetch(destination, authorized=False, name="arvindrajan92/sroie_document_understanding"):
    if not authorized:
        raise PermissionError("explicit authorisation required before downloading ~217 MB")
    meta = hf(name)
    parquet = next(f for f in meta["files"] if f["name"].endswith(".parquet"))
    url = f"https://huggingface.co/datasets/{name}/resolve/{meta['sha']}/{parquet['name']}"
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    with requests.get(url, stream=True, timeout=60) as r, destination.open("wb") as f:
        r.raise_for_status()
        for chunk in r.iter_content(1 << 20):
            f.write(chunk)
            h.update(chunk)
    if destination.stat().st_size != parquet["bytes"]:
        raise ValueError("size differs from the published size")
    return {"path": str(destination), "sha256": h.hexdigest(), "bytes": parquet["bytes"], "revision": meta["sha"]}


LICENCE_PAGES = {
    "rrc_sroie_downloads": "https://rrc.cvc.uab.es/?ch=13&com=downloads",
    "rrc_sroie_introduction": "https://rrc.cvc.uab.es/?ch=13&com=introduction",
    "rrc_terms": "https://rrc.cvc.uab.es/?com=terms",
    "rrc_faq": "https://rrc.cvc.uab.es/?com=faq",
    "hf_mirror_card": "https://huggingface.co/datasets/arvindrajan92/sroie_document_understanding/raw/main/README.md",
    "github_code_readme": "https://raw.githubusercontent.com/zzzDavid/ICDAR-2019-SROIE/master/README.md",
}
KEYWORDS = ("licen", "terms of use", "terms and conditions", "creative commons", "non-commercial", "research purposes", "academic", "redistribut")


def verify_licence():
    """P1.13 : cherche une licence ou des conditions d'usage explicites pour les DONNÉES SROIE d'origine. Pages publiques seulement."""
    import re
    import html

    findings = {}
    for name, url in LICENCE_PAGES.items():
        try:
            try:
                r = requests.get(url, timeout=40, headers={"User-Agent": "Mozilla/5.0"})
                body, status = r.content, r.status_code
            except requests.exceptions.SSLError:  # chaîne de certificats du portail absente de certifi : repli sur curl (magasin système)
                import subprocess
                out = subprocess.run(["curl", "-sL", "-m", "40", "-A", "Mozilla/5.0", "-w", "\n%{http_code}", url], capture_output=True, timeout=60)
                body, status = out.stdout.rsplit(b"\n", 1)[0], int(out.stdout.rsplit(b"\n", 1)[1] or 0)
            text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(script|style).*?</\1>", "", body.decode("utf-8", "replace")))))
            hits = [text[max(0, m.start() - 80):m.end() + 160] for m in re.finditer("|".join(KEYWORDS), text, re.I)][:3]
            findings[name] = {"url": url, "status": status, "sha256": hashlib.sha256(body).hexdigest(), "keyword_hits": hits}
        except Exception as exc:
            findings[name] = {"url": url, "error": str(exc)[:100]}
    decision = {
        "original_data_licence_found": False,
        "evidence": "aucune licence ni condition d'usage explicite pour les données SROIE sur le portail officiel (téléchargement derrière inscription ; "
                    "pages de conditions, FAQ et présentation sans mention de licence). La licence MIT visible est celle du code d'un dépôt GitHub tiers "
                    "et l'étiquette MIT du miroir Hugging Face ne peut pas re-licencier des données issues de la compétition.",
        "academic_use_rights_established": False,
        "download_allowed_by_user_condition": False,
        "decision": "NE PAS télécharger SROIE (217 Mo) ni installer PyArrow ; alternative retenue : CORD v2 (CC BY 4.0, split test 234 Mo, 100 tickets)",
        "alternative": {"id": "naver-clova-ix/cord-v2", "licence": "CC BY 4.0 (étiquette de la carte officielle du dépôt naver-clova-ix)",
                        "smallest_split": "data/test-00000-of-00001-9c204eb3f4e11791.parquet, 234,2 Mo", "content": "tickets de caisse (pas des factures)",
                        "download": "non lancé : aucune autorisation explicite pour cette alternative"},
        "receipts_vs_invoices": "les tickets sont une classe distincte (document_class=receipt) : OCR seulement, jamais de champs facture (HT/TVA/TTC, n° de facture)"}
    existing = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    existing["licence_verification_p113"] = {"pages": findings, **decision}
    OUT.write_text(json.dumps(existing, indent=1), encoding="utf-8")
    return existing["licence_verification_p113"]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=("inspect", "fetch", "licence"))
    ap.add_argument("--destination", type=Path)
    ap.add_argument("--authorized", action="store_true")
    a = ap.parse_args()
    print(json.dumps({"inspect": inspect, "licence": verify_licence}[a.stage]() if a.stage != "fetch" else fetch(a.destination, a.authorized), indent=1)[:3000])
