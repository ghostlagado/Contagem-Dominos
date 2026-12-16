from flask import Blueprint, jsonify

from models.counting import Closing
from services.authorization import permission_required
from services.closing import ClosingService
from utils.counting import (
    ClosingError,
    add_correction,
    closing_summary,
    parse_quantity,
    serialize_closing,
    serialize_correction,
)
from utils.db import db
from utils.http import payload
from utils.infos import BadRequest, Conflict, NotFound

history_bp = Blueprint("Historico", __name__)


def _get_closing(closing_id):
    return db.session.get(Closing, closing_id)


@history_bp.get("")
@permission_required("history.view")
def list_closings():
    closings = (
        Closing.query.filter_by(status="closed")
        .order_by(
            Closing.operational_date.desc(),
            Closing.finished_at.desc(),
            Closing.id.desc(),
        )
        .all()
    )
    return jsonify([closing_summary(item) for item in closings]), 200


@history_bp.get("/<int:closing_id>")
@permission_required("history.view")
def detail(closing_id):
    closing = _get_closing(closing_id)
    if closing is None:
        return NotFound("Fechamento nao encontrado.")
    if closing.status != "closed":
        return Conflict("Este fechamento ainda esta aberto e nao pode ser consultado.")
    return jsonify(
        serialize_closing(closing, with_items=True, with_corrections=True)
    ), 200


@history_bp.post("/<int:closing_id>/corrections")
@permission_required("history.correct")
def create_correction(closing_id):
    closing = _get_closing(closing_id)
    if closing is None:
        return NotFound("Fechamento nao encontrado.")

    data = payload()
    try:
        product_id = int(data.get("product_id"))
    except (TypeError, ValueError):
        return BadRequest("Informe o produto da correcao.")

    quantity, error = parse_quantity(data.get("quantity"))
    if error:
        return BadRequest(error)

    try:
        correction = ClosingService.add_correction(
            closing, product_id, quantity, data.get("reason")
        )
    except ClosingError as failure:
        return BadRequest(failure.message)

    return jsonify({
        "ok": True,
        "msg": "Correcao registrada como novo evento",
        "status": "Created",
        "correction": serialize_correction(correction),
    }), 201
