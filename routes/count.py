from flask import Blueprint, jsonify

from services.authorization import permission_required
from services.closing import ClosingService
from services.consumption import get_default_pct
from services.counting import CountingService
from services.stock import OrderVolumeService, StockError
from utils.counting import ClosingError, current_count_date, current_cycle, serialize_cycle
from utils.http import payload
from utils.infos import BadRequest, Conflict, NotFound
from utils.realtime import emit_state

count_bp = Blueprint("Contagem", __name__)


@count_bp.get("")
@permission_required("count.view")
def info():
    return jsonify(CountingService().info()), 200


@count_bp.post("/open")
@permission_required("count.edit")
def open_cycle_route():
    data = payload()
    requested = data.get("type") if "type" in data else None
    try:
        cycle = ClosingService.open(requested)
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
@permission_required("count.edit")
def update_item(product_id):
    try:
        product = CountingService().update_item(product_id, payload())
    except ClosingError as error:
        if error.status == 404:
            return NotFound(error.message)
        if error.status == 409:
            return Conflict(error.message)
        return BadRequest(error.message)

    cycle = current_cycle()
    emit_state(
        ["count", "calc"],
        "count-updated",
        product_id=product["id"],
        cycle_id=cycle.id if cycle else None,
    )
    return jsonify({
        "ok": True,
        "msg": "Quantidade registrada",
        "status": "Success",
        "product": product,
    }), 200


@count_bp.get("/orders")
@permission_required("count.view")
def get_orders():
    day = current_count_date()
    return jsonify({
        "ok": True,
        "date": day.isoformat(),
        "orders_quantity": OrderVolumeService().get(day),
        "default_pct": get_default_pct(),
    }), 200


@count_bp.post("/orders")
@permission_required("count.edit")
def set_orders():
    data = payload()
    if "orders" not in data:
        return BadRequest("Informe a quantidade de pedidos.")
    day = current_count_date()
    requested_day = str(data.get("date") or "").strip()
    if requested_day and requested_day != day.isoformat():
        return BadRequest(
            "A quantidade de pedidos so pode ser alterada na data operacional atual."
        )
    cycle = current_cycle()
    if cycle is None:
        return Conflict(
            "Abra a contagem do dia antes de informar a quantidade de pedidos."
        )
    try:
        orders = OrderVolumeService().set(data.get("orders"), day)
    except StockError as error:
        if error.status == 409:
            return Conflict(error.message)
        return BadRequest(error.message)

    emit_state(
        ["count", "calc", "dashboard"],
        "orders-updated",
        operational_date=day.isoformat(),
        orders_quantity=orders,
        cycle_id=cycle.id,
    )
    return jsonify({
        "ok": True,
        "msg": "Quantidade de pedidos registrada",
        "status": "Success",
        "orders_quantity": orders,
        "default_pct": get_default_pct(),
    }), 200


@count_bp.post("/close")
@permission_required("count.edit")
def close():
    data = payload()
    confirmed = str(data.get("confirm", "")).strip().lower()
    if confirmed not in ("true", "1", "yes", "sim"):
        return BadRequest("Confirmacao obrigatoria para finalizar o dia.")

    try:
        cycle = ClosingService.close_current()
    except ClosingError as error:
        if error.status == 409:
            return Conflict(error.message)
        return BadRequest(error.message)

    emit_state(
        ["count", "calc", "history", "reports", "stock", "dashboard"],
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
