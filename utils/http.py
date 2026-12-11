from flask import request


def payload():
    """Aceita JSON ou form-urlencoded mantendo o padrao das rotas existentes."""
    data = {}
    if request.is_json:
        json_data = request.get_json(silent=True)
        if isinstance(json_data, dict):
            data.update(json_data)
    data.update(request.form.to_dict())
    return data
