from utils.db import db
from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, Index, text


class Closing(db.Model):
    """Ciclo de fechamento. Um dia pode ter varios ciclos diarios."""

    __table_args__ = (
        CheckConstraint("type IN ('daily', 'weekly')", name="ck_closing_type"),
        CheckConstraint(
            "status IN ('open', 'closed')", name="ck_closing_status"
        ),
        # Um unico fechamento semanal por data operacional (aberto ou fechado)
        Index(
            "uq_closing_weekly",
            "operational_date",
            unique=True,
            sqlite_where=text("type = 'weekly'"),
        ),
        # Um unico ciclo aberto por vez, evitando abertura concorrente
        Index(
            "uq_closing_open",
            "status",
            unique=True,
            sqlite_where=text("status = 'open'"),
        ),
    )

    id = db.Column(db.Integer, primary_key=True, nullable=False)

    type = db.Column(db.String(10), nullable=False, default="daily")

    # Data operacional independente da data/hora de finalizacao
    operational_date = db.Column(db.Date, nullable=False, index=True)

    started_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    finished_at = db.Column(db.DateTime(timezone=True), nullable=True)

    status = db.Column(db.String(10), nullable=False, default="open")

    # Snapshot dos parametros de tolerancia usados no ciclo
    tolerance_json = db.Column(db.Text, nullable=False, default="{}")

    products_count = db.Column(db.Integer, nullable=False, default=0)
    waste_count = db.Column(db.Integer, nullable=False, default=0)
    surplus_count = db.Column(db.Integer, nullable=False, default=0)

    # Parametros e volume de pedidos congelados no fechamento
    orders_quantity = db.Column(db.Integer, nullable=True)
    default_pct = db.Column(db.Float, nullable=True)
    entries_count = db.Column(db.Integer, nullable=True)

    opened_by_id = db.Column(
        db.Integer, db.ForeignKey("user.id"), nullable=True
    )
    closed_by_id = db.Column(
        db.Integer, db.ForeignKey("user.id"), nullable=True
    )

    items = db.relationship(
        "ClosingItem",
        backref="closing",
        lazy="select",
        order_by="ClosingItem.id",
    )

    corrections = db.relationship(
        "Correction",
        backref="closing",
        lazy="select",
        order_by="Correction.id",
    )


class ClosingItem(db.Model):
    """Linha imutavel do historico de um produto em um fechamento."""

    id = db.Column(db.Integer, primary_key=True, nullable=False)

    closing_id = db.Column(
        db.Integer,
        db.ForeignKey("closing.id"),
        nullable=False,
        index=True,
    )

    product_id = db.Column(db.Integer, nullable=True)

    # Dados copiados do produto no momento do fechamento
    product_name = db.Column(db.String(120), nullable=False)
    unit = db.Column(db.String(2), nullable=False)
    repeat = db.Column(db.String(10), nullable=False)

    od_quantity = db.Column(db.Float, nullable=True)

    # Lancamentos preservados separadamente no fechamento
    quantity = db.Column(db.Float, nullable=False)
    grams = db.Column(db.Float, nullable=True)
    consolidated = db.Column(db.Float, nullable=True)

    difference = db.Column(db.Float, nullable=True)
    difference_pct = db.Column(db.Float, nullable=True)

    # normal | waste | surplus | below_expected | above_expected | ...
    classification = db.Column(db.String(24), nullable=False, default="normal")

    # Snapshot da analise de consumo e movimentacoes no momento do fechamento
    entries_quantity = db.Column(db.Float, nullable=True)
    available_quantity = db.Column(db.Float, nullable=True)
    orders_quantity = db.Column(db.Integer, nullable=True)
    consumption_reference = db.Column(db.Float, nullable=True)
    expected_consumption = db.Column(db.Float, nullable=True)
    real_consumption = db.Column(db.Float, nullable=True)
    consumption_source = db.Column(db.String(24), nullable=True)
    deviation_abs = db.Column(db.Float, nullable=True)
    deviation_pct = db.Column(db.Float, nullable=True)
    surplus_estimated = db.Column(db.Float, nullable=True)
    waste_estimated = db.Column(db.Float, nullable=True)
    waste_pct = db.Column(db.Float, nullable=True)
    surplus_pct = db.Column(db.Float, nullable=True)
    expected_final_balance = db.Column(db.Float, nullable=True)


class Correction(db.Model):
    """Evento de correcao posterior. Nunca altera o fechamento original."""

    id = db.Column(db.Integer, primary_key=True, nullable=False)

    closing_id = db.Column(
        db.Integer,
        db.ForeignKey("closing.id"),
        nullable=False,
        index=True,
    )

    product_id = db.Column(db.Integer, nullable=False)
    product_name = db.Column(db.String(120), nullable=False)

    quantity = db.Column(db.Float, nullable=False)
    reason = db.Column(db.Text, nullable=True)

    created_by_id = db.Column(
        db.Integer, db.ForeignKey("user.id"), nullable=True
    )

    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )