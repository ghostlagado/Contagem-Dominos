from datetime import datetime, timezone

from utils.db import db


class StockEntry(db.Model):
    """Movimentacao individual de entrada de estoque, preservada como historico."""

    __table_args__ = (
        db.CheckConstraint("unit IN ('KG', 'UN')", name="ck_stock_entry_unit"),
        db.CheckConstraint(
            "entered_unit IN ('KG', 'UN', 'GR')", name="ck_stock_entry_entered_unit"
        ),
    )

    id = db.Column(db.Integer, primary_key=True, nullable=False)

    product_id = db.Column(db.Integer, nullable=False, index=True)
    product_name = db.Column(db.String(120), nullable=False)

    # Quantidade convertida para a unidade base do produto (KG ou UN)
    quantity = db.Column(db.Float, nullable=False)
    unit = db.Column(db.String(2), nullable=False)

    # Quantidade e unidade como informadas pelo operador (permite GR)
    entered_quantity = db.Column(db.Float, nullable=False)
    entered_unit = db.Column(db.String(2), nullable=False)

    note = db.Column(db.Text, nullable=True)
    actor = db.Column(db.String(80), nullable=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("user.id"), nullable=True, index=True
    )

    occurred_at = db.Column(db.DateTime(timezone=True), nullable=False)
    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    operational_date = db.Column(db.Date, nullable=False, index=True)

    # Ciclo operacional relacionado, quando houver contagem aberta
    closing_id = db.Column(
        db.Integer, db.ForeignKey("closing.id"), nullable=True, index=True
    )


class OrderVolume(db.Model):
    """Quantidade de pedidos informada para uma data operacional."""

    __table_args__ = (
        db.CheckConstraint(
            "orders IS NULL OR orders >= 0", name="ck_order_volume_non_negative"
        ),
    )

    id = db.Column(db.Integer, primary_key=True, nullable=False)
    operational_date = db.Column(db.Date, nullable=False, unique=True, index=True)
    orders = db.Column(db.Integer, nullable=True)
    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
