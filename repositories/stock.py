"""Acesso ao banco para movimentacoes e volumes de pedidos."""

from decimal import Decimal, ROUND_HALF_UP

from models.stock import OrderVolume, StockEntry
from utils.db import db

QUANTITY_STEP = Decimal("0.001")


class StockRepository:
    @staticmethod
    def entries_query():
        return StockEntry.query

    @staticmethod
    def entries_for_cycle(cycle):
        if cycle is None:
            return []
        return (
            StockEntry.query.filter_by(closing_id=cycle.id)
            .order_by(StockEntry.occurred_at.asc(), StockEntry.id.asc())
            .all()
        )

    @staticmethod
    def _sum_entries(query):
        totals = {}
        rows = (
            query.with_entities(StockEntry.product_id, StockEntry.quantity).all()
        )
        for product_id, quantity in rows:
            value = Decimal(str(quantity or 0))
            totals[product_id] = totals.get(product_id, Decimal("0")) + value
        return {
            product_id: float(
                total.quantize(QUANTITY_STEP, rounding=ROUND_HALF_UP)
            )
            for product_id, total in totals.items()
        }

    @staticmethod
    def entries_totals_for_cycle(cycle):
        if cycle is None:
            return {}
        return StockRepository._sum_entries(
            StockEntry.query.filter(StockEntry.closing_id == cycle.id)
        )

    @staticmethod
    def entries_totals_for_date(day):
        return StockRepository._sum_entries(
            StockEntry.query.filter(StockEntry.operational_date == day)
        )

    @staticmethod
    def unlinked_entries_for_date(day):
        return StockEntry.query.filter(
            StockEntry.closing_id.is_(None),
            StockEntry.operational_date == day,
        ).all()

    @staticmethod
    def orders_for_date(day):
        return OrderVolume.query.filter_by(operational_date=day).first()
