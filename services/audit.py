"""Modulo de auditoria de eventos de seguranca e operacoes administrativas."""

import json

from models.audit import AuditLog
from utils.counting import iso
from utils.db import db

SENSITIVE_KEYS = ("senha", "password", "token", "secret", "hash")


def _safe_details(details):
    if not details:
        return None
    if not isinstance(details, dict):
        return json.dumps({"info": str(details)}, ensure_ascii=False)

    clean = {}
    for key, value in details.items():
        if any(marker in str(key).lower() for marker in SENSITIVE_KEYS):
            continue
        if isinstance(value, (str, int, float, bool)) or value is None:
            clean[str(key)] = value
        else:
            clean[str(key)] = str(value)
    return json.dumps(clean, ensure_ascii=False, sort_keys=True)


class AuditService:
    """Grava eventos sem nunca armazenar senhas, tokens ou hashes."""

    @staticmethod
    def log(
        action,
        result="success",
        target_type=None,
        target_id=None,
        details=None,
        actor=None,
        ip=None,
    ):
        actor_id = getattr(actor, "id", None)
        username = getattr(actor, "username", None)
        if username is None and actor is not None:
            username = str(actor)
        try:
            entry = AuditLog(
                actor_user_id=actor_id,
                actor_username=(username or None)[:80] if username else None,
                action=str(action)[:80],
                target_type=(str(target_type)[:40] if target_type else None),
                target_id=(str(target_id)[:80] if target_id is not None else None),
                result=result,
                ip=(str(ip)[:64] if ip else None),
                details=_safe_details(details),
            )
            db.session.add(entry)
            db.session.commit()
            return entry
        except Exception:
            db.session.rollback()
            return None

    @staticmethod
    def serialize(entry):
        details = None
        if entry.details:
            try:
                details = json.loads(entry.details)
            except ValueError:
                details = None
        return {
            "id": entry.id,
            "created_at": iso(entry.created_at),
            "actor_user_id": entry.actor_user_id,
            "actor_username": entry.actor_username,
            "action": entry.action,
            "target_type": entry.target_type,
            "target_id": entry.target_id,
            "result": entry.result,
            "ip": entry.ip,
            "details": details,
        }

    @staticmethod
    def recent(limit=100):
        limit = min(300, max(1, int(limit or 100)))
        rows = (
            AuditLog.query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .limit(limit)
            .all()
        )
        return [AuditService.serialize(row) for row in rows]
