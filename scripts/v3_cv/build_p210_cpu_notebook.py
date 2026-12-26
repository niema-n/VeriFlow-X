"""Build the CPU resume notebook from its exact copy-paste cells."""

import json
from pathlib import Path
import re


def build(source, destination):
    body = Path(source).read_text(encoding="utf-8")
    found = re.findall(r"## Cellule ([1-6]) — ([^\n]+)\n\n```python\n(.*?)\n```", body, re.S)
    if len(found) != 6 or [int(number) for number, _, _ in found] != list(range(1, 7)):
        raise ValueError("Six cellules CPU attendues dans l'ordre")
    cells = [{"cell_type": "markdown", "metadata": {}, "source": ["# P2.10 — Reprise entièrement sur CPU\n",
              "Exécuter les six cellules dans l'ordre. Aucun entraînement n'est appelé.\n"]}]
    for number, title, code in found:
        cells.append({"cell_type": "markdown", "metadata": {}, "source": [f"## {number}. {title}\n"]})
        cells.append({"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [],
                      "source": [line + "\n" for line in code.splitlines()]})
    notebook = {"cells": cells,
                "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                             "language_info": {"name": "python"}},
                "nbformat": 4, "nbformat_minor": 5}
    Path(destination).write_text(json.dumps(notebook, indent=1, ensure_ascii=False), encoding="utf-8")
    return len(found)


if __name__ == "__main__":
    root = Path(__file__).parents[2]
    print(build(root / "docs/v3/P210-reprise-CPU.md", Path(__file__).with_name("P210_Colab_resume_CPU.ipynb")))
