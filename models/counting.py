from utils.db import db
from datetime import datetime, timezone


class Closing(db.Model):
    """Fotografia imutavel do fechamento de um dia de contagem."""

    id = db.Column(db.Integer, primary_key=True, nullable=False)

    # Identificador do ciclo: uma data so pode ser fechada uma unica vez
    count_date = db.Column(db.Date, nullable=False, unique=True, index=True)

    closed_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    status = db.Column(db.String(20), nullable=False, default="closed")

    # Snapshot dos parametros de tolerancia usados na classificacao
    tolerance_json = db.Column(db.Text, nullable=False, default="{}")

    products_count = db.Column(db.Integer, nullable=False, default=0)
    waste_count = db.Column(db.Integer, nullable=False, default=0)
    surplus_count = db.Column(db.Integer, nullable=False, default=0)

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

    # normal | waste | surplus | first
    classification = db.Column(db.String(10), nullable=False, default="normal")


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

    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
