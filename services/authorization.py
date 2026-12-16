"""Perfis, permissoes e decoradores de autorizacao no backend."""

from functools import wraps

from flask import g, jsonify, redirect, render_template, request, url_for

from services.audit import AuditService
from utils.infos import PermissionDenied

ROLE_LABELS = {
    "admin": "Administrador",
    "operator": "Operador",
}

PERMISSIONS = {
    "admin": frozenset({
        "count.view",
        "count.edit",
        "calc.use",
        "history.view",
        "history.correct",
        "stock.view",
        "stock.create",
        "products.view",
        "products.manage",
        "reports.view",
        "dashboard.view",
        "settings.manage",
        "users.manage",
        "audit.view",
    }),
    "operator": frozenset({
        "count.view",
        "count.edit",
        "calc.use",
        "history.view",
        "stock.view",
        "stock.create",
        "products.view",
    }),
}

# Escopos de tempo real permitidos por perfil (isolamento de eventos).
REALTIME_SCOPES = {
    "admin": frozenset({
        "count",
        "calc",
        "history",
        "reports",
        "stock",
        "dashboard",
    }),
    "operator": frozenset({"count", "calc", "history", "stock"}),
}


def has_permission(user, permission):
    if user is None or not getattr(user, "active", False):
        return False
    return permission in PERMISSIONS.get(user.role, frozenset())


def user_permissions(user):
    if user is None:
        return []
    return sorted(PERMISSIONS.get(user.role, frozenset()))


def _forbidden_response(api, permission):
    if api:
        return jsonify({
            "ok": False,
            "msg": "Acesso negado.",
            "status": "Forbidden",
        }), 403
    return render_template("403.html"), 403


def _log_denied(user, permission):
    AuditService.log(
        "access.denied",
        "denied",
        actor=user,
        target_type="route",
        target_id=request.path,
        details={"method": request.method, "permission": permission},
        ip=request.remote_addr,
    )


def permission_required(permission, api=True):
    """Exige perfil autorizado; nunca confia apenas na interface."""

    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            user = getattr(g, "user", None)
            if user is None:
                if api:
                    return PermissionDenied("Autenticação obrigatória.")
                next_url = request.full_path if request.query_string else request.path
                return redirect(url_for("auth.login", next=next_url))
            if not has_permission(user, permission):
                _log_denied(user, permission)
                return _forbidden_response(api, permission)
            return view(*args, **kwargs)

        return wrapper

    return decorator
