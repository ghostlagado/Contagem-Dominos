"""Rotas de login, logout, troca de senha e redirecionamento seguro."""

from urllib.parse import urlsplit

from flask import Blueprint, g, redirect, render_template, request, url_for

from services.auth import (
    AuthError,
    AuthService,
    csrf_token,
    get_current_user,
)
from utils.http import payload

auth_bp = Blueprint("auth", __name__)


def safe_next(raw, default="/"):
    """Aceita apenas caminhos internos relativos, evitando open redirect.

    Navegadores normalizam '\\' para '/' em URLs, então '/\\evil.com' vira
    '//evil.com'; por isso barras invertidas e caracteres de controle são
    rejeitados além da checagem de esquema/host.
    """
    value = str(raw or "").strip()
    if not value or not value.startswith("/") or value.startswith("//"):
        return default
    if "\\" in value or any(ord(char) < 32 or ord(char) == 127 for char in value):
        return default
    parsed = urlsplit(value)
    if parsed.scheme or parsed.netloc:
        return default
    return value


@auth_bp.get("/login")
def login():
    user = get_current_user()
    if user is not None:
        if user.must_change_password:
            return redirect(url_for("auth.change_password"))
        return redirect(safe_next(request.args.get("next")))
    return render_template(
        "login.html",
        next_url=safe_next(request.args.get("next")),
        csrf_token=csrf_token(),
        error=None,
        username="",
    )


@auth_bp.post("/login")
def login_submit():
    data = payload()
    username = str(data.get("username") or "").strip()
    password = str(data.get("password") or "")
    next_url = safe_next(data.get("next"))
    ip = request.remote_addr or "desconhecido"

    try:
        user = AuthService.authenticate(username, password, ip=ip)
    except AuthError as error:
        return render_template(
            "login.html",
            next_url=next_url,
            csrf_token=csrf_token(),
            error=error.message,
            username=username,
        ), error.status

    AuthService.login_session(user)
    if user.must_change_password:
        return redirect(url_for("auth.change_password"))
    return redirect(next_url)


@auth_bp.post("/logout")
def logout():
    user = get_current_user()
    if user is not None:
        AuthService.logout(user, ip=request.remote_addr or "desconhecido")
    return redirect(url_for("auth.login"))


@auth_bp.get("/change-password")
def change_password():
    user = get_current_user()
    if user is None:
        return redirect(url_for("auth.login"))
    return render_template(
        "change_password.html",
        active="account",
        csrf_token=csrf_token(),
        error=None,
        forced=bool(user.must_change_password),
    )


@auth_bp.post("/change-password")
def change_password_submit():
    user = get_current_user()
    if user is None:
        return redirect(url_for("auth.login"))
    data = payload()
    current_password = str(data.get("current_password") or "")
    new_password = str(data.get("new_password") or "")
    confirm_password = str(data.get("confirm_password") or "")

    if new_password != confirm_password:
        return render_template(
            "change_password.html",
            active="account",
            csrf_token=csrf_token(),
            error="A confirmação da nova senha não confere.",
            forced=bool(user.must_change_password),
        ), 402

    try:
        user = AuthService.change_password(
            user, current_password, new_password
        )
    except AuthError as error:
        return render_template(
            "change_password.html",
            active="account",
            csrf_token=csrf_token(),
            error=error.message,
            forced=bool(user.must_change_password),
        ), error.status

    return redirect(safe_next(data.get("next"), default="/"))
