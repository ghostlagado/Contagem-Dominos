from datetime import datetime, timezone

from utils.db import db


class AuditLog(db.Model):
    """Registro de eventos de seguranca e operacoes administrativas."""

    __table_args__ = (
        db.CheckConstraint(
            "result IN ('success', 'failure', 'denied')",
            name="ck_audit_result",
        ),
    )

    id = db.Column(db.Integer, primary_key=True, nullable=False)
    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
        index=True,
    )

    actor_user_id = db.Column(
        db.Integer, db.ForeignKey("user.id"), nullable=True, index=True
    )
    actor_username = db.Column(db.String(80), nullable=True)

    action = db.Column(db.String(80), nullable=False, index=True)
    target_type = db.Column(db.String(40), nullable=True)
    target_id = db.Column(db.String(80), nullable=True)
    result = db.Column(db.String(20), nullable=False, default="success")
    ip = db.Column(db.String(64), nullable=True)

    # Sem senhas, tokens ou dados sensiveis; apenas metadados da operacao.
    details = db.Column(db.Text, nullable=True)


class LoginAttempt(db.Model):
    """Falhas de autenticacao por bucket (usuario, IP e/ou User-Agent)."""

    __tablename__ = "login_attempt"

    id = db.Column(db.Integer, primary_key=True, nullable=False)
    # Hash do identificador: nao armazena IP ou User-Agent em claro.
    bucket = db.Column(db.String(96), nullable=False, index=True)
    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
        index=True,
    )
