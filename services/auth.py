"""Autenticacao, hash Argon2id, sessoes, CSRF e limitacao de tentativas."""

import hashlib
import hmac
import re
import secrets
import time
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from flask import current_app, g, request, session
from sqlalchemy import func

from models.audit import AuditLog, LoginAttempt
from models.user import User
from services.audit import AuditService
from utils.db import db

GENERIC_LOGIN_ERROR = "Usuário ou senha inválidos."
LOCKED_LOGIN_ERROR = (
    "Muitas tentativas de login. Aguarde alguns minutos e tente novamente."
)

# Parametros seguros do Argon2id (biblioteca argon2-cffi, nunca implementacao propria).
HASHER = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=2,
    hash_len=32,
    salt_len=16,
)
_DUMMY_HASH = HASHER.hash("domin-os-dummy-timing-only")

USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,79}$")


class AuthError(Exception):
    def __init__(self, message, status=401):
        super().__init__(message)
        self.message = message
        self.status = status


def normalize_username(raw):
    return str(raw or "").strip().lower()


def validate_username(raw):
    username = normalize_username(raw)
    if not username:
        return None, "Informe o usuário."
    if not USERNAME_RE.match(username):
        return None, (
            "Usuário inválido. Use de 3 a 80 caracteres com letras minúsculas, "
            "números, ponto, hífen ou sublinhado."
        )
    return username, None


def validate_password(password, username=None):
    """Politica de senha forte para criacao, troca e redefinicao."""
    value = str(password or "")
    if len(value) < 12:
        return "A senha deve ter pelo menos 12 caracteres."
    if len(value) > 128:
        return "A senha deve ter no máximo 128 caracteres."
    if not any(char.isupper() for char in value):
        return "A senha deve conter ao menos uma letra maiúscula."
    if not any(char.islower() for char in value):
        return "A senha deve conter ao menos uma letra minúscula."
    if not any(char.isdigit() for char in value):
        return "A senha deve conter ao menos um número."
    if not any(not char.isalnum() for char in value):
        return "A senha deve conter ao menos um caractere especial."
    if username and username.lower() in value.lower():
        return "A senha não pode conter o nome de usuário."
    return None


def hash_password(password):
    return HASHER.hash(password)


def verify_password(password_hash, password):
    try:
        return HASHER.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def current_ip():
    return request.remote_addr or "desconhecido"


def _login_limits():
    return (
        int(current_app.config.get("LOGIN_MAX_ATTEMPTS", 5)),
        int(current_app.config.get("LOGIN_WINDOW_MINUTES", 10)),
    )


RATE_LIMIT_MODES = ("ip_user_agent", "ip", "user_agent")


def _rate_limit_settings():
    """Limites de login: por usuario e por identificador de rede (IP/UA)."""
    max_attempts, window_minutes = _login_limits()
    network_attempts = int(
        current_app.config.get(
            "LOGIN_NETWORK_MAX_ATTEMPTS", max(max_attempts, 1) * 4
        )
    )
    mode = str(
        current_app.config.get("LOGIN_RATE_LIMIT_MODE", "ip_user_agent")
    ).strip().lower()
    if mode not in RATE_LIMIT_MODES:
        mode = "ip_user_agent"
    return max_attempts, max(1, network_attempts), window_minutes, mode


def _bucket(prefix, *parts):
    """Identificador hashado, evitando guardar IP/User-Agent em claro."""
    digest = hashlib.sha256(
        "\x00".join(str(part or "") for part in parts).encode("utf-8")
    ).hexdigest()[:32]
    return f"{prefix}:{digest}"


def _client_buckets(ip, mode):
    ua = str(request.headers.get("User-Agent") or "").strip().lower()[:256]
    if mode == "ip":
        return [_bucket("ip", ip)]
    if mode == "user_agent":
        return [_bucket("ua", ua or "desconhecido")]
    return [_bucket("ipua", ip, ua)]


def _rate_limit_buckets(username, ip, mode):
    buckets = [_bucket("u", username)] if username else []
    buckets.extend(_client_buckets(ip, mode))
    return buckets


def _rate_limit_blocked(buckets, since, user_limit, network_limit):
    """Bloqueio fail-closed: erro de consulta tambem nega o acesso."""
    if not buckets:
        return False
    try:
        counts = dict(
            db.session.query(LoginAttempt.bucket, func.count(LoginAttempt.id))
            .filter(
                LoginAttempt.bucket.in_(buckets),
                LoginAttempt.created_at >= since,
            )
            .group_by(LoginAttempt.bucket)
            .all()
        )
    except Exception:
        db.session.rollback()
        return True
    for bucket in buckets:
        limit = user_limit if bucket.startswith("u:") else network_limit
        if counts.get(bucket, 0) >= limit:
            return True
    return False


def _record_rate_limit_failure(buckets):
    """Persiste a falha; se nao for possivel gravar, bloqueia (fail-closed)."""
    if not buckets:
        return
    try:
        db.session.add_all([LoginAttempt(bucket=bucket) for bucket in buckets])
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise AuthError(LOCKED_LOGIN_ERROR, 429)


def _clear_user_failures(username):
    if not username:
        return
    try:
        LoginAttempt.query.filter(
            LoginAttempt.bucket == _bucket("u", username)
        ).delete(synchronize_session=False)
        db.session.commit()
    except Exception:
        db.session.rollback()


def csrf_token():
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
        session.modified = True
    return token


def csrf_valid():
    if not current_app.config.get("CSRF_ENABLED", True):
        return True
    expected = session.get("csrf_token") or ""
    provided = (
        request.headers.get("X-CSRF-Token")
        or request.form.get("csrf_token")
        or ""
    )
    return bool(expected) and bool(provided) and hmac.compare_digest(
        str(expected), str(provided)
    )


class AuthService:
    """Autentica credenciais e gerencia o ciclo de vida da sessao Flask."""

    @staticmethod
    def authenticate(username, password, ip=None):
        normalized = normalize_username(username)
        raw_password = str(password or "")
        ip = ip or "desconhecido"

        if not normalized or not raw_password:
            AuditService.log(
                "login_failure",
                "failure",
                actor=normalized or "desconhecido",
                ip=ip,
                details={"reason": "missing_credentials"},
            )
            raise AuthError(GENERIC_LOGIN_ERROR, 401)

        user_limit, network_limit, window_minutes, mode = _rate_limit_settings()
        since = datetime.now(timezone.utc) - timedelta(minutes=window_minutes)
        buckets = _rate_limit_buckets(normalized, ip, mode)
        if _rate_limit_blocked(buckets, since, user_limit, network_limit):
            AuditService.log(
                "login_blocked",
                "failure",
                actor=normalized,
                ip=ip,
                details={"reason": "rate_limit", "mode": mode},
            )
            raise AuthError(LOCKED_LOGIN_ERROR, 429)

        user = User.query.filter(func.lower(User.username) == normalized).first()
        stored_hash = user.password_hash if user is not None else _DUMMY_HASH
        valid = verify_password(stored_hash, raw_password)

        if user is None or not valid or not user.active:
            AuditService.log(
                "login_failure",
                "failure",
                actor=normalized,
                ip=ip,
                details={"reason": "invalid_credentials"},
            )
            _record_rate_limit_failure(buckets)
            raise AuthError(GENERIC_LOGIN_ERROR, 401)

        try:
            if HASHER.check_needs_rehash(user.password_hash):
                user.password_hash = hash_password(raw_password)
        except (InvalidHashError, VerificationError):
            pass

        user.last_login_at = datetime.now(timezone.utc)
        db.session.commit()
        _clear_user_failures(normalized)

        AuditService.log(
            "login_success",
            "success",
            actor=user,
            ip=ip,
            details={"must_change_password": bool(user.must_change_password)},
        )
        return user

    @staticmethod
    def login_session(user):
        """Regenera a sessao apos autenticacao, evitando fixation."""
        session.clear()
        session.permanent = True
        lifetime = current_app.permanent_session_lifetime.total_seconds()
        session["uid"] = user.id
        session["sid_version"] = user.session_version
        session["session_token"] = secrets.token_urlsafe(24)
        session["csrf_token"] = secrets.token_urlsafe(32)
        session["issued_at"] = time.time()
        session["expires_at"] = time.time() + lifetime
        return session

    @staticmethod
    def session_token():
        return session.get("session_token")

    @staticmethod
    def load_request_user():
        uid = session.get("uid")
        if not uid:
            return None
        user = db.session.get(User, uid)
        if user is None or not user.active:
            session.clear()
            return None
        if session.get("sid_version") != user.session_version:
            session.clear()
            return None
        expires_at = session.get("expires_at")
        if not expires_at or time.time() > float(expires_at):
            session.clear()
            return None
        return user

    @staticmethod
    def logout(user, ip=None):
        token = session.get("session_token")
        if user is not None:
            AuditService.log("logout", "success", actor=user, ip=ip)
        session.clear()
        if user is not None and token:
            try:
                from utils.realtime import disconnect_session

                disconnect_session(user.id, token)
            except Exception:
                pass

    @staticmethod
    def change_password(user, current_password, new_password):
        if not verify_password(user.password_hash, str(current_password or "")):
            AuditService.log(
                "password_change",
                "failure",
                actor=user,
                details={"reason": "current_password_invalid"},
            )
            raise AuthError("Senha atual incorreta.", 401)

        if hmac.compare_digest(str(current_password), str(new_password)):
            raise AuthError("A nova senha deve ser diferente da senha atual.", 402)

        error = validate_password(new_password, user.username)
        if error:
            raise AuthError(error, 402)

        user.password_hash = hash_password(new_password)
        user.must_change_password = False
        user.session_version = (user.session_version or 1) + 1
        db.session.commit()
        AuditService.log("password_change", "success", actor=user)

        # Renova a sessao e invalida tokens antigos apos troca de senha.
        AuthService.login_session(user)
        return user


def set_current_user(user):
    g.user = user


def get_current_user():
    return getattr(g, "user", None)
