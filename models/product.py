from utils.db import db
from datetime import datetime, timezone

UNITS = ("KG", "UN")
REPEATS = ("daily", "weekly")


class Product(db.Model):
    __table_args__ = (
        db.CheckConstraint("unit IN ('KG', 'UN')", name="ck_product_unit"),
        db.CheckConstraint(
            "repeat IN ('daily', 'weekly')", name="ck_product_repeat"
        ),
    )

    id = db.Column(db.Integer, primary_key=True, nullable=False)

    name = db.Column(db.String(120), nullable=False, index=True)

    # Quantidade volatil do ciclo atual (contagem de hoje)
    quantity = db.Column(db.Float, nullable=True)

    # Gramagem complementar do ciclo atual (independente da quantidade)
    grams = db.Column(db.Float, nullable=True)

    # Quantidade consolidada do fechamento anterior
    od_quantity = db.Column(db.Float, nullable=True)

    unit = db.Column(db.String(2), nullable=False, default="UN")

    repeat = db.Column(db.String(10), nullable=False, default="daily")

    # Categoria opcional para filtros e agrupamentos operacionais
    category = db.Column(db.String(60), nullable=True)

    # Consumo esperado por pedido na unidade do produto (opcional e configuravel)
    consumption_per_order = db.Column(db.Float, nullable=True)

    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    on_system = db.Column(db.Boolean, default=False, nullable=False)
