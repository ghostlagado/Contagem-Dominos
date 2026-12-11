from flask import jsonify

# Info para permissao negada
def PermissionDenied(msg="Permissão negada"):
    return jsonify({
        "ok": False,
        "msg": msg,
        "status": "PermissionDenied",
    }), 401

# Info para envio incorrto
def BadRequest(msg="Confira os dados enviado"):
    return jsonify({
        "ok": False,
        "msg": msg,
        "status": "BadRequest",
    }), 402

# Info para não encontrado
def NotFound(msg="Não encontrado"):
    return jsonify({
        "ok": False,
        "msg": msg,
        "status": "NotFound",
    }), 404

# Info para Sucesso
def Success(msg="Sucesso"):
    return jsonify({
        "ok": True,
        "msg": msg,
        "status": "Success",
    }), 200

# Info para Sucesso
def Created(msg="Criado com sucesso"):
    return jsonify({
        "ok": True,
        "msg": msg,
        "status": "Created",
    }), 201

# Info para conflito de estado (ex: dia ja finalizado)
def Conflict(msg="Conflito de estado"):
    return jsonify({
        "ok": False,
        "msg": msg,
        "status": "Conflict",
    }), 409

# Info para redirecionamento
def Redirect(msg="Está página foi redirecionda"):
    return jsonify({
        "ok": True,
        "msg": msg,
        "status": "Redirect",
    }), 308
