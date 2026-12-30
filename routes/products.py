from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from flask import Blueprint, Response, jsonify, request as rq
from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError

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
from utils.spreadsheet import (
    MAX_UPLOAD_BYTES,
    SpreadsheetError,
    normalize_header,
    parse_spreadsheet,
)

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


@products_bp.get("/import/template")
@permission_required("products.manage")
def import_template():
    content = "Nome;Unidade;Frequencia;Categoria\r\n"
    return Response(
        "\ufeff" + content,
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": "attachment; filename=modelo_produtos.csv",
            "Cache-Control": "no-store",
        },
    )


def _normalize_repeat(raw):
    value = normalize_header(raw)
    if not value:
        return "daily"
    if value in ("daily", "diaria", "diario", "d"):
        return "daily"
    if value in ("weekly", "semanal", "semana", "w"):
        return "weekly"
    return None


@products_bp.post("/import")
@permission_required("products.manage")
def import_products():
    file = rq.files.get("file")
    if file is None or not file.filename:
        return jsonify({
            "ok": False,
            "status": "BadRequest",
            "msg": "Selecione uma planilha CSV ou XLSX.",
            "errors": ["Selecione uma planilha CSV ou XLSX."],
        }), 400
    if rq.content_length and rq.content_length > MAX_UPLOAD_BYTES:
        return jsonify({
            "ok": False,
            "status": "BadRequest",
            "msg": "A planilha deve ter no maximo 2 MB.",
            "errors": ["A planilha deve ter no maximo 2 MB."],
        }), 400

    content = file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        return jsonify({
            "ok": False,
            "status": "BadRequest",
            "msg": "A planilha deve ter no maximo 2 MB.",
            "errors": ["A planilha deve ter no maximo 2 MB."],
        }), 400

    try:
        rows = parse_spreadsheet(file.filename, content)
    except SpreadsheetError as error:
        return jsonify({
            "ok": False,
            "status": "BadRequest",
            "msg": str(error),
            "errors": [str(error)],
        }), 400

    header_index = None
    header = None
    for index, row in enumerate(rows):
        if any(str(cell).strip() for cell in row):
            header_index = index
            header = [normalize_header(cell) for cell in row]
            break
    if header is None:
        return jsonify({
            "ok": False,
            "status": "BadRequest",
            "msg": "A planilha esta vazia.",
            "errors": ["A planilha esta vazia."],
        }), 400

    aliases = {
        "name": ("nome", "nome do produto", "produto", "name", "descricao"),
        "unit": ("unidade", "unidade de medida", "un", "unit", "medida"),
        "repeat": ("frequencia", "frequencia de contagem", "repeat", "periodicidade"),
        "category": ("categoria", "category", "grupo"),
    }
    columns = {}
    for field, names in aliases.items():
        for index, value in enumerate(header):
            if value in names:
                columns[field] = index
                break

    errors = []
    if "name" not in columns:
        errors.append("A planilha precisa da coluna Nome.")
    if "unit" not in columns:
        errors.append("A planilha precisa da coluna Unidade.")
    if errors:
        return jsonify({
            "ok": False,
            "status": "BadRequest",
            "msg": "Colunas obrigatorias ausentes: " + "; ".join(errors),
            "errors": errors,
        }), 400

    def value_at(row, field):
        index = columns.get(field)
        if index is None or index >= len(row):
            return ""
        return str(row[index] or "").strip()

    existing_names = {
        name.lower() for (name,) in db.session.query(Product.name).all()
    }
    seen = set()
    parsed = []
    for offset, row in enumerate(rows[header_index + 1:], start=header_index + 2):
        if not any(str(cell).strip() for cell in row):
            continue
        name = value_at(row, "name")
        unit = value_at(row, "unit").upper()
        repeat = _normalize_repeat(value_at(row, "repeat"))
        category = value_at(row, "category") or None

        if not name:
            errors.append(f"Linha {offset}: informe o nome do produto.")
            continue
        if len(name) > 120:
            errors.append(f"Linha {offset}: o nome deve ter no maximo 120 caracteres.")
            continue
        if unit not in UNITS:
            errors.append(f"Linha {offset}: unidade invalida para '{name}'. Use KG ou UN.")
            continue
        if repeat not in REPEATS:
            errors.append(f"Linha {offset}: frequencia invalida para '{name}'. Use daily ou weekly.")
            continue
        if category and len(category) > 60:
            errors.append(f"Linha {offset}: a categoria deve ter no maximo 60 caracteres.")
            continue
        key = name.lower()
        if key in existing_names:
            errors.append(f"Linha {offset}: ja existe um produto com o nome '{name}'.")
            continue
        if key in seen:
            errors.append(f"Linha {offset}: produto '{name}' repetido na planilha.")
            continue
        seen.add(key)
        parsed.append({
            "name": name,
            "unit": unit,
            "repeat": repeat,
            "category": category,
        })

    if errors:
        return jsonify({
            "ok": False,
            "status": "BadRequest",
            "msg": errors[0] if len(errors) == 1 else f"{len(errors)} erro(s) na planilha. Nenhum produto foi criado.",
            "errors": errors,
        }), 400
    if not parsed:
        return jsonify({
            "ok": False,
            "status": "BadRequest",
            "msg": "Nenhum produto encontrado na planilha.",
            "errors": ["Nenhum produto encontrado na planilha."],
        }), 400

    created = []
    try:
        for item in parsed:
            product = Product(
                name=item["name"],
                unit=item["unit"],
                repeat=item["repeat"],
                category=item["category"],
            )
            db.session.add(product)
            created.append(product)
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify({
            "ok": False,
            "status": "Conflict",
            "msg": "Nao foi possivel importar os produtos. Nenhum produto foi criado.",
            "errors": ["Nao foi possivel importar os produtos."],
        }), 409

    day = current_count_date()
    tolerance = get_tolerance()
    return jsonify({
        "ok": True,
        "status": "Created",
        "msg": f"{len(created)} produto(s) importado(s) com sucesso.",
        "created_count": len(created),
        "products": [serialize_product(item, day, tolerance) for item in created],
    }), 201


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
