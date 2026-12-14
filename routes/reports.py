import csv
import io

from flask import Blueprint, Response, jsonify

from models.counting import Closing
from utils.counting import closing_summary
from utils.db import db
from utils.infos import Conflict, NotFound

reports_bp = Blueprint("Relatorios", __name__)


def _get_closing(closing_id):
    return db.session.get(Closing, closing_id)


def _number(value):
    if value is None:
        return ""
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")


def _closed_or_error(closing_id):
    closing = _get_closing(closing_id)
    if closing is None:
        return None, NotFound("Fechamento nao encontrado.")
    if closing.status != "closed":
        return None, Conflict(
            "O relatorio fica disponivel apos a finalizacao do fechamento."
        )
    return closing, None


@reports_bp.get("/<int:closing_id>")
def report(closing_id):
    closing, error = _closed_or_error(closing_id)
    if error:
        return error

    rows = [
        {
            "product": item.product_name,
            "od_quantity": item.od_quantity,
            "quantity": item.quantity,
            "grams": item.grams,
            "consolidated": (
                item.consolidated
                if item.consolidated is not None
                else item.quantity
            ),
            "unit": item.unit,
            "classification": item.classification,
            "difference": item.difference,
            "difference_pct": item.difference_pct,
        }
        for item in closing.items
    ]

    return jsonify({
        "closing": closing_summary(closing),
        "rows": rows,
    }), 200


@reports_bp.get("/<int:closing_id>/csv")
def report_csv(closing_id):
    closing, error = _closed_or_error(closing_id)
    if error:
        return error

    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    writer.writerow([
        "Produto",
        "Quantidade anterior",
        "Quantidade principal",
        "Gramagem (GR)",
        "Total consolidado",
        "Unidade",
    ])
    for item in closing.items:
        consolidated = (
            item.consolidated
            if item.consolidated is not None
            else item.quantity
        )
        writer.writerow([
            item.product_name,
            _number(item.od_quantity),
            _number(item.quantity),
            _number(item.grams),
            _number(consolidated),
            item.unit,
        ])

    filename = (
        f"pulse_{closing.operational_date.isoformat()}_"
        f"{closing.type}_{closing.id}.csv"
    )
    return Response(
        "\ufeff" + buffer.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
