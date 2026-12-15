"""Acesso ao banco para movimentacoes e volumes de pedidos."""

from models.stock import OrderVolume, StockEntry
from utils.db import db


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
    def entries_totals_for_cycle(cycle):
        totals = {}
        if cycle is None:
            return totals
        rows = (
            db.session.query(
                StockEntry.product_id,
                db.func.coalesce(db.func.sum(StockEntry.quantity), 0.0),
            )
            .filter(StockEntry.closing_id == cycle.id)
            .group_by(StockEntry.product_id)
            .all()
        )
        for product_id, total in rows:
            totals[product_id] = round(float(total or 0), 3)
        return totals

    @staticmethod
    def entries_totals_for_date(day):
        rows = (
            db.session.query(
                StockEntry.product_id,
                db.func.coalesce(db.func.sum(StockEntry.quantity), 0.0),
            )
            .filter(StockEntry.operational_date == day)
            .group_by(StockEntry.product_id)
            .all()
        )
        return {product_id: round(float(total or 0), 3) for product_id, total in rows}

    @staticmethod
    def unlinked_entries_for_date(day):
        return StockEntry.query.filter(
            StockEntry.closing_id.is_(None),
            StockEntry.operational_date == day,
        ).all()

    @staticmethod
    def orders_for_date(day):
        return OrderVolume.query.filter_by(operational_date=day).first()
