"""« Fournisseur à confirmer » : la mention envoyée quand rien n'est saisi à l'import. C'est un ÉTAT, jamais un nom.

Il ne peut ni être saisi en correction, ni être retenu, ni permettre une approbation.
"""

import unicodedata

UNCONFIRMED_SUPPLIER = "Fournisseur à confirmer"


def _folded(value: str) -> str:
    plain = "".join(c for c in unicodedata.normalize("NFD", value) if not unicodedata.combining(c))
    return " ".join(plain.casefold().split())


def is_placeholder(value) -> bool:
    """Vrai quelles que soient la casse, les accents et les espaces."""
    return isinstance(value, str) and _folded(value) == _folded(UNCONFIRMED_SUPPLIER)
