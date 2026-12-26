"""Fixtures des parcours Playwright : tout est SYNTHÉTIQUE (factures fictives « Synthetix Fournitures P2 », caméra simulée).
Usage : python frontend/app/e2e/make_fixtures.py   -> %LOCALAPPDATA%\\VeriFlowX-P4\\fixtures
- facture-e2e.pdf        : nouvelle facture PDF native (numéro unique) pour l'import
- facture-e2e-raster.png : la même facture rastérisée à 150 DPI (chemin OCR, parcours conteneurisé P5.8)
- scene-1080p.y4m        : flux de la caméra simulée d'Edge (--use-file-for-fake-video-capture), 1920x1080
- desk-1440p.mp4         : vidéo de bureau à 2 poses distinctes + flou + noir + bureau vide, 1440p
- desk-photo-1440p.png   : image d'une facture posée en perspective (import d'image)
"""
import datetime
import os
import sys
from pathlib import Path

import cv2
import numpy as np
import pymupdf

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from scripts.v3_cv import p2_video_e2e as video  # noqa: E402

OUT = Path(os.environ["LOCALAPPDATA"]) / "VeriFlowX-P4" / "fixtures"


def unique_invoice(path: Path):
    stamp = datetime.datetime.now().strftime("%m%d%H%M")
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    lines = [f"FACTURE N° F2026E{stamp}", "Date de facture : 16/11/2026", "Fournisseur : Synthetix Fournitures P2", "Client : VeriFlow Essais P2", "",
             "Réf.      Désignation                 Qté     P.U. HT     Montant", "C-300     Écrou inox M8               100     0,50        50,00",
             "D-410     Boulon acier M8 x 40        100     0,70        70,00", "", "Total HT                120,00 EUR", "TVA 20 %                24,00 EUR", "Total TTC              144,00 EUR"]
    for i, line in enumerate(lines):
        page.insert_text((40, 60 + i * 22), line, fontsize=11, fontname="helv")
    doc.save(path)
    return f"F2026E{stamp}"


def anomaly_invoices(number_ok: str):
    """Deux factures qui doivent produire des anomalies réelles : montants incohérents (HT + TVA ≠ TTC), et un doublon probable
    (même fournisseur, même numéro, même total que la facture nominale du test, mais un fichier différent)."""
    stamp = datetime.datetime.now().strftime("%m%d%H%M")
    def make(path, number, lines):
        doc = pymupdf.open()
        page = doc.new_page(width=595, height=842)
        for i, line in enumerate([f"FACTURE N° {number}"] + lines):
            page.insert_text((40, 60 + i * 22), line, fontsize=11, fontname="helv")
        doc.save(path)
    make(OUT / "facture-incoherente.pdf", f"F2026A{stamp}", ["Date de facture : 17/11/2026", "Fournisseur : Synthetix Fournitures P2", "Client : VeriFlow Essais P2", "",
         "Réf.      Désignation                 Qté     P.U. HT     Montant", "E-500     Joint torique               10      1,00        10,00", "",
         "Total HT                100,00 EUR", "TVA 20 %                20,00 EUR", "Total TTC              130,00 EUR"])
    make(OUT / "facture-doublon.pdf", number_ok, ["Date de facture : 16/11/2026", "Fournisseur : Synthetix Fournitures P2", "Client : VeriFlow Essais P2", "",
         "Réf.      Désignation                 Qté     P.U. HT     Montant", "C-300     Écrou inox M8               100     0,50        50,00",
         "D-410     Boulon acier M8 x 40        100     0,70        70,00", "", "Total HT                120,00 EUR", "TVA 20 %                24,00 EUR", "Total TTC              144,00 EUR", "Copie"])


def multipage_invoice(path: Path):
    """Facture de 3 pages pour la navigation multipage de la visionneuse."""
    stamp = datetime.datetime.now().strftime("%m%d%H%M")
    doc = pymupdf.open()
    for n, title in enumerate([f"FACTURE N° F2026M{stamp}", "Annexe 1 : conditions de livraison", "Annexe 2 : conditions de paiement"], 1):
        page = doc.new_page(width=595, height=842)
        page.insert_text((40, 60), title, fontsize=12, fontname="helv")
        page.insert_text((40, 90), f"Page {n} sur 3", fontsize=11, fontname="helv")
        if n == 1:
            for i, line in enumerate(["Date de facture : 18/11/2026", "Fournisseur : Synthetix Fournitures P2", "Client : VeriFlow Essais P2", "Total HT                10,00 EUR", "TVA 20 %                2,00 EUR", "Total TTC              12,00 EUR"]):
                page.insert_text((40, 120 + i * 22), line, fontsize=11, fontname="helv")
    doc.save(path)


def write_y4m(path: Path, frame_bgr, frames=3, fps=5):
    h, w = frame_bgr.shape[:2]
    yuv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2YUV_I420).tobytes()
    with open(path, "wb") as fh:
        fh.write(f"YUV4MPEG2 W{w} H{h} F{fps}:1 Ip A1:1 C420jpeg\n".encode())
        for _ in range(frames):
            fh.write(b"FRAME\n")
            fh.write(yuv)


def scaled_pose(pose, size):
    k = size[1] / 1080
    return [(x * k + (size[0] - 1920 * k) / 2, y * k) for x, y in pose]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    number = unique_invoice(OUT / "facture-e2e.pdf")
    # P5.8 : version image (150 DPI) de la même facture, pour exercer le chemin OCR de la pile conteneurisée.
    with pymupdf.open(OUT / "facture-e2e.pdf") as source:
        source[0].get_pixmap(dpi=150).save(OUT / "facture-e2e-raster.png")
    anomaly_invoices(number)
    multipage_invoice(OUT / "facture-3-pages.pdf")
    page = video.render_invoice()
    # caméra simulée 1080p : une pose, texte lisible une fois redressé (≈ 97 DPI -> agrandissement x1,5)
    video.W, video.H = 1920, 1080
    write_y4m(OUT / "scene-1080p.y4m", video.scene(page, video.POSE_A))
    # vidéo 1440p
    video.W, video.H = 2560, 1440
    pose_a = scaled_pose(video.POSE_A, (2560, 1440))
    pose_b = scaled_pose([(960, 40), (1760, 110), (1720, 1050), (930, 1000)], (2560, 1440))
    writer = cv2.VideoWriter(str(OUT / "desk-1440p.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 5, (2560, 1440))
    for kwargs, pose, seconds in ((dict(), pose_a, 3), (dict(blur=7), pose_a, 2), (dict(gain=0.08), pose_a, 2), (dict(), pose_b, 3), (dict(empty=True), pose_a, 2)):
        frame = video.scene(page, pose, **kwargs)
        for _ in range(int(seconds * 5)):
            writer.write(frame)
    writer.release()
    cv2.imwrite(str(OUT / "desk-photo-1440p.png"), video.scene(page, pose_a))
    (OUT / "invoice-number.txt").write_text(number)
    print(f"fixtures dans {OUT} (facture {number})")


if __name__ == "__main__":
    main()
