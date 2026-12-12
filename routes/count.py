from flask import Blueprint, jsonify, request as rq

from models.product import Product
from utils.counting import (
    WEEKDAYS,
    ClosingError,
    active_closing,
    close_day,
    current_count_date,
    due_products,
    get_tolerance,
    is_due,
    is_sunday,
    parse_grams,
    parse_quantity,
    serialize_product,
)
from utils.db import db
from utils.http import payload
from utils.infos import BadRequest, Conflict, NotFound

count_bp = Blueprint("Contagem", __name__)


@count_bp.get("")
def info():
    day = current_count_date()
    tolerance = get_tolerance()
    closing = active_closing(day)
    products = due_products(day)
    counted = sum(1 for product in products if product.quantity is not None)

    return jsonify({
        "date": day.isoformat(),
        "weekday": WEEKDAYS[day.weekday()],
        "is_sunday": is_sunday(day),
        "closed": closing is not None,
        "closing_id": closing.id if closing else None,
        "tolerance": tolerance,
        "products": [serialize_product(item, day, tolerance) for item in products],
        "stats": {
            "total": len(products),
            "counted": counted,
            "pending": len(products) - counted,
            "daily": sum(1 for item in products if item.repeat == "daily"),
            "weekly": sum(1 for item in products if item.repeat == "weekly"),
        },
        "hidden_weekly": 0 if is_sunday(day) else Product.query.filter_by(
            repeat="weekly"
        ).count(),
    }), 200


@count_bp.patch("/item/<int:product_id>")
def update_item(product_id):
    day = current_count_date()
    if active_closing(day):
        return Conflict(
            "A contagem de hoje ja foi finalizada e nao pode ser alterada."
        )

    product = db.session.get(Product, product_id)
    if product is None:
        return NotFound("Produto nao encontrado.")
    if not is_due(product.repeat, day):
        return BadRequest("Este produto nao faz parte da contagem de hoje.")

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

    tolerance = get_tolerance()
    return jsonify({
        "ok": True,
        "msg": "Quantidade registrada",
        "status": "Success",
        "product": serialize_product(product, day, tolerance),
    }), 200


@count_bp.post("/close")
def close():
    data = payload()
    confirmed = str(data.get("confirm", "")).strip().lower()
    if confirmed not in ("true", "1", "yes", "sim"):
        return BadRequest("Confirmacao obrigatoria para finalizar o dia.")

    try:
        closing = close_day()
    except ClosingError as error:
        if error.status == 409:
            return Conflict(error.message)
        return BadRequest(error.message)

    return jsonify({
        "ok": True,
        "msg": "Dia finalizado com sucesso",
        "status": "Created",
        "closing": {
            "id": closing.id,
            "count_date": closing.count_date.isoformat(),
            "products_count": closing.products_count,
        },
    }), 201
