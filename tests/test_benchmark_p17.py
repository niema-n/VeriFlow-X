"""Tests for independent holdout metrics without network, OCR or PostgreSQL."""

import importlib
from pathlib import Path

import pytest


@pytest.fixture
def benchmark(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts" / "v2_phase0"))
    return importlib.import_module("benchmark_p17")


def test_line_matching_requires_designation_quantity_and_amount(benchmark):
    expected = [("Pièce A", 3, "10.00"), ("Pièce A", 3, "10.00"), ("Pièce B", 2, "5.00")]
    predicted = [
        {"description": "PIECE A", "quantity": "3.0", "line_total": "10"},
        {"description": "Pièce A", "quantity": 4, "line_total": "10.00"},
        {"description": "Pièce C", "quantity": 2, "line_total": "5.00"},
        {"description": "Pièce B", "quantity": 2, "line_total": None},
    ]
    assert benchmark.line_counts(expected, predicted) == {"expected": 3, "predicted": 4, "true_positive": 1}


def test_no_answer_has_undefined_conditional_precision(benchmark):
    row = {"fields": dict.fromkeys(benchmark.CHAMPS, "abstention"), "seconds": 2.0,
           "max_rss_bytes": 32, "technical_error": "SyntheticError",
           "lines": {"expected": 1, "predicted": 0, "true_positive": 0}}
    summary = benchmark.summarize([row])
    assert (summary["expected_fields"], summary["accuracy"], summary["abstention"]) == (7, 0, 1)
    assert summary["precision"] is None and summary["technical_errors"] == 1
    assert summary["lines"] == {"expected": 1, "predicted": 0, "true_positive": 0,
                                "precision": None, "recall": 0, "f1": 0}
