"""Colonne décimale : stockage large, lecture sans zéros superflus au-delà du minimum d'affichage.

Le stockage passe à 4 décimales (6 pour les prix unitaires et quantités) ; une valeur à deux décimales est
toujours lue « 100.00 », comme avant, et une valeur à trois décimales n'est jamais arrondie.
"""

from decimal import Decimal

from sqlalchemy import Numeric
from sqlalchemy.types import TypeDecorator


class ExactNumeric(TypeDecorator):
    impl = Numeric
    cache_ok = True

    def __init__(self, precision: int, scale: int, min_places: int = 2):
        super().__init__(precision, scale)
        self.min_places = min_places

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        value = Decimal(value)
        places = max(self.min_places, -value.normalize().as_tuple().exponent)
        return value.quantize(Decimal(1).scaleb(-places))
