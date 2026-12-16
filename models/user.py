from datetime import datetime, timezone

from utils.db import db

ROLES = ("admin", "operator")


class User(db.Model):
    """Usuario da aplicacao com perfil de acesso e controle de sessoes."""

    __table_args__ = (
        db.CheckConstraint(
            "role IN ('admin', 'operator')", name="ck_user_role"
        ),
    )

    id = db.Column(db.Integer, primary_key=True, nullable=False)
    username = db.Column(db.String(80), nullable=False, unique=True, index=True)
    display_name = db.Column(db.String(120), nullable=True)

    # Hash Argon2id gerado pela biblioteca argon2-cffi; nunca senha em texto puro.
    password_hash = db.Column(db.String(255), nullable=False)

    role = db.Column(db.String(20), nullable=False, default="operator")
    active = db.Column(db.Boolean, nullable=False, default=True)
    must_change_password = db.Column(db.Boolean, nullable=False, default=False)

    # Incrementado para revogar todas as sessoes e conexoes do usuario.
    session_version = db.Column(db.Integer, nullable=False, default=1)

    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    last_login_at = db.Column(db.DateTime(timezone=True), nullable=True)
