"""Regras de contagem compartilhadas entre as rotas e as validacoes."""

import json
import math
import os
from datetime import date, timezone

from utils.db import db

UNITS = ("KG", "UN")
REPEATS = ("daily", "weekly")

WEEKDAYS = (
    "segunda-feira",
    "terca-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sabado",
    "domingo",
)

DEFAULT_TOLERANCE = {
    "KG": {"waste_pct": 20.0, "surplus_pct": 15.0, "min_diff": 0.5},
    "UN": {"waste_pct": 20.0, "surplus_pct": 10.0, "min_diff": 1.0},
}


class ClosingError(Exception):
    """Erro de dominio do fechamento diario."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def current_count_date():
    """Data do ciclo de contagem. COUNT_DATE permite simular o dia em testes."""
    raw = os.getenv("COUNT_DATE", "").strip()
    if raw:
        try:
            return date.fromisoformat(raw)
        except ValueError:
            pass
    return date.today()


def is_sunday(day):
    return day.weekday() == 6


def is_due(repeat, day):
    """daily: todos os dias; weekly: exclusivamente aos domingos."""
    if repeat == "daily":
        return True
    return repeat == "weekly" and is_sunday(day)


def due_products(day=None):
    from models.product import Product

    day = day or current_count_date()
    products = Product.query.order_by(Product.name.asc()).all()
    return [product for product in products if is_due(product.repeat, day)]


def get_tolerance():
    """Configuracao de tolerancia por unidade (KG/UN), com defaults seguros."""
    from models.setting import Setting

    config = {unit: dict(DEFAULT_TOLERANCE[unit]) for unit in UNITS}
    for setting in Setting.query.filter(Setting.key.like("tolerance.%")).all():
        parts = setting.key.split(".")
        if len(parts) != 3:
            continue
        _, unit, field = parts
        if unit in config and field in config[unit]:
            try:
                config[unit][field] = float(setting.value)
            except (TypeError, ValueError):
                continue
    return config


def set_setting(key, value):
    from models.setting import Setting

    item = db.session.get(Setting, key)
    if item is None:
        db.session.add(Setting(key=key, value=str(value)))
    else:
        item.value = str(value)


def save_tolerance(config):
    for unit in UNITS:
        values = config.get(unit) or {}
        for field in DEFAULT_TOLERANCE[unit]:
            if field in values:
                set_setting(f"tolerance.{unit}.{field}", values[field])


def parse_float(raw):
    if raw is None:
        return None, "Informe um valor"
    text = str(raw).strip().replace(",", ".")
    if not text:
        return None, "Informe um valor"
    try:
        value = float(text)
    except ValueError:
        return None, "Valor numerico invalido"
    if not math.isfinite(value):
        return None, "Valor numerico invalido"
    return value, None


def parse_quantity(raw, allow_empty=False):
    if raw is None or str(raw).strip() == "":
        if allow_empty:
            return None, None
        return None, "Informe a quantidade"
    value, error = parse_float(raw)
    if error:
        return None, error
    if value < 0:
        return None, "A quantidade nao pode ser negativa"
    return round(value, 3), None


def classify(od_quantity, quantity, unit, tolerance=None):
    """Compara a contagem atual com a do dia anterior respeitando a unidade."""
    if quantity is None:
        return {"status": "pending", "diff": None, "pct": None}
    if od_quantity is None:
        return {"status": "first", "diff": None, "pct": None}

    tolerance = tolerance or get_tolerance()
    limits = tolerance.get(unit) or DEFAULT_TOLERANCE["UN"]

    diff = round(quantity - od_quantity, 3)
    if od_quantity == 0:
        pct = 100.0 if diff else 0.0
    else:
        pct = round(abs(diff) / abs(od_quantity) * 100, 1)

    if abs(diff) <= limits["min_diff"]:
        status = "normal"
    elif diff < 0 and pct > limits["waste_pct"]:
        status = "waste"
    elif diff > 0 and pct > limits["surplus_pct"]:
        status = "surplus"
    else:
        status = "normal"

    return {"status": status, "diff": diff, "pct": pct}


def iso(value):
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def serialize_product(product, day=None, tolerance=None):
    day = day or current_count_date()
    variation = classify(product.od_quantity, product.quantity, product.unit, tolerance)
    return {
        "id": product.id,
        "name": product.name,
        "unit": product.unit,
        "repeat": product.repeat,
        "quantity": product.quantity,
        "od_quantity": product.od_quantity,
        "updated_at": iso(product.updated_at),
        "on_system": product.on_system,
        "due_today": is_due(product.repeat, day),
        "variation": variation,
    }


def closing_summary(closing):
    return {
        "id": closing.id,
        "count_date": closing.count_date.isoformat(),
        "closed_at": iso(closing.closed_at),
        "status": closing.status,
        "products_count": closing.products_count,
        "waste_count": closing.waste_count,
        "surplus_count": closing.surplus_count,
    }


def serialize_item(item):
    return {
        "id": item.id,
        "product_id": item.product_id,
        "product_name": item.product_name,
        "unit": item.unit,
        "repeat": item.repeat,
        "od_quantity": item.od_quantity,
        "quantity": item.quantity,
        "difference": item.difference,
        "difference_pct": item.difference_pct,
        "classification": item.classification,
    }


def serialize_correction(correction):
    return {
        "id": correction.id,
        "closing_id": correction.closing_id,
        "product_id": correction.product_id,
        "product_name": correction.product_name,
        "quantity": correction.quantity,
        "reason": correction.reason,
        "created_at": iso(correction.created_at),
    }


def serialize_closing(closing, with_items=False, with_corrections=False):
    data = closing_summary(closing)
    try:
        data["tolerance"] = json.loads(closing.tolerance_json or "{}")
    except ValueError:
        data["tolerance"] = {}
    if with_items:
        data["items"] = [serialize_item(item) for item in closing.items]
    if with_corrections:
        data["corrections"] = [
            serialize_correction(correction) for correction in closing.corrections
        ]
    return data


def active_closing(day=None):
    from models.counting import Closing

    day = day or current_count_date()
    return Closing.query.filter_by(count_date=day).first()


def close_day(day=None, tolerance=None):
    """Fecha o dia em uma unica transacao SQLite (snapshot imutavel)."""
    from models.counting import Closing, ClosingItem
    from sqlalchemy.exc import IntegrityError

    day = day or current_count_date()

    if active_closing(day):
        raise ClosingError("A contagem deste dia ja foi finalizada.", 409)

    products = due_products(day)
    if not products:
        raise ClosingError("Nao ha produtos para contabilizar neste dia.")

    missing = [product.name for product in products if product.quantity is None]
    if missing:
        preview = ", ".join(missing[:5])
        if len(missing) > 5:
            preview += "..."
        raise ClosingError(
            f"Preencha a quantidade de todos os produtos antes de finalizar. "
            f"Pendentes: {preview}"
        )

    tolerance = tolerance or get_tolerance()

    variations = [
        (
            product,
            classify(
                product.od_quantity, product.quantity, product.unit, tolerance
            ),
        )
        for product in products
    ]
    waste_count = sum(
        1 for _, variation in variations if variation["status"] == "waste"
    )
    surplus_count = sum(
        1 for _, variation in variations if variation["status"] == "surplus"
    )

    try:
        closing = Closing(
            count_date=day,
            tolerance_json=json.dumps(tolerance, sort_keys=True),
            products_count=len(products),
            waste_count=waste_count,
            surplus_count=surplus_count,
        )
        db.session.add(closing)
        db.session.flush()

        for product, variation in variations:
            db.session.add(
                ClosingItem(
                    closing_id=closing.id,
                    product_id=product.id,
                    product_name=product.name,
                    unit=product.unit,
                    repeat=product.repeat,
                    od_quantity=product.od_quantity,
                    quantity=product.quantity,
                    difference=variation["diff"],
                    difference_pct=variation["pct"],
                    classification=variation["status"],
                )
            )

        # Prepara o proximo ciclo com os valores do fechamento
        for product in products:
            product.od_quantity = product.quantity
            product.quantity = None

        db.session.commit()
        return closing
    except IntegrityError:
        db.session.rollback()
        raise ClosingError("A contagem deste dia ja foi finalizada.", 409)
    except ClosingError:
        db.session.rollback()
        raise
    except Exception:
        db.session.rollback()
        raise


def add_correction(closing, product_id, quantity, reason=None):
    """Registra correcao como novo evento, sem tocar no fechamento original."""
    from models.counting import Correction

    item = next(
        (row for row in closing.items if row.product_id == product_id), None
    )
    if item is None:
        raise ClosingError("Produto nao faz parte deste fechamento.")

    correction = Correction(
        closing_id=closing.id,
        product_id=item.product_id,
        product_name=item.product_name,
        quantity=quantity,
        reason=(reason or "").strip() or None,
    )
    db.session.add(correction)
    db.session.commit()
    return correction
