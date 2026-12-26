"""CER, WER et F1 de mots pour le benchmark OCR (aucune dépendance obligatoire ; rapidfuzz si présent)."""

import re
import unicodedata


def normalize(text: str) -> str:
    """NFKC, espaces et sauts de ligne réduits à un espace. Casse et ponctuation conservées."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text or "")).strip()


def edit_distance(a, b) -> int:
    try:
        from rapidfuzz.distance import Levenshtein

        return Levenshtein.distance(a, b)
    except ImportError:
        pass
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        current = [i]
        for j, y in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (x != y)))
        previous = current
    return previous[-1]


def cer(reference: str, hypothesis: str) -> float:
    ref, hyp = normalize(reference), normalize(hypothesis)
    if not ref:
        raise ValueError("empty reference")
    return edit_distance(ref, hyp) / len(ref)


def wer(reference: str, hypothesis: str) -> float:
    ref, hyp = normalize(reference).split(), normalize(hypothesis).split()
    if not ref:
        raise ValueError("empty reference")
    return edit_distance(ref, hyp) / len(ref)


def bag_f1(reference: str, hypothesis: str) -> float:
    """F1 de multi-ensemble de mots : insensible à l'ordre de lecture (utile quand la vérité est une couche texte PDF)."""
    from collections import Counter

    ref, hyp = Counter(normalize(reference).lower().split()), Counter(normalize(hypothesis).lower().split())
    common = sum((ref & hyp).values())
    if not common:
        return 0.0
    precision, recall = common / sum(hyp.values()), common / sum(ref.values())
    return 2 * precision * recall / (precision + recall)
