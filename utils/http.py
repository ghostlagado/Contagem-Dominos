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


PAGE_PATHS = {
    "/",
    "/calculadora",
    "/historico",
    "/relatorios",
    "/produtos",
    "/configuracoes",
    "/entradas",
    "/dashboard",
    "/offline",
    "/login",
    "/auth/login",
    "/auth/change-password",
}


def is_api_request():
    """Rotas de API respondem JSON; paginas redirecionam para o login."""
    from flask import request

    return request.path not in PAGE_PATHS
