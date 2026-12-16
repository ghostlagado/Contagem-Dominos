from flask import Blueprint, Response, jsonify

from models.counting import Closing
from services.authorization import permission_required
from services.reports import ReportService
from utils.db import db
from utils.infos import Conflict, NotFound

reports_bp = Blueprint("Relatorios", __name__)


def _get_closing(closing_id):
    return db.session.get(Closing, closing_id)


def _closed_or_error(closing_id):
    closing = _get_closing(closing_id)
    if closing is None:
        return None, NotFound("Fechamento nao encontrado.")
    if closing.status != "closed":
        return None, Conflict(
            "O relatorio fica disponivel apos a finalizacao do fechamento."
        )
    return closing, None


def _csv_response(content, filename):
    return Response(
        content,
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@reports_bp.get("/<int:closing_id>")
@permission_required("reports.view")
def report(closing_id):
    closing, error = _closed_or_error(closing_id)
    if error:
        return error
    return jsonify(ReportService.payload(closing)), 200


@reports_bp.get("/<int:closing_id>/csv")
@permission_required("reports.view")
def report_csv(closing_id):
    closing, error = _closed_or_error(closing_id)
    if error:
        return error
    filename = (
        f"pulse_{closing.operational_date.isoformat()}_"
        f"{closing.type}_{closing.id}.csv"
    )
    return _csv_response(ReportService.detail_csv(closing), filename)


@reports_bp.get("/<int:closing_id>/pulse.csv")
@permission_required("reports.view")
def report_pulse_csv(closing_id):
    """Exportacao enxuta para lancamento manual no Pulse (Produto;OLD;Atual;Unidade)."""
    closing, error = _closed_or_error(closing_id)
    if error:
        return error
    filename = (
        f"pulse_manual_{closing.operational_date.isoformat()}_"
        f"{closing.type}_{closing.id}.csv"
    )
    return _csv_response(ReportService.pulse_csv(closing), filename)
