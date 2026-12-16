from flask import Blueprint, g, jsonify, request

from services.audit import AuditService
from services.authorization import permission_required

from services.consumption import (
    DEFAULT_PCT,
    get_default_pct,
    save_default_pct,
)
from utils.counting import (
    CUTOFF_KEY,
    DEFAULT_TOLERANCE,
    UNITS,
    get_cutoff,
    get_tolerance,
    parse_cutoff,
    save_tolerance,
    set_setting,
)
from utils.db import db
from utils.http import payload
from utils.infos import BadRequest

settings_bp = Blueprint("Configuracoes", __name__)

FIELDS = ("waste_pct", "surplus_pct", "min_diff")


def _cutoff_text():
    cutoff = get_cutoff()
    return cutoff.strftime("%H:%M") if cutoff else ""


@settings_bp.get("")
@permission_required("settings.manage")
def get():
    return jsonify({
        "tolerance": get_tolerance(),
        "defaults": DEFAULT_TOLERANCE,
        "units": list(UNITS),
        "cutoff": _cutoff_text(),
        "default_pct": get_default_pct(),
        "default_pct_default": DEFAULT_PCT,
    }), 200


@settings_bp.post("")
@permission_required("settings.manage")
def update():
    data = payload()
    if not isinstance(data, dict):
        return BadRequest("Formato de configuracao invalido.")

    if "cutoff" in data:
        cutoff, error = parse_cutoff(data.get("cutoff"))
        if error:
            return BadRequest(error)
        set_setting(CUTOFF_KEY, cutoff.strftime("%H:%M") if cutoff else "")

    raw = data.get("tolerance") if "tolerance" in data else data
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        return BadRequest("Formato de tolerancia invalido.")

    current = get_tolerance()
    for unit in UNITS:
        values = raw.get(unit)
        if values is None:
            continue
        if not isinstance(values, dict):
            return BadRequest(f"Dados invalidos para a unidade {unit}.")
        for field in FIELDS:
            if field not in values:
                continue
            try:
                number = float(str(values[field]).replace(",", "."))
            except (TypeError, ValueError):
                return BadRequest(f"Valor invalido para {unit} / {field}.")
            if number < 0:
                return BadRequest("Parametros de tolerancia nao podem ser negativos.")
            if field.endswith("_pct") and number > 1000:
                return BadRequest("Percentual de tolerancia muito alto.")
            current[unit][field] = round(number, 3)

    if "default_pct" in data:
        try:
            default_pct = float(str(data.get("default_pct")).replace(",", "."))
        except (TypeError, ValueError):
            return BadRequest("Percentual padrao de consumo invalido.")
        if default_pct < 0:
            return BadRequest("O percentual padrao nao pode ser negativo.")
        if default_pct > 1000:
            return BadRequest("Percentual padrao muito alto.")
        save_default_pct(round(default_pct, 3))

    save_tolerance(current)
    db.session.commit()

    AuditService.log(
        "settings.updated",
        "success",
        actor=g.user,
        target_type="settings",
        details={
            "tolerance": current,
            "cutoff": _cutoff_text(),
            "default_pct": get_default_pct(),
        },
        ip=request.remote_addr,
    )

    return jsonify({
        "ok": True,
        "msg": "Configuracoes salvas com sucesso",
        "status": "Success",
        "tolerance": current,
        "cutoff": _cutoff_text(),
        "default_pct": get_default_pct(),
    }), 200


@settings_bp.get("/audit")
@permission_required("audit.view")
def audit_recent():
    """Lista eventos administrativos e de seguranca recentes (somente administradores)."""
    limit = 100
    return jsonify(AuditService.recent(limit=limit)), 200
