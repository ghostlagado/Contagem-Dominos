from flask import Blueprint, jsonify

from utils.counting import DEFAULT_TOLERANCE, UNITS, get_tolerance, save_tolerance
from utils.db import db
from utils.http import payload
from utils.infos import BadRequest

settings_bp = Blueprint("Configuracoes", __name__)

FIELDS = ("waste_pct", "surplus_pct", "min_diff")


@settings_bp.get("")
def get():
    return jsonify({
        "tolerance": get_tolerance(),
        "defaults": DEFAULT_TOLERANCE,
        "units": list(UNITS),
    }), 200


@settings_bp.post("")
def update():
    data = payload()
    raw = data.get("tolerance") if "tolerance" in data else data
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

    save_tolerance(current)
    db.session.commit()

    return jsonify({
        "ok": True,
        "msg": "Configuracoes salvas com sucesso",
        "status": "Success",
        "tolerance": current,
    }), 200
