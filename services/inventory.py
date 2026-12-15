"""Servicos de inventario compartilhados entre contagem, calculadora e relatorios."""

from repositories.inventory import InventoryRepository
from repositories.stock import StockRepository
from services.consumption import ConsumptionAnalysisService, get_default_pct
from utils.counting import classify, consolidated_quantity


class InventoryService:
    def __init__(self, cycle=None):
        self.cycle = cycle

    @staticmethod
    def products(term=None):
        return InventoryRepository.products(term)

    def entries_map(self):
        return StockRepository.entries_totals_for_cycle(self.cycle)

    def orders_quantity(self):
        if self.cycle is not None and self.cycle.orders_quantity is not None:
            return self.cycle.orders_quantity
        if self.cycle is None:
            return None
        order = StockRepository.orders_for_date(self.cycle.operational_date)
        if order is None:
            return None
        return order.orders

    def product_context(self, product, tolerance=None, entries_map=None, orders=None):
        entries = (entries_map or {}).get(product.id, 0.0)
        orders_value = orders if orders is not None else self.orders_quantity()
        consolidated = consolidated_quantity(
            product.quantity, product.grams, product.unit
        )
        analysis = ConsumptionAnalysisService(get_default_pct()).analyze(
            product.od_quantity,
            entries,
            consolidated,
            orders_quantity=orders_value,
            consumption_reference=product.consumption_per_order,
        )
        if product.quantity is None:
            variation = {"status": "pending", "diff": None, "pct": None}
        else:
            variation = classify(
                analysis["baseline"], consolidated, product.unit, tolerance
            )
        analysis["variation"] = variation
        return analysis
