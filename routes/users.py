"""Rotas administrativas de gestao de usuarios."""

from flask import Blueprint, g, jsonify

from models.user import ROLES
from services.authorization import permission_required
from services.users import UserError, UserService
from utils.http import payload
from utils.infos import BadRequest, Conflict, Created, NotFound

users_bp = Blueprint("Usuarios", __name__)


def _error_response(error):
    if error.status == 404:
        return NotFound(error.message)
    if error.status == 409:
        return Conflict(error.message)
    return BadRequest(error.message)


@users_bp.get("")
@permission_required("users.manage")
def list_users():
    users = UserService.list_users()
    return jsonify({
        "users": [UserService.serialize(user) for user in users],
        "roles": [
            {"value": "admin", "label": "Administrador"},
            {"value": "operator", "label": "Operador"},
        ],
    }), 200


@users_bp.post("")
@permission_required("users.manage")
def create_user():
    try:
        user = UserService.create_user(payload(), actor=g.user)
    except UserError as error:
        return _error_response(error)
    return jsonify({
        "ok": True,
        "msg": "Usuário criado com sucesso. A senha deverá ser alterada no primeiro acesso.",
        "status": "Created",
        "user": UserService.serialize(user),
    }), 201


@users_bp.patch("/<int:user_id>")
@permission_required("users.manage")
def update_user(user_id):
    try:
        user = UserService.update_user(user_id, payload(), actor=g.user)
    except UserError as error:
        return _error_response(error)
    return jsonify({
        "ok": True,
        "msg": "Usuário atualizado com sucesso",
        "status": "Success",
        "user": UserService.serialize(user),
    }), 200


@users_bp.post("/<int:user_id>/reset-password")
@permission_required("users.manage")
def reset_password(user_id):
    data = payload()
    try:
        user = UserService.reset_password(
            user_id, data.get("password"), actor=g.user
        )
    except UserError as error:
        return _error_response(error)
    return jsonify({
        "ok": True,
        "msg": "Senha redefinida. O usuário deverá definir uma nova senha no próximo acesso.",
        "status": "Success",
        "user": UserService.serialize(user),
    }), 200


@users_bp.post("/<int:user_id>/revoke-sessions")
@permission_required("users.manage")
def revoke_sessions(user_id):
    try:
        user = UserService.revoke_sessions(user_id, actor=g.user)
    except UserError as error:
        return _error_response(error)
    return jsonify({
        "ok": True,
        "msg": "Sessões encerradas com sucesso",
        "status": "Success",
        "user": UserService.serialize(user),
    }), 200
