from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from models.setting import Setting
from utils.db import db

DEFAULT_PCT = 20.0
DEFAULT_PCT_KEY = "analysis.default_pct"


def get_default_pct():
    item = db.session.get(Setting, DEFAULT_PCT_KEY)
    if item is None:
        return DEFAULT_PCT
    try:
        value = float(item.value)
    except (TypeError, ValueError):
        return DEFAULT_PCT
    return value if 0 <= value <= 1000 else DEFAULT_PCT


def save_default_pct(value):
    item = db.session.get(Setting, DEFAULT_PCT_KEY)
    text = str(value)
    if item is None:
        db.session.add(Setting(key=DEFAULT_PCT_KEY, value=text))
    else:
        item.value = text


class ConsumptionAnalysisService:
    """Calcula disponibilidade, consumo real/esperado e desvios sem inventar coeficientes."""

    def __init__(self, default_pct=None):
        self.default_pct = DEFAULT_PCT if default_pct is None else float(default_pct)

    @staticmethod
    def _round(value):
        if value is None:
            return None
        return float(
            Decimal(str(value)).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
        )

    def analyze(
        self,
        od_quantity,
        entries_quantity,
        current_quantity,
        orders_quantity=None,
        consumption_reference=None,
    ):
        od = float(od_quantity or 0)
        entries = float(entries_quantity or 0)
        available = round(od + entries, 3)

        baseline = None
        if od_quantity is not None or entries > 0:
            baseline = available

        real = None
        if current_quantity is not None:
            real = self._round(Decimal(str(available)) - Decimal(str(current_quantity)))

        expected = None
        source = "default_pct"
        reference = None
        if consumption_reference is not None:
            try:
                reference = float(consumption_reference)
            except (TypeError, ValueError):
                reference = None

        if orders_quantity is not None:
            if reference is not None:
                expected = self._round(
                    Decimal(str(orders_quantity)) * Decimal(str(reference))
                )
                source = "orders_reference"
            else:
                source = "missing_reference"
        else:
            expected = self._round(
                Decimal(str(available)) * Decimal(str(self.default_pct)) / Decimal(100)
            )

        deviation_abs = None
        deviation_pct = None
        surplus_estimated = None
        waste_estimated = None
        if real is not None and expected is not None:
            deviation_abs = self._round(
                Decimal(str(real)) - Decimal(str(expected))
            )
            base = Decimal(str(expected))
            if base != 0:
                deviation_pct = float(
                    (abs(Decimal(str(deviation_abs))) / abs(base) * Decimal(100))
                    .quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
                )
            elif deviation_abs == 0:
                deviation_pct = 0.0
            if deviation_abs < 0:
                surplus_estimated = self._round(abs(Decimal(str(deviation_abs))))
            elif deviation_abs > 0:
                waste_estimated = deviation_abs

        return {
            "od_quantity": od_quantity,
            "entries_quantity": entries,
            "available_quantity": available,
            "baseline": baseline,
            "real_consumption": real,
            "expected_consumption": expected,
            "orders_quantity": orders_quantity,
            "consumption_reference": reference,
            "consumption_source": source,
            "default_pct": self.default_pct,
            "deviation_abs": deviation_abs,
            "deviation_pct": deviation_pct,
            "surplus_estimated": surplus_estimated,
            "waste_estimated": waste_estimated,
        }
