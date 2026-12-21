from flask import Blueprint, jsonify, request

from models.stock import StockEntry
from services.authorization import permission_required
from services.stock import OrderVolumeService, StockEntryService, StockError
from utils.db import db
from utils.http import payload
from utils.infos import BadRequest, Conflict, Created, NotFound
from utils.realtime import emit_state

stock_bp = Blueprint("Estoque", __name__)


@stock_bp.get("/entries")
@permission_required("stock.view")
def list_entries():
    try:
        data = StockEntryService().list(request.args)
    except StockError as error:
        return BadRequest(error.message)
    return jsonify(data), 200


@stock_bp.post("/entries")
@permission_required("stock.create")
def create_entry():
    try:
        entry = StockEntryService().create(payload())
    except StockError as error:
        if error.status == 404:
            return NotFound(error.message)
        if error.status == 409:
            return Conflict(error.message)
        return BadRequest(error.message)

    payload_data = StockEntryService.serialize(entry)
    emit_state(
        ["count", "calc", "stock", "dashboard"],
        "stock-entry-created",
        entry_id=entry.id,
        product_id=entry.product_id,
        closing_id=entry.closing_id,
    )
    response = {
        "ok": True,
        "msg": "Entrada registrada com sucesso",
        "status": "Created",
        "entry": payload_data,
    }
    response.update(payload_data)
    return jsonify(response), 201


@stock_bp.post("/entries/bulk")
@permission_required("stock.create")
def create_bulk_entries():
    try:
        entries = StockEntryService().bulk(payload())
    except StockError as error:
        if error.status == 404:
            return NotFound(error.message)
        if error.status == 409:
            return Conflict(error.message)
        return BadRequest(error.message)

    serialized = [StockEntryService.serialize(entry) for entry in entries]
    closing_ids = {entry.closing_id for entry in entries}
    emit_state(
        ["count", "calc", "stock", "dashboard"],
        "stock-entries-created",
        entry_ids=[entry.id for entry in entries],
        closing_ids=sorted(cid for cid in closing_ids if cid is not None),
        count=len(entries),
    )
    return jsonify({
        "ok": True,
        "msg": f"{len(entries)} entrada(s) registrada(s) com sucesso",
        "status": "Created",
        "created_count": len(entries),
        "entries": serialized,
    }), 201


@stock_bp.get("/entries/<int:entry_id>")
@permission_required("stock.view")
def entry_detail(entry_id):
    entry = db.session.get(StockEntry, entry_id)
    if entry is None:
        return NotFound("Entrada nao encontrada.")
    return jsonify(StockEntryService.serialize(entry)), 200


@stock_bp.delete("/entries/<int:entry_id>")
@permission_required("stock.view")
def block_entry_changes(entry_id):
    entry = db.session.get(StockEntry, entry_id)
    if entry is None:
        return NotFound("Entrada nao encontrada.")
    return Conflict(
        "Movimentacoes de estoque sao imutaveis e nao podem ser removidas."
    )


@stock_bp.put("/entries/<int:entry_id>")
@stock_bp.patch("/entries/<int:entry_id>")
@permission_required("stock.view")
def block_entry_update(entry_id):
    entry = db.session.get(StockEntry, entry_id)
    if entry is None:
        return NotFound("Entrada nao encontrada.")
    return Conflict(
        "Movimentacoes de estoque sao imutaveis e nao podem ser alteradas."
    )


@stock_bp.get("/orders")
@permission_required("stock.view")
def get_orders():
    return jsonify({"orders_quantity": OrderVolumeService().get()}), 200


@stock_bp.post("/orders")
@permission_required("stock.create")
def set_orders():
    data = payload()
    if "orders" not in data:
        return BadRequest("Informe a quantidade de pedidos.")
    try:
        orders = OrderVolumeService().set(data.get("orders"))
    except StockError as error:
        if error.status == 409:
            return Conflict(error.message)
        return BadRequest(error.message)
    emit_state(["count", "calc", "dashboard"], "orders-updated", orders_quantity=orders)
    return jsonify({
        "ok": True,
        "msg": "Quantidade de pedidos registrada",
        "orders_quantity": orders,
    }), 200
