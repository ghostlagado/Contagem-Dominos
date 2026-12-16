from flask import Blueprint, jsonify, request

from services.authorization import permission_required
from services.dashboard import DashboardError, DashboardService
from utils.infos import BadRequest, Conflict, NotFound

dashboard_bp = Blueprint("Dashboard", __name__)


@dashboard_bp.get("/data")
@permission_required("dashboard.view")
def data():
    try:
        response = DashboardService(request.args).data()
    except DashboardError as error:
        if error.status == 404:
            return NotFound(error.message)
        if error.status == 409:
            return Conflict(error.message)
        return BadRequest(error.message)
    return jsonify(response), 200
