from flask import Blueprint, request as rq
from utils.infos import Success, BadRequest

calc_bp = Blueprint("Calculadora", __name__)

@calc_bp.post("")
def calc():
    data = rq.form

    old_n = int(data.get("old"))
    new_n = int(data.get("new"))
    op = str(data.get("op"))
    total = 0

    match op:
        case "sub": total = old_n - new_n
        case "sum": total = old_n + new_n
        case "div": total = old_n / new_n
        case "mlt": total = old_n * new_n
        case _: return BadRequest("Operação invalida!") 

    return Success({
        "reults": total
    })

