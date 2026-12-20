from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from flask import Blueprint, jsonify, request as rq
from sqlalchemy import func

from models.counting import ClosingItem
from models.product import Product
from models.stock import StockEntry
from services.authorization import permission_required
from utils.counting import (
    REPEATS,
    UNITS,
    current_count_date,
    get_tolerance,
    parse_quantity,
    serialize_product,
)
from utils.db import db
from utils.http import payload
from utils.infos import BadRequest, Conflict, Created, NotFound, Success

# Blueprint dos produtos
products_bp = Blueprint("Produtos", __name__)


def _find(ident):
    if not ident:
        return None
    try:
        return db.session.get(Product, int(ident))
    except (TypeError, ValueError):
        return None


def _parse_category(raw):
    if raw is None:
        return None, None
    text = str(raw).strip()
    if len(text) > 60:
        return None, "A categoria deve ter no maximo 60 caracteres."
    return text or None, None


def _parse_consumption_reference(raw):
    """Referencia de consumo por pedido na unidade do produto (opcional)."""
    if raw is None or str(raw).strip() == "":
        return None, None
    text = str(raw).strip().replace(",", ".")
    try:
        value = Decimal(text)
    except (InvalidOperation, ValueError):
        return None, "Referencia de consumo por pedido invalida."
    if not value.is_finite():
        return None, "Referencia de consumo por pedido invalida."
    if value < 0:
        return None, "A referencia de consumo nao pode ser negativa."
    if value > 1_000_000:
        return None, "Referencia de consumo acima do limite permitido."
    rounded = value.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    return float(rounded), None


@products_bp.get("")
@permission_required("products.view")
def get():
    query = Product.query
    term = (rq.args.get("q") or "").strip().lower()
    if term:
        query = query.filter(func.lower(Product.name).like(f"%{term}%"))

    products = query.order_by(Product.name.asc()).all()
    day = current_count_date()
    tolerance = get_tolerance()
    return jsonify([serialize_product(item, day, tolerance) for item in products]), 200


@products_bp.post("")
@permission_required("products.manage")
def create():
    data = payload()
    name = str(data.get("name") or "").strip()
    unit = str(data.get("unit") or "").strip().upper()
    repeat = str(data.get("repeat") or "").strip().lower()

    if not name:
        return BadRequest("Informe o nome do produto.")
    if len(name) > 120:
        return BadRequest("O nome deve ter no maximo 120 caracteres.")
    if unit not in UNITS:
        return BadRequest("Unidade invalida. Use KG ou UN.")
    if repeat not in REPEATS:
        return BadRequest("Frequencia invalida. Use daily ou weekly.")

    duplicate = Product.query.filter(func.lower(Product.name) == name.lower()).first()
    if duplicate:
        return Conflict("Ja existe um produto com este nome.")

    quantity, error = parse_quantity(data.get("quantity"), allow_empty=True)
    if error:
        return BadRequest(f"Quantidade atual: {error}")

    od_quantity, error = parse_quantity(data.get("od_quantity"), allow_empty=True)
    if error:
        return BadRequest(f"Quantidade anterior: {error}")

    category, error = _parse_category(data.get("category"))
    if error:
        return BadRequest(error)
    reference, error = _parse_consumption_reference(data.get("consumption_per_order"))
    if error:
        return BadRequest(error)

    product = Product(
        name=name,
        unit=unit,
        repeat=repeat,
        quantity=quantity,
        od_quantity=od_quantity,
        category=category,
        consumption_per_order=reference,
    )
    db.session.add(product)
    db.session.commit()

    return jsonify({
        "ok": True,
        "msg": "Produto criado com sucesso",
        "status": "Created",
        "product": serialize_product(product),
    }), 201


@products_bp.patch("")
@permission_required("products.manage")
def update():
    data = payload()
    product = _find(rq.args.get("id") or data.get("id"))
    if product is None:
        return NotFound("Produto nao encontrado.")

    if "quantity" in data or "od_quantity" in data or "grams" in data:
        return BadRequest(
            "Quantidades sao controladas pela contagem diaria, nao pelo cadastro."
        )

    name = str(data.get("name") or "").strip()
    if name:
        if len(name) > 120:
            return BadRequest("O nome deve ter no maximo 120 caracteres.")
        duplicate = (
            Product.query.filter(func.lower(Product.name) == name.lower())
            .filter(Product.id != product.id)
            .first()
        )
        if duplicate:
            return Conflict("Ja existe um produto com este nome.")
        product.name = name

    unit = str(data.get("unit") or "").strip().upper()
    if unit:
        if unit not in UNITS:
            return BadRequest("Unidade invalida. Use KG ou UN.")
        product.unit = unit

    repeat = str(data.get("repeat") or "").strip().lower()
    if repeat:
        if repeat not in REPEATS:
            return BadRequest("Frequencia invalida. Use daily ou weekly.")
        product.repeat = repeat

    if "category" in data:
        category, error = _parse_category(data.get("category"))
        if error:
            return BadRequest(error)
        product.category = category

    if "consumption_per_order" in data:
        reference, error = _parse_consumption_reference(
            data.get("consumption_per_order")
        )
        if error:
            return BadRequest(error)
        product.consumption_per_order = reference

    db.session.commit()
    return jsonify({
        "ok": True,
        "msg": "Produto atualizado com sucesso",
        "status": "Success",
        "product": serialize_product(product),
    }), 200


@products_bp.delete("")
@permission_required("products.manage")
def delete():
    product = _find(rq.args.get("id"))
    if product is None:
        return NotFound("Produto nao encontrado.")

    has_history = ClosingItem.query.filter_by(product_id=product.id).first()
    if has_history:
        return Conflict(
            "Produto possui historico de fechamento e nao pode ser removido."
        )
    has_entries = StockEntry.query.filter_by(product_id=product.id).first()
    if has_entries:
        return Conflict(
            "Produto possui movimentacoes de estoque e nao pode ser removido."
        )

    db.session.delete(product)
    db.session.commit()
    return Success("Produto removido com sucesso")
