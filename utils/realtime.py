"""Eventos em tempo real autenticados, isolados por perfil e revogaveis."""

import time
from datetime import datetime, timezone

from flask import request, session
from flask_socketio import ConnectionRefusedError, join_room

from models.user import User
from services.authorization import REALTIME_SCOPES
from utils.db import db
from utils.socket import socket

# sid -> dados da sessao autenticada para revogacao imediata
SESSIONS = {}


def _session_user():
    uid = session.get("uid")
    if not uid:
        return None
    expires_at = session.get("expires_at")
    if not expires_at or time.time() > float(expires_at):
        return None
    user = db.session.get(User, uid)
    if user is None or not user.active:
        return None
    if session.get("sid_version") != user.session_version:
        return None
    return user


@socket.on("connect")
def handle_connect(auth=None):
    """Recusa conexoes sem sessao valida; nao confia em dados do frontend."""
    try:
        user = _session_user()
    except Exception:
        db.session.rollback()
        user = None
    if user is None:
        raise ConnectionRefusedError("unauthorized")

    join_room(f"role:{user.role}")
    SESSIONS[request.sid] = {
        "user_id": user.id,
        "role": user.role,
        "session_version": user.session_version,
        "session_token": session.get("session_token"),
        "expires_at": float(session.get("expires_at") or 0),
    }


@socket.on("disconnect")
def handle_disconnect():
    SESSIONS.pop(request.sid, None)


@socket.on("session:check")
def handle_session_check():
    """Heartbeat leve para encerrar conexoes expiradas ou revogadas."""
    entry = SESSIONS.get(request.sid)
    if entry is None:
        _drop(request.sid)
        return
    if entry["expires_at"] and time.time() > entry["expires_at"]:
        _drop(request.sid)
        return
    try:
        user = db.session.get(User, entry["user_id"])
    except Exception:
        db.session.rollback()
        user = None
    if (
        user is None
        or not user.active
        or user.session_version != entry["session_version"]
    ):
        _drop(request.sid)


def _drop(sid):
    SESSIONS.pop(sid, None)
    try:
        if socket.server is not None:
            socket.server.disconnect(sid, namespace="/")
    except Exception:
        pass


def disconnect_session(user_id, token):
    """Encerra as conexoes do usuario ligadas a uma sessao especifica."""
    for sid, entry in list(SESSIONS.items()):
        if entry["user_id"] == user_id and entry["session_token"] == token:
            _drop(sid)


def disconnect_user(user_id):
    """Encerra todas as conexoes do usuario apos revogacao ou desativacao."""
    for sid, entry in list(SESSIONS.items()):
        if entry["user_id"] == user_id:
            _drop(sid)


def emit_state(scopes, reason=None, **extra):
    """Notifica somente conexoes autenticadas com escopos permitidos pelo perfil."""
    scopes = list(scopes)
    for role, allowed in REALTIME_SCOPES.items():
        filtered = [scope for scope in scopes if scope in allowed]
        if not filtered:
            continue
        payload = {
            "scopes": filtered,
            "reason": reason,
            "at": datetime.now(timezone.utc).isoformat(),
        }
        payload.update(extra)
        socket.emit("state:changed", payload, to=f"role:{role}")
