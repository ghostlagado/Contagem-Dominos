from flask import Blueprint, jsonify

from models.counting import Closing
from models.product import Product
from utils.counting import (
    WEEKDAYS,
    ClosingError,
    close_cycle,
    current_count_date,
    current_cycle,
    cycle_tolerance,
    get_tolerance,
    is_sunday,
    next_cycle_type,
    open_cycle,
    parse_grams,
    parse_quantity,
    products_for_cycle,
    serialize_cycle,
    serialize_product,
    weekly_available,
)
from utils.db import db
from utils.http import payload
from utils.infos import BadRequest, Conflict, NotFound
from utils.realtime import emit_state

from sqlalchemy import update

# Blueprint da contagem
count_bp = Blueprint("Contagem", __name__)


def _lock_open_cycle(cycle):
    """Garante que o ciclo ainda esta aberto e serializa escritas concorrentes."""
    result = db.session.execute(
        update(Closing)
        .where(Closing.id == cycle.id, Closing.status == "open")
        .values(status="open")
    )
    if result.rowcount != 1:
        db.session.rollback()
        raise ClosingError(
            "Este fechamento ja foi finalizado e nao pode ser alterado.", 409
        )


@count_bp.get("")
def info():
    today = current_count_date()
    cycle = current_cycle()
    day = cycle.operational_date if cycle else today
    tolerance = get_tolerance()
    cycle_limits = cycle_tolerance(cycle) if cycle else tolerance
    products = products_for_cycle(cycle) if cycle else []
    counted = sum(1 for product in products if product.quantity is not None)
    last = (
        Closing.query.filter_by(status="closed")
        .order_by(Closing.finished_at.desc(), Closing.id.desc())
        .first()
    )
    hidden_weekly = 0
    if cycle is None or cycle.type == "daily":
        visible_ids = {product.id for product in products}
        hidden_weekly = sum(
            1
            for product in Product.query.filter_by(repeat="weekly").all()
            if product.id not in visible_ids
        )

    return jsonify({
        "date": day.isoformat(),
        "today": today.isoformat(),
        "weekday": WEEKDAYS[day.weekday()],
        "is_sunday": is_sunday(day),
        "cycle": serialize_cycle(cycle) if cycle else None,
        "can_open": cycle is None,
        "next_type": next_cycle_type(today) if cycle is None else None,
        "weekly_available": (
            weekly_available(today) if cycle is None else False
        ),
        "last_closing": serialize_cycle(last) if last else None,
        "tolerance": cycle_limits,
        "settings_tolerance": tolerance,
        "products": [
            serialize_product(item, day, cycle_limits) for item in products
        ],
        "stats": {
            "total": len(products),
            "counted": counted,
            "pending": len(products) - counted,
            "daily": sum(1 for item in products if item.repeat == "daily"),
            "weekly": sum(1 for item in products if item.repeat == "weekly"),
        },
        "hidden_weekly": hidden_weekly,
    }), 200


@count_bp.post("/open")
def open_cycle_route():
    data = payload()
    requested = data.get("type") if "type" in data else None

    try:
        cycle = open_cycle(requested)
    except ClosingError as error:
        if error.status == 409:
            return Conflict(error.message)
        return BadRequest(error.message)

    emit_state(
        ["count", "calc"],
        "cycle-opened",
        cycle_id=cycle.id,
        operational_date=cycle.operational_date.isoformat(),
        cycle_type=cycle.type,
    )
    return jsonify({
        "ok": True,
        "msg": "Fechamento aberto com sucesso",
        "status": "Created",
        "cycle": serialize_cycle(cycle),
    }), 201


@count_bp.patch("/item/<int:product_id>")
def update_item(product_id):
    cycle = current_cycle()
    if cycle is None:
        return Conflict("Nao existe fechamento aberto para alterar a contagem.")

    try:
        _lock_open_cycle(cycle)
    except ClosingError as error:
        return Conflict(error.message)

    product = db.session.get(Product, product_id)
    if product is None:
        return NotFound("Produto nao encontrado.")
    visible = {item.id for item in products_for_cycle(cycle)}
    if product.id not in visible:
        return BadRequest("Este produto nao faz parte do fechamento atual.")

    data = payload()
    if "quantity" not in data and "grams" not in data:
        return BadRequest("Informe a quantidade ou a gramagem.")

    if "quantity" in data:
        quantity, error = parse_quantity(data.get("quantity"), allow_empty=True)
        if error:
            return BadRequest(error)
        product.quantity = quantity

    if "grams" in data:
        grams, error = parse_grams(data.get("grams"))
        if error:
            return BadRequest(error)
        product.grams = grams

    db.session.commit()

    emit_state(
        ["count", "calc"],
        "count-updated",
        product_id=product.id,
        cycle_id=cycle.id,
    )

    tolerance = cycle_tolerance(cycle)
    return jsonify({
        "ok": True,
        "msg": "Quantidade registrada",
        "status": "Success",
        "product": serialize_product(product, cycle.operational_date, tolerance),
    }), 200


@count_bp.post("/close")
def close():
    data = payload()
    confirmed = str(data.get("confirm", "")).strip().lower()
    if confirmed not in ("true", "1", "yes", "sim"):
        return BadRequest("Confirmacao obrigatoria para finalizar o dia.")

    try:
        cycle = close_cycle()
    except ClosingError as error:
        if error.status == 409:
            return Conflict(error.message)
        return BadRequest(error.message)

    emit_state(
        ["count", "calc", "history", "reports"],
        "cycle-closed",
        cycle_id=cycle.id,
        operational_date=cycle.operational_date.isoformat(),
        cycle_type=cycle.type,
    )
    return jsonify({
        "ok": True,
        "msg": "Fechamento finalizado com sucesso",
        "status": "Created",
        "closing": serialize_cycle(cycle),
    }), 201