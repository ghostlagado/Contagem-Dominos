"""Gestao de usuarios, perfis, sessoes e provisionamento seguro do administrador."""

from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError

from models.user import ROLES, User
from services.audit import AuditService
from services.auth import (
    hash_password,
    normalize_username,
    validate_password,
    validate_username,
)
from utils.counting import iso
from utils.db import db


class UserError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def _disconnect_user(user_id):
    try:
        from utils.realtime import disconnect_user

        disconnect_user(user_id)
    except Exception:
        pass


class UserService:
    """Regras de administracao de contas com protecoes do ultimo administrador."""

    @staticmethod
    def serialize(user):
        return {
            "id": user.id,
            "username": user.username,
            "display_name": user.display_name,
            "role": user.role,
            "role_label": "Administrador" if user.role == "admin" else "Operador",
            "active": bool(user.active),
            "must_change_password": bool(user.must_change_password),
            "created_at": iso(user.created_at),
            "last_login_at": iso(user.last_login_at),
            "updated_at": iso(user.updated_at),
            "roles": list(ROLES),
        }

    @staticmethod
    def list_users():
        return (
            User.query.order_by(User.role.asc(), User.username.asc()).all()
        )

    @staticmethod
    def get(user_id):
        return db.session.get(User, user_id)

    @staticmethod
    def _username_taken(username, exclude_id=None):
        query = User.query.filter(User.username == username)
        if exclude_id is not None:
            query = query.filter(User.id != exclude_id)
        return query.first() is not None

    @staticmethod
    def _active_admins(exclude_id=None):
        query = User.query.filter_by(role="admin", active=True)
        if exclude_id is not None:
            query = query.filter(User.id != exclude_id)
        return query.count()

    @staticmethod
    def _validate_role(role):
        value = str(role or "").strip().lower()
        if value not in ROLES:
            raise UserError("Perfil inválido. Use admin ou operator.")
        return value

    @staticmethod
    def _validate_display_name(raw):
        if raw is None:
            return None
        value = str(raw).strip()
        if len(value) > 120:
            raise UserError("O nome de exibição deve ter no máximo 120 caracteres.")
        return value or None

    @staticmethod
    def create_user(data, actor=None, must_change=True):
        if not isinstance(data, dict):
            raise UserError("Dados do usuário inválidos.")

        username, error = validate_username(data.get("username"))
        if error:
            raise UserError(error)
        if UserService._username_taken(username):
            raise UserError("Já existe um usuário com este identificador.", 409)

        password = data.get("password")
        error = validate_password(password, username)
        if error:
            raise UserError(error)

        role = UserService._validate_role(data.get("role") or "operator")
        display_name = UserService._validate_display_name(data.get("display_name"))

        user = User(
            username=username,
            display_name=display_name,
            password_hash=hash_password(password),
            role=role,
            active=True,
            must_change_password=bool(must_change),
            session_version=1,
        )
        try:
            db.session.add(user)
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            raise UserError("Já existe um usuário com este identificador.", 409)

        AuditService.log(
            "user.created",
            "success",
            actor=actor,
            target_type="user",
            target_id=user.id,
            details={
                "username": user.username,
                "role": user.role,
                "must_change_password": user.must_change_password,
            },
        )
        return user

    @staticmethod
    def update_user(user_id, data, actor=None):
        user = UserService.get(user_id)
        if user is None:
            raise UserError("Usuário não encontrado.", 404)
        if not isinstance(data, dict):
            raise UserError("Dados do usuário inválidos.")

        changed = {}

        if "username" in data:
            username, error = validate_username(data.get("username"))
            if error:
                raise UserError(error)
            if username != user.username:
                if UserService._username_taken(username, exclude_id=user.id):
                    raise UserError("Já existe um usuário com este identificador.", 409)
                changed["username"] = {"from": user.username, "to": username}
                user.username = username

        if "display_name" in data:
            display_name = UserService._validate_display_name(data.get("display_name"))
            if display_name != user.display_name:
                changed["display_name"] = True
                user.display_name = display_name

        role_changed = False
        if "role" in data:
            role = UserService._validate_role(data.get("role"))
            if role != user.role:
                if (
                    user.role == "admin"
                    and role != "admin"
                    and user.active
                    and UserService._active_admins(exclude_id=user.id) == 0
                ):
                    raise UserError(
                        "O último administrador ativo não pode perder o perfil de administrador.",
                        409,
                    )
                changed["role"] = {"from": user.role, "to": role}
                user.role = role
                role_changed = True

        active_changed = False
        deactivated = False
        if "active" in data:
            desired = bool(data.get("active"))
            if desired != bool(user.active):
                if not desired:
                    if actor is not None and actor.id == user.id:
                        raise UserError(
                            "Não é possível desativar o próprio usuário.", 409
                        )
                    if (
                        user.role == "admin"
                        and UserService._active_admins(exclude_id=user.id) == 0
                    ):
                        raise UserError(
                            "O último administrador ativo não pode ser desativado.",
                            409,
                        )
                    deactivated = True
                    user.session_version = (user.session_version or 1) + 1
                changed["active"] = {"from": bool(user.active), "to": desired}
                user.active = desired
                active_changed = True

        if not changed:
            return user

        user.updated_at = datetime.now(timezone.utc)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            raise UserError("Não foi possível atualizar o usuário.", 409)

        if role_changed:
            AuditService.log(
                "user.role_changed",
                "success",
                actor=actor,
                target_type="user",
                target_id=user.id,
                details={
                    "username": user.username,
                    "from": changed["role"]["from"],
                    "to": changed["role"]["to"],
                },
            )
        if active_changed:
            AuditService.log(
                "user.deactivated" if deactivated else "user.activated",
                "success",
                actor=actor,
                target_type="user",
                target_id=user.id,
                details={"username": user.username},
            )
        if "username" in changed or "display_name" in changed:
            AuditService.log(
                "user.updated",
                "success",
                actor=actor,
                target_type="user",
                target_id=user.id,
                details={"username": user.username, "fields": sorted(changed.keys())},
            )
        if deactivated:
            _disconnect_user(user.id)
        return user

    @staticmethod
    def reset_password(user_id, new_password, actor=None):
        user = UserService.get(user_id)
        if user is None:
            raise UserError("Usuário não encontrado.", 404)
        error = validate_password(new_password, user.username)
        if error:
            raise UserError(error)

        user.password_hash = hash_password(new_password)
        user.must_change_password = True
        user.session_version = (user.session_version or 1) + 1
        user.updated_at = datetime.now(timezone.utc)
        db.session.commit()

        AuditService.log(
            "user.password_reset",
            "success",
            actor=actor,
            target_type="user",
            target_id=user.id,
            details={"username": user.username, "must_change_password": True},
        )
        _disconnect_user(user.id)
        return user

    @staticmethod
    def revoke_sessions(user_id, actor=None):
        user = UserService.get(user_id)
        if user is None:
            raise UserError("Usuário não encontrado.", 404)
        if actor is not None and actor.id == user.id:
            raise UserError(
                "Use a opção Sair para encerrar a própria sessão.", 409
            )
        user.session_version = (user.session_version or 1) + 1
        user.updated_at = datetime.now(timezone.utc)
        db.session.commit()

        AuditService.log(
            "user.sessions_revoked",
            "success",
            actor=actor,
            target_type="user",
            target_id=user.id,
            details={"username": user.username},
        )
        _disconnect_user(user.id)
        return user

    @staticmethod
    def provision_admin(username, password, temporary=False):
        """Provisionamento seguro do administrador inicial (CLI ou ambiente)."""
        normalized, error = validate_username(username)
        if error:
            raise UserError(error)
        error = validate_password(password, normalized)
        if error:
            raise UserError(error)
        if UserService._username_taken(normalized):
            raise UserError("Já existe um usuário com este identificador.", 409)

        user = User(
            username=normalized,
            display_name="Administrador",
            password_hash=hash_password(password),
            role="admin",
            active=True,
            must_change_password=bool(temporary),
            session_version=1,
        )
        try:
            db.session.add(user)
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            raise UserError("Já existe um usuário com este identificador.", 409)

        AuditService.log(
            "admin.provisioned",
            "success",
            actor="sistema",
            target_type="user",
            target_id=user.id,
            details={"username": user.username, "temporary": bool(temporary)},
        )
        return user
