"""Servicos de contagem: montagem do estado do ciclo e edicao validada."""

from sqlalchemy import update

from models.counting import Closing
from models.product import Product
from services.inventory import InventoryService
from services.stock import OrderVolumeService
from utils.counting import (
    WEEKDAYS,
    ClosingError,
    current_count_date,
    current_cycle,
    cycle_tolerance,
    get_tolerance,
    is_sunday,
    next_cycle_type,
    parse_grams,
    parse_quantity,
    products_for_cycle,
    serialize_cycle,
    serialize_product,
    weekly_available,
)
from utils.db import db


class CountingService:
    """Centraliza leitura e edicao da contagem aberta."""

    def info(self):
        today = current_count_date()
        cycle = current_cycle()
        day = cycle.operational_date if cycle else today
        tolerance = get_tolerance()
        cycle_limits = cycle_tolerance(cycle) if cycle else tolerance
        products = products_for_cycle(cycle) if cycle else []
        counted = sum(1 for product in products if product.quantity is not None)
        last = (
            Closing.query.filter_by(status="closed")
            .order_by(Closing.finished_at.desc(), Closing.id.desc())
            .first()
        )
        hidden_weekly = 0
        if cycle is None or cycle.type == "daily":
            visible_ids = {product.id for product in products}
            hidden_weekly = sum(
                1
                for product in Product.query.filter_by(repeat="weekly").all()
                if product.id not in visible_ids
            )

        inventory = InventoryService(cycle)
        entries_map = inventory.entries_map() if cycle else {}
        orders = inventory.orders_quantity() if cycle else OrderVolumeService().get(today)

        serialized = []
        for product in products:
            analysis = inventory.product_context(
                product, cycle_limits, entries_map, orders
            )
            serialized.append(
                serialize_product(product, day, cycle_limits, analysis)
            )

        return {
            "date": day.isoformat(),
            "today": today.isoformat(),
            "weekday": WEEKDAYS[day.weekday()],
            "is_sunday": is_sunday(day),
            "cycle": serialize_cycle(cycle) if cycle else None,
            "can_open": cycle is None,
            "next_type": next_cycle_type(today) if cycle is None else None,
            "weekly_available": weekly_available(today) if cycle is None else False,
            "last_closing": serialize_cycle(last) if last else None,
            "tolerance": cycle_limits,
            "settings_tolerance": tolerance,
            "default_pct": get_default_pct(),
            "orders_quantity": orders,
            "products": serialized,
            "stats": {
                "total": len(products),
                "counted": counted,
                "pending": len(products) - counted,
                "daily": sum(1 for item in products if item.repeat == "daily"),
                "weekly": sum(1 for item in products if item.repeat == "weekly"),
            },
            "hidden_weekly": hidden_weekly,
        }

    def update_item(self, product_id, data):
        cycle = current_cycle()
        if cycle is None:
            raise ClosingError(
                "Nao existe fechamento aberto para alterar a contagem.", 409
            )

        lock = db.session.execute(
            update(Closing)
            .where(Closing.id == cycle.id, Closing.status == "open")
            .values(status="open")
        )
        if lock.rowcount != 1:
            db.session.rollback()
            raise ClosingError(
                "Este fechamento ja foi finalizado e nao pode ser alterado.", 409
            )

        product = db.session.get(Product, product_id)
        if product is None:
            db.session.rollback()
            raise ClosingError("Produto nao encontrado.", 404)
        visible = {item.id for item in products_for_cycle(cycle)}
        if product.id not in visible:
            db.session.rollback()
            raise ClosingError("Este produto nao faz parte do fechamento atual.")

        if not isinstance(data, dict) or (
            "quantity" not in data and "grams" not in data
        ):
            db.session.rollback()
            raise ClosingError("Informe a quantidade ou a gramagem.")

        if "quantity" in data:
            quantity, error = parse_quantity(data.get("quantity"), allow_empty=True)
            if error:
                db.session.rollback()
                raise ClosingError(error)
            product.quantity = quantity

        if "grams" in data:
            grams, error = parse_grams(data.get("grams"))
            if error:
                db.session.rollback()
                raise ClosingError(error)
            product.grams = grams

        db.session.commit()

        tolerance = cycle_tolerance(cycle)
        inventory = InventoryService(cycle)
        analysis = inventory.product_context(
            product,
            tolerance,
            inventory.entries_map(),
            inventory.orders_quantity(),
        )
        return serialize_product(
            product, cycle.operational_date, tolerance, analysis
        )


def get_default_pct():
    from services.consumption import get_default_pct as _get

    return _get()
