"""SM.35 : scénarios nominaux, complexes, ambigus et exceptionnels, du PDF au résultat (corpus de développement)."""

import json

import matching_corpus as corpus


def test_development_corpus(tmp_path):
    rows = corpus.evaluate_corpus(corpus.corpus(corpus.DEV, 3), tmp_path)
    wrong = [r for r in rows if not (r["status_ok"] and r["code_ok"])]
    assert not wrong, json.dumps({"bilan": corpus.report(rows), "ecarts": wrong[:8]}, ensure_ascii=False, indent=1)
    assert corpus.report(rows)["faux_coherents"] == 0
