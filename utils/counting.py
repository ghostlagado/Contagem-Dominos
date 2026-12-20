"""Regras de contagem compartilhadas entre as rotas e as validacoes."""

import json
import os
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from sqlalchemy import update

from services.consumption import ConsumptionAnalysisService
from utils.db import db

UNITS = ("KG", "UN")
REPEATS = ("daily", "weekly")
CYCLE_TYPES = ("daily", "weekly")

THOUSANDTH = Decimal("0.001")
TENTH = Decimal("0.1")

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

CUTOFF_KEY = "cycle.cutoff"


class ClosingError(Exception):
    """Erro de dominio do fechamento diario."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def parse_cutoff(raw):
    """Converte HH:MM em time. Vazio significa sem virada operacional."""
    text = str(raw or "").strip()
    if not text:
        return None, None
    parts = text.split(":")
    if len(parts) != 2:
        return None, "Horario de virada invalido. Use HH:MM."
    try:
        hour, minute = int(parts[0]), int(parts[1])
    except ValueError:
        return None, "Horario de virada invalido. Use HH:MM."
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None, "Horario de virada invalido. Use HH:MM."
    return time(hour, minute), None


def get_cutoff():
    from models.setting import Setting

    item = db.session.get(Setting, CUTOFF_KEY)
    if item is None:
        return None
    cutoff, _ = parse_cutoff(item.value)
    return cutoff


def operational_date_for(now, cutoff):
    """Data operacional conforme horario de virada configurado."""
    if cutoff is None:
        return now.date()
    if now.time() < cutoff:
        return (now - timedelta(days=1)).date()
    return now.date()


def current_count_date():
    """Data operacional atual. COUNT_DATE permite simular o dia em testes."""
    raw = os.getenv("COUNT_DATE", "").strip()
    if raw:
        try:
            return date.fromisoformat(raw)
        except ValueError:
            pass
    try:
        cutoff = get_cutoff()
    except RuntimeError:
        cutoff = None
    return operational_date_for(datetime.now(), cutoff)


def is_sunday(day):
    return day.weekday() == 6


def is_due(repeat, day):
    """daily: todos os dias; weekly: exclusivamente aos domingos."""
    if repeat == "daily":
        return True
    return repeat == "weekly" and is_sunday(day)


def due_products(day=None):
    """Produtos diarios elegiveis para um ciclo diario."""
    from models.product import Product

    day = day or current_count_date()
    products = Product.query.order_by(Product.name.asc()).all()
    return [product for product in products if is_due(product.repeat, day)]


def products_for_cycle(cycle):
    """Produtos elegiveis: diario inclui only daily; semanal inclui semanais."""
    from models.product import Product

    products = Product.query.order_by(Product.name.asc()).all()
    if cycle.type == "daily":
        return [product for product in products if product.repeat == "daily"]
    return [
        product
        for product in products
        if is_due(product.repeat, cycle.operational_date)
    ]


def current_cycle():
    from models.counting import Closing

    return Closing.query.filter_by(status="open").first()


def weekly_exists(day):
    from models.counting import Closing

    return (
        Closing.query.filter_by(type="weekly", operational_date=day).first()
        is not None
    )


def weekly_available(day):
    return is_sunday(day) and not weekly_exists(day)


def next_cycle_type(day):
    return "weekly" if weekly_available(day) else "daily"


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
        value = Decimal(text)
    except InvalidOperation:
        return None, "Valor numerico invalido"
    if not value.is_finite():
        return None, "Valor numerico invalido"
    return float(value), None


def _parse_decimal(raw, label):
    if raw is None or str(raw).strip() == "":
        return None, f"Informe {label}"
    text = str(raw).strip().replace(",", ".")
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None, "Valor numerico invalido"
    if not value.is_finite():
        return None, "Valor numerico invalido"
    return value, None


def parse_quantity(raw, allow_empty=False):
    if raw is None or str(raw).strip() == "":
        if allow_empty:
            return None, None
        return None, "Informe a quantidade"
    value, error = _parse_decimal(raw, "a quantidade")
    if error:
        return None, error
    if value < 0:
        return None, "A quantidade nao pode ser negativa"
    rounded = value.quantize(THOUSANDTH, rounding=ROUND_HALF_UP)
    return float(rounded), None


def parse_grams(raw):
    """Gramagem livre: qualquer valor positivo, inteiro ou decimal."""
    if raw is None or str(raw).strip() == "":
        return None, None
    value, error = _parse_decimal(raw, "a gramagem")
    if error:
        return None, error
    if value < 0:
        return None, "A gramagem nao pode ser negativa"
    return float(value), None


def consolidated_quantity(quantity, grams, unit):
    """Consolida respeitando a unidade: KG soma gramas, UN mantem unidades."""
    if quantity is None:
        return None
    total = Decimal(str(quantity))
    if unit == "KG":
        total += Decimal(str(grams or 0)) / Decimal(1000)
    return float(total.quantize(THOUSANDTH, rounding=ROUND_HALF_UP))


def _stock_difference_pct(stock_variation, available):
    diff = Decimal(str(stock_variation)) if stock_variation is not None else None
    base = Decimal(str(available)) if available is not None else None
    if diff is None or base is None:
        return None
    if base == 0:
        return float(Decimal("100")) if diff else 0.0
    return float(
        (abs(diff) / abs(base) * 100).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
    )


def iso(value):
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def serialize_product(product, day=None, tolerance=None, analysis=None):
    day = day or current_count_date()
    consolidated = consolidated_quantity(
        product.quantity, product.grams, product.unit
    )
    if analysis is None:
        analysis = ConsumptionAnalysisService.analyze(
            product.od_quantity,
            0,
            consolidated,
            orders_quantity=None,
            consumption_reference=product.consumption_per_order,
            unit=product.unit,
            tolerance=tolerance,
        )
    data = {
        "id": product.id,
        "name": product.name,
        "unit": product.unit,
        "repeat": product.repeat,
        "category": product.category,
        "consumption_per_order": product.consumption_per_order,
        "quantity": product.quantity,
        "grams": product.grams,
        "consolidated": consolidated,
        "physical_balance": consolidated,
        "od_quantity": product.od_quantity,
        "updated_at": iso(product.updated_at),
        "on_system": product.on_system,
        "due_today": is_due(product.repeat, day),
        "variation": analysis["variation"],
        "entries_quantity": analysis["entries_quantity"],
        "available_quantity": analysis["available_quantity"],
        "real_consumption": analysis["real_consumption"],
        "expected_consumption": analysis["expected_consumption"],
        "expected_final_balance": analysis["expected_final_balance"],
        "orders_quantity": analysis["orders_quantity"],
        "consumption_reference": analysis["consumption_reference"],
        "consumption_source": analysis["consumption_source"],
        "variation_quantity": analysis["variation_quantity"],
        "variation_pct": analysis["variation_pct"],
        "stock_variation": analysis["stock_variation"],
        "waste_quantity": analysis["waste_quantity"],
        "waste_pct": analysis["waste_pct"],
        "surplus_quantity": analysis["surplus_quantity"],
        "surplus_pct": analysis["surplus_pct"],
        "deviation_abs": analysis["deviation_abs"],
        "deviation_pct": analysis["deviation_pct"],
        "surplus_estimated": analysis["surplus_estimated"],
        "waste_estimated": analysis["waste_estimated"],
    }
    return data


def serialize_cycle(cycle, with_tolerance=True):
    waste_count = cycle.waste_count
    surplus_count = cycle.surplus_count
    if cycle.status == "closed" and cycle.items:
        tolerance = cycle_tolerance(cycle)
        items = [serialize_item(item, tolerance) for item in cycle.items]
        if any(item["analysis_available"] for item in items):
            waste_count = sum(
                1 for item in items if item["classification"] == "waste"
            )
            surplus_count = sum(
                1 for item in items if item["classification"] == "surplus"
            )
    data = {
        "id": cycle.id,
        "type": cycle.type,
        "operational_date": cycle.operational_date.isoformat(),
        "started_at": iso(cycle.started_at),
        "finished_at": iso(cycle.finished_at),
        "status": cycle.status,
        "products_count": cycle.products_count,
        "waste_count": waste_count,
        "surplus_count": surplus_count,
        "orders_quantity": cycle.orders_quantity,
        "default_pct": cycle.default_pct,
        "entries_count": cycle.entries_count,
    }
    if with_tolerance:
        try:
            data["tolerance"] = json.loads(cycle.tolerance_json or "{}")
        except ValueError:
            data["tolerance"] = {}
    return data


def closing_summary(cycle):
    return serialize_cycle(cycle)


def serialize_item(item, tolerance=None):
    # Fechamentos antigos nao possuem gramagem/consolidado: usa a quantidade
    consolidated = (
        item.consolidated if item.consolidated is not None else item.quantity
    )
    snapshot = {
        "od_quantity": item.od_quantity,
        "quantity": item.quantity,
        "consolidated": consolidated,
        "entries_quantity": item.entries_quantity,
        "available_quantity": item.available_quantity,
        "orders_quantity": item.orders_quantity,
        "consumption_reference": item.consumption_reference,
        "expected_consumption": item.expected_consumption,
        "real_consumption": item.real_consumption,
        "consumption_source": item.consumption_source,
        "deviation_abs": item.deviation_abs,
        "deviation_pct": item.deviation_pct,
        "surplus_estimated": item.surplus_estimated,
        "waste_estimated": item.waste_estimated,
        "waste_pct": item.waste_pct,
        "surplus_pct": item.surplus_pct,
        "expected_final_balance": item.expected_final_balance,
    }
    derived = ConsumptionAnalysisService.from_snapshot(
        snapshot, item.unit, tolerance
    )
    return {
        "id": item.id,
        "product_id": item.product_id,
        "product_name": item.product_name,
        "unit": item.unit,
        "repeat": item.repeat,
        "od_quantity": item.od_quantity,
        "quantity": item.quantity,
        "grams": item.grams,
        "consolidated": consolidated,
        "physical_balance": consolidated,
        "difference": item.difference,
        "difference_pct": item.difference_pct,
        "classification": derived["variation"]["status"],
        "entries_quantity": derived["entries_quantity"],
        "available_quantity": derived["available_quantity"],
        "orders_quantity": derived["orders_quantity"],
        "consumption_reference": derived["consumption_reference"],
        "expected_consumption": derived["expected_consumption"],
        "real_consumption": derived["real_consumption"],
        "consumption_source": derived["consumption_source"],
        "expected_final_balance": derived["expected_final_balance"],
        "stock_variation": derived["stock_variation"],
        "variation_quantity": derived["variation_quantity"],
        "variation_pct": derived["variation_pct"],
        "waste_quantity": derived["waste_quantity"],
        "waste_pct": derived["waste_pct"],
        "surplus_quantity": derived["surplus_quantity"],
        "surplus_pct": derived["surplus_pct"],
        "deviation_abs": derived["deviation_abs"],
        "deviation_pct": derived["deviation_pct"],
        "surplus_estimated": derived["surplus_estimated"],
        "waste_estimated": derived["waste_estimated"],
        "variation": derived["variation"],
        "analysis_available": derived["analysis_available"],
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


def serialize_closing(cycle, with_items=False, with_corrections=False):
    data = serialize_cycle(cycle)
    if with_items:
        tolerance = cycle_tolerance(cycle)
        data["items"] = [serialize_item(item, tolerance) for item in cycle.items]
    if with_corrections:
        data["corrections"] = [
            serialize_correction(correction)
            for correction in cycle.corrections
        ]
    return data


def cycle_tolerance(cycle):
    try:
        parsed = json.loads(cycle.tolerance_json or "{}")
    except ValueError:
        parsed = {}
    return parsed if parsed else get_tolerance()


def open_cycle(requested_type=None, user_id=None):
    """Abre um novo ciclo respeitando as regras diaria/semanal."""
    from models.counting import Closing
    from sqlalchemy.exc import IntegrityError

    day = current_count_date()
    requested = (requested_type or "").strip().lower() or None
    if requested is not None and requested not in CYCLE_TYPES:
        raise ClosingError("Tipo de fechamento invalido. Use daily ou weekly.")

    if current_cycle() is not None:
        raise ClosingError("Ja existe um fechamento aberto.", 409)

    has_weekly = weekly_exists(day)
    cycle_type = requested or (
        "weekly" if is_sunday(day) and not has_weekly else "daily"
    )

    if cycle_type == "weekly":
        if not is_sunday(day):
            raise ClosingError(
                "O fechamento semanal so pode ser aberto aos domingos."
            )
        if has_weekly:
            raise ClosingError(
                "O fechamento semanal deste domingo ja foi realizado.", 409
            )

    cycle = Closing(
        type=cycle_type,
        operational_date=day,
        status="open",
        tolerance_json=json.dumps(get_tolerance(), sort_keys=True),
        opened_by_id=user_id,
    )
    db.session.add(cycle)
    try:
        db.session.flush()
        # Entradas registradas antes da abertura do ciclo passam a integrar o ciclo do dia
        from models.stock import StockEntry

        db.session.execute(
            update(StockEntry)
            .where(
                StockEntry.closing_id.is_(None),
                StockEntry.operational_date == day,
            )
            .values(closing_id=cycle.id)
        )
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise ClosingError(
            "Nao foi possivel abrir o fechamento. Atualize a tela e tente novamente.",
            409,
        )
    return cycle


def close_cycle(user_id=None):
    """Fecha o ciclo aberto em uma unica transacao SQLite (snapshot imutavel)."""
    from models.counting import Closing, ClosingItem
    from sqlalchemy.exc import IntegrityError, OperationalError

    cycle = current_cycle()
    if cycle is None:
        raise ClosingError("Nao existe fechamento aberto para finalizar.", 409)

    try:
        # Serializa o fechamento com edicoes concorrentes antes de ler os saldos
        lock = db.session.execute(
            update(Closing)
            .where(Closing.id == cycle.id, Closing.status == "open")
            .values(status="open")
        )
        if lock.rowcount != 1:
            db.session.rollback()
            raise ClosingError(
                "Este fechamento ja foi finalizado por outra operacao.", 409
            )

        products = products_for_cycle(cycle)
        if not products:
            db.session.rollback()
            raise ClosingError(
                "Nao ha produtos para contabilizar neste fechamento."
            )

        missing = [
            product.name for product in products if product.quantity is None
        ]
        if missing:
            db.session.rollback()
            preview = ", ".join(missing[:5])
            if len(missing) > 5:
                preview += "..."
            raise ClosingError(
                f"Preencha a quantidade de todos os produtos antes de "
                f"finalizar. Pendentes: {preview}"
            )

        tolerance = cycle_tolerance(cycle)

        from models.stock import StockEntry
        from services.inventory import InventoryService

        inventory = InventoryService(cycle)
        entries_map = inventory.entries_map()
        orders = inventory.orders_quantity()
        entries_count = StockEntry.query.filter_by(closing_id=cycle.id).count()

        variations = []
        for product in products:
            consolidated = consolidated_quantity(
                product.quantity, product.grams, product.unit
            )
            entries = entries_map.get(product.id, 0.0)
            analysis = ConsumptionAnalysisService.analyze(
                product.od_quantity,
                entries,
                consolidated,
                orders_quantity=orders,
                consumption_reference=product.consumption_per_order,
                unit=product.unit,
                tolerance=tolerance,
            )
            variations.append((product, consolidated, analysis))
        waste_count = sum(
            1
            for _, _, analysis in variations
            if analysis["variation"]["status"] == "waste"
        )
        surplus_count = sum(
            1
            for _, _, analysis in variations
            if analysis["variation"]["status"] == "surplus"
        )

        finished_at = datetime.now(timezone.utc)
        transition = db.session.execute(
            update(Closing)
            .where(Closing.id == cycle.id, Closing.status == "open")
            .values(
                status="closed",
                finished_at=finished_at,
                products_count=len(products),
                waste_count=waste_count,
                surplus_count=surplus_count,
                orders_quantity=orders,
                default_pct=None,
                entries_count=entries_count,
                closed_by_id=user_id,
            )
        )
        if transition.rowcount != 1:
            db.session.rollback()
            raise ClosingError(
                "Este fechamento ja foi finalizado por outra operacao.", 409
            )

        for product, consolidated, analysis in variations:
            db.session.add(
                ClosingItem(
                    closing_id=cycle.id,
                    product_id=product.id,
                    product_name=product.name,
                    unit=product.unit,
                    repeat=product.repeat,
                    od_quantity=product.od_quantity,
                    quantity=product.quantity,
                    grams=product.grams,
                    consolidated=consolidated,
                    difference=analysis["stock_variation"],
                    difference_pct=_stock_difference_pct(
                        analysis["stock_variation"],
                        analysis["available_quantity"],
                    ),
                    classification=analysis["variation"]["status"],
                    entries_quantity=analysis["entries_quantity"],
                    available_quantity=analysis["available_quantity"],
                    orders_quantity=analysis["orders_quantity"],
                    consumption_reference=analysis["consumption_reference"],
                    expected_consumption=analysis["expected_consumption"],
                    real_consumption=analysis["real_consumption"],
                    consumption_source=analysis["consumption_source"],
                    deviation_abs=analysis["deviation_abs"],
                    deviation_pct=analysis["deviation_pct"],
                    surplus_estimated=analysis["surplus_estimated"],
                    waste_estimated=analysis["waste_estimated"],
                    waste_pct=analysis["waste_pct"],
                    surplus_pct=analysis["surplus_pct"],
                    expected_final_balance=analysis["expected_final_balance"],
                )
            )

        # Prepara o proximo ciclo com os valores consolidados do fechamento
        for product, consolidated, _ in variations:
            product.od_quantity = consolidated
            product.quantity = None
            product.grams = None

        db.session.commit()
        db.session.refresh(cycle)
        return cycle
    except ClosingError:
        db.session.rollback()
        raise
    except IntegrityError:
        db.session.rollback()
        raise ClosingError(
            "Este fechamento ja foi finalizado por outra operacao.", 409
        )
    except OperationalError:
        db.session.rollback()
        raise ClosingError(
            "Conflito ao finalizar o fechamento. Tente novamente.", 409
        )
    except Exception:
        db.session.rollback()
        raise


def add_correction(cycle, product_id, quantity, reason=None, user_id=None):
    """Registra correcao como novo evento, sem tocar no fechamento original."""
    from models.counting import Correction

    if cycle.status != "closed":
        raise ClosingError("Fechamento ainda aberto: correcoes nao permitidas.")

    item = next(
        (row for row in cycle.items if row.product_id == product_id), None
    )
    if item is None:
        raise ClosingError("Produto nao faz parte deste fechamento.")

    correction = Correction(
        closing_id=cycle.id,
        product_id=item.product_id,
        product_name=item.product_name,
        quantity=quantity,
        reason=(reason or "").strip() or None,
        created_by_id=user_id,
    )
    db.session.add(correction)
    db.session.commit()
    return correction