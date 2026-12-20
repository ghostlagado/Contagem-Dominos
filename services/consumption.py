"""Regra unica de consumo, desperdicio, sobra operacional e classificacao.

Todas as telas (contagem, historico, relatorios e dashboard) usam este servico.
Os calculos usam Decimal e nunca inventam coeficientes quando falta pedido ou
referencia de consumo por pedido.
"""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from models.setting import Setting
from utils.db import db

DEFAULT_PCT = 20.0
DEFAULT_PCT_KEY = "analysis.default_pct"

QUANTITY_STEP = Decimal("0.001")
PCT_STEP = Decimal("0.01")

# Compatibilidade com a configuracao legada; o calculo nao usa percentual padrao.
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


DEFAULT_UNIT_TOLERANCE = {
    "waste_pct": Decimal("20"),
    "surplus_pct": Decimal("15"),
    "min_diff": Decimal("0.5"),
}

NEW_STATUSES = (
    "waste",
    "above_expected",
    "normal",
    "below_expected",
    "surplus",
    "no_orders",
    "missing_reference",
)


def _decimal(value):
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() else None


def _qty(value):
    if value is None:
        return None
    return value.quantize(QUANTITY_STEP, rounding=ROUND_HALF_UP)


def _pct(value):
    if value is None:
        return None
    return value.quantize(PCT_STEP, rounding=ROUND_HALF_UP)


def _num(value):
    return float(value) if value is not None else None


def resolve_tolerance(tolerance, unit):
    limits = dict(DEFAULT_UNIT_TOLERANCE)
    if "UN" in (unit or "").upper():
        limits["surplus_pct"] = Decimal("10")
    if isinstance(tolerance, dict):
        unit_conf = tolerance.get(unit) or {}
        if isinstance(unit_conf, dict):
            for field in ("waste_pct", "surplus_pct", "min_diff"):
                parsed = _decimal(unit_conf.get(field))
                if parsed is not None and parsed >= 0:
                    limits[field] = parsed
    return limits


class ConsumptionAnalysisService:
    """Calcula consumo esperado/real, desperdicio e sobra operacional."""

    @staticmethod
    def analyze(
        od_quantity,
        entries_quantity,
        current_quantity,
        orders_quantity=None,
        consumption_reference=None,
        unit="KG",
        tolerance=None,
    ):
        od = _decimal(od_quantity)
        entries = _decimal(entries_quantity) or Decimal("0")
        final = _qty(_decimal(current_quantity))

        available = None
        if od is not None or entries != 0:
            available = _qty((od or Decimal("0")) + entries)

        real = None
        if available is not None and final is not None:
            real = _qty(available - final)

        orders = _decimal(orders_quantity)
        reference = _decimal(consumption_reference)
        expected = None
        if orders is not None and reference is not None:
            expected = _qty(orders * reference)
            source = "orders_reference"
        elif orders is None:
            source = "no_orders"
        else:
            source = "missing_reference"

        metrics = _derive(
            available=available,
            final=final,
            real=real,
            expected=expected,
            unit=unit,
            tolerance=tolerance,
        )

        status = "pending"
        if final is not None:
            if available is None:
                status = "first"
            elif expected is None:
                status = source
            else:
                status = metrics.pop("_computed_status")
        metrics.pop("_computed_status", None)

        variation = _variation_payload(status, metrics)
        payload = {
            "od_quantity": _num(od),
            "entries_quantity": _num(entries),
            "available_quantity": _num(available),
            "baseline": _num(available),
            "final_quantity": _num(final),
            "physical_balance": _num(final),
            "expected_consumption": _num(expected),
            "real_consumption": _num(real),
            "orders_quantity": int(orders) if orders is not None else None,
            "consumption_reference": _num(reference),
            "consumption_source": source,
            "variation": variation,
        }
        payload.update(metrics)
        return payload

    @staticmethod
    def from_snapshot(snapshot, unit="KG", tolerance=None):
        """Deriva indicadores de um fechamento fechado sem tocar no snapshot.

        Usa somente valores persistidos no fechamento e a tolerancia congelada
        no ciclo. Fechamentos antigos sem base de consumo ficam neutros.
        """
        get = snapshot.get
        od = _decimal(get("od_quantity"))
        entries = _decimal(get("entries_quantity"))
        final_raw = get("consolidated")
        if final_raw is None:
            final_raw = get("quantity")
        final = _qty(_decimal(final_raw))

        available_raw = _decimal(get("available_quantity"))
        if available_raw is None and entries is not None:
            available_raw = (od or Decimal("0")) + entries
        if available_raw is None and od is not None and final is not None:
            available_raw = od
        available = _qty(available_raw) if available_raw is not None else None

        entries_value = entries if entries is not None else Decimal("0")

        analysis_basis = any(
            get(field) is not None
            for field in (
                "entries_quantity",
                "available_quantity",
                "orders_quantity",
                "consumption_reference",
                "expected_consumption",
                "real_consumption",
                "consumption_source",
                "deviation_abs",
                "deviation_pct",
                "surplus_estimated",
                "waste_estimated",
                "waste_pct",
                "surplus_pct",
                "expected_final_balance",
            )
        )

        source = get("consumption_source")
        orders = _decimal(get("orders_quantity"))
        reference = _decimal(get("consumption_reference"))
        expected = _decimal(get("expected_consumption"))
        real = _decimal(get("real_consumption"))

        # Snapshots antigos podiam ter consumo esperado fabricado por percentual.
        if source == "default_pct":
            expected = None
            source = "no_orders"
        if source is None:
            if orders is not None and reference is not None:
                source = "orders_reference"
            elif orders is None:
                source = "no_orders"
            else:
                source = "missing_reference"
        if source == "orders_reference" and expected is None:
            if orders is not None and reference is not None:
                expected = _qty(orders * reference)
        elif source != "orders_reference":
            expected = None

        if real is None and available is not None and final is not None:
            real = _qty(available - final)
        if real is not None:
            real = _qty(real)

        if not analysis_basis:
            available = None
            real = None
            expected = None

        metrics = _derive(
            available=available,
            final=final,
            real=real,
            expected=expected,
            unit=unit,
            tolerance=tolerance,
        )
        computed_status = metrics.pop("_computed_status", None)

        if not analysis_basis:
            status = "legacy"
        elif final is None:
            status = "pending"
        elif available is None or real is None:
            status = "first"
        elif expected is None:
            status = source
        else:
            status = computed_status or source

        variation = _variation_payload(status, metrics)
        payload = {
            "od_quantity": _num(od),
            "entries_quantity": _num(entries_value) if analysis_basis else None,
            "available_quantity": _num(available),
            "baseline": _num(available),
            "final_quantity": _num(final),
            "physical_balance": _num(final),
            "expected_consumption": _num(expected),
            "real_consumption": _num(real),
            "orders_quantity": int(orders) if orders is not None else None,
            "consumption_reference": _num(reference),
            "consumption_source": source if analysis_basis else None,
            "variation": variation,
        }
        payload.update(metrics)
        payload["analysis_available"] = bool(analysis_basis)
        return payload


def _derive(available, final, real, expected, unit, tolerance):
    variation_qty = None
    variation_pct = None
    waste_qty = None
    waste_pct = None
    surplus_qty = None
    surplus_pct = None
    expected_final_balance = None
    stock_variation = None

    if available is not None and final is not None:
        stock_variation = _qty(final - available)
    if available is not None and expected is not None:
        expected_final_balance = _qty(available - expected)

    computed_status = None
    if real is not None and expected is not None:
        variation_qty = _qty(real - expected)
        if expected != 0:
            variation_pct = _pct(variation_qty / expected * Decimal("100"))
            if variation_qty > 0:
                waste_qty = variation_qty
                waste_pct = variation_pct
                surplus_qty = Decimal("0")
                surplus_pct = Decimal("0")
            elif variation_qty < 0:
                waste_qty = Decimal("0")
                waste_pct = Decimal("0")
                surplus_qty = -variation_qty
                surplus_pct = abs(variation_pct)
            else:
                waste_qty = Decimal("0")
                waste_pct = Decimal("0")
                surplus_qty = Decimal("0")
                surplus_pct = Decimal("0")
        else:
            if variation_qty > 0:
                waste_qty = variation_qty
            elif variation_qty < 0:
                surplus_qty = -variation_qty
            else:
                waste_qty = Decimal("0")
                surplus_qty = Decimal("0")

        limits = resolve_tolerance(tolerance, unit)
        min_diff = limits["min_diff"]
        if abs(variation_qty) <= min_diff:
            computed_status = "normal"
        elif variation_qty > 0:
            if expected <= 0 or (
                waste_pct is not None and waste_pct > limits["waste_pct"]
            ):
                computed_status = "waste"
            else:
                computed_status = "above_expected"
        else:
            if (
                expected > 0
                and surplus_pct is not None
                and surplus_pct > limits["surplus_pct"]
            ):
                computed_status = "surplus"
            else:
                computed_status = "below_expected"

    deviation_abs = variation_qty
    deviation_pct = abs(variation_pct) if variation_pct is not None else None
    return {
        "expected_final_balance": _num(expected_final_balance),
        "stock_variation": _num(stock_variation),
        "variation_quantity": _num(variation_qty),
        "variation_pct": _num(variation_pct),
        "waste_quantity": _num(waste_qty),
        "waste_pct": _num(waste_pct),
        "surplus_quantity": _num(surplus_qty),
        "surplus_pct": _num(surplus_pct),
        "waste_estimated": _num(waste_qty),
        "surplus_estimated": _num(surplus_qty),
        "deviation_abs": _num(deviation_abs),
        "deviation_pct": _num(deviation_pct),
        "_computed_status": computed_status,
    }


def _variation_payload(status, metrics):
    pct = None
    if status == "waste":
        pct = metrics.get("waste_pct")
    elif status == "surplus":
        pct = metrics.get("surplus_pct")
    elif status in ("normal", "above_expected", "below_expected"):
        pct = metrics.get("deviation_pct")
    diff = metrics.get("variation_quantity")
    if status in ("pending", "first", "no_orders", "missing_reference", "legacy"):
        diff = None
        pct = None
    return {"status": status, "diff": diff, "pct": pct}
