from flask import Blueprint, jsonify

from services.authorization import permission_required
from utils.counting import parse_float
from utils.http import payload
from utils.infos import BadRequest

calc_bp = Blueprint("Calculadora", __name__)


@calc_bp.post("")
@permission_required("calc.use")
def calc():
    data = payload()
    old_n, error = parse_float(data.get("old"))
    if error:
        return BadRequest(f"Primeiro valor: {error}")

    new_n, error = parse_float(data.get("new"))
    if error:
        return BadRequest(f"Segundo valor: {error}")

    op = str(data.get("op") or "").strip().lower()

    if op in ("sum", "add"):
        total = old_n + new_n
    elif op in ("sub", "subtract"):
        total = old_n - new_n
    elif op in ("mlt", "mul", "multiply"):
        total = old_n * new_n
    elif op in ("div", "divide"):
        if new_n == 0:
            return BadRequest("Divisao por zero nao permitida.")
        total = old_n / new_n
    elif op in ("pct", "percent"):
        total = old_n * new_n / 100
    else:
        return BadRequest("Operacao invalida.")

    return jsonify({
        "ok": True,
        "msg": "Calculo realizado",
        "status": "Success",
        "result": round(total, 6),
    }), 200
