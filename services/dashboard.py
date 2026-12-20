"""Agregacoes gerenciais diarias e semanais derivadas dos fechamentos persistidos."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import func

from models.counting import Closing
from models.product import Product
from models.stock import StockEntry
from utils.counting import (
    current_count_date,
    cycle_tolerance,
    iso,
    serialize_closing,
    serialize_item,
)
from utils.db import db

QUANTITY_STEP = Decimal("0.001")
PCT_STEP = Decimal("0.01")


class DashboardError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def _date_arg(raw, label):
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise DashboardError(f"{label} invalida. Use AAAA-MM-DD.")


def _int_arg(raw, default=None):
    text = str(raw or "").strip()
    if not text:
        return default
    try:
        return int(text)
    except ValueError:
        raise DashboardError("Parametro numerico invalido.")


def _dec(value):
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except Exception:
        return None


def _q3(value):
    if value is None:
        return None
    return float(value.quantize(QUANTITY_STEP, rounding=ROUND_HALF_UP))


def _q2(value):
    if value is None:
        return None
    return float(value.quantize(PCT_STEP, rounding=ROUND_HALF_UP))


def _round(value, digits=3):
    if value is None:
        return None
    return round(float(value), digits)


class DashboardService:
    def __init__(self, args):
        self.args = args or {}
        self.view = str(self.args.get("view") or "daily").strip().lower()
        if self.view not in ("daily", "weekly"):
            raise DashboardError("Visualizacao invalida. Use daily ou weekly.")
        self.closing_type = str(self.args.get("type") or "").strip().lower()
        if self.closing_type not in ("", "all", "daily", "weekly"):
            raise DashboardError("Tipo de fechamento invalido.")
        self.product_id = _int_arg(self.args.get("product_id"))
        self.category = str(self.args.get("category") or "").strip()
        self.closing_id = _int_arg(self.args.get("closing_id"))
        self.date = _date_arg(self.args.get("date"), "Data")
        self.start = _date_arg(self.args.get("start"), "Data inicial")
        self.end = _date_arg(self.args.get("end"), "Data final")
        self.page = max(1, _int_arg(self.args.get("page"), 1) or 1)
        self.per_page = min(50, max(1, _int_arg(self.args.get("per_page"), 10) or 10))
        if self.start and self.end and self.end < self.start:
            raise DashboardError("A data final deve ser igual ou posterior a inicial.")
        if self.start and self.end and (self.end - self.start).days > 370:
            raise DashboardError("O periodo maximo para consulta e de 370 dias.")
        self.products = Product.query.order_by(Product.name.asc()).all()
        self.product_map = {item.id: item for item in self.products}

    # ---------- filtros ----------

    def _product_matches(self, product_id):
        if self.product_id is not None and product_id != self.product_id:
            return False
        if self.category:
            product = self.product_map.get(product_id)
            category = (product.category or "") if product else ""
            if category.lower() != self.category.lower():
                return False
        return True

    def _closing_items(self, closing):
        tolerance = cycle_tolerance(closing)
        rows = []
        for item in closing.items:
            if not self._product_matches(item.product_id):
                continue
            rows.append(serialize_item(item, tolerance))
        return rows

    def _available_closings(self, limit=100):
        query = Closing.query.filter(Closing.status == "closed")
        if self.closing_type in ("daily", "weekly"):
            query = query.filter(Closing.type == self.closing_type)
        closings = (
            query.order_by(
                Closing.operational_date.desc(),
                Closing.finished_at.desc(),
                Closing.id.desc(),
            )
            .limit(limit)
            .all()
        )
        return [serialize_closing(item) for item in closings]

    def _base_filters(self):
        return {
            "view": self.view,
            "type": self.closing_type or "all",
            "product_id": self.product_id,
            "category": self.category or None,
            "date": self.date.isoformat() if self.date else None,
            "start": self.start.isoformat() if self.start else None,
            "end": self.end.isoformat() if self.end else None,
        }

    # ---------- metricas por item ----------

    @staticmethod
    def _metric_item(item):
        return dict(item)

    def _aggregate_items(self, items):
        entries_total = Decimal("0")
        real_total = None
        expected_total = None
        waste_total = Decimal("0")
        surplus_total = Decimal("0")
        for item in items:
            entry = _dec(item.get("entries_quantity"))
            if entry is not None:
                entries_total += entry
            real = _dec(item.get("real_consumption"))
            if real is not None:
                real_total = (real_total or Decimal("0")) + real
            expected = _dec(item.get("expected_consumption"))
            if expected is not None:
                expected_total = (expected_total or Decimal("0")) + expected
            waste = _dec(item.get("waste_quantity"))
            if waste is not None:
                waste_total += waste
            surplus = _dec(item.get("surplus_quantity"))
            if surplus is not None:
                surplus_total += surplus

        deviation = None
        deviation_pct = None
        waste_pct = None
        surplus_pct = None
        if real_total is not None and expected_total is not None:
            deviation = real_total - expected_total
            if expected_total != 0:
                variation_pct = deviation / expected_total * Decimal("100")
                deviation_pct = abs(variation_pct)
                waste_pct = (
                    waste_total / expected_total * Decimal("100")
                    if waste_total > 0
                    else Decimal("0")
                )
                surplus_pct = (
                    surplus_total / expected_total * Decimal("100")
                    if surplus_total > 0
                    else Decimal("0")
                )
            elif deviation == 0:
                deviation_pct = Decimal("0")

        return {
            "products_count": len(items),
            "entries_total": _q3(entries_total),
            "real_consumption": _q3(real_total),
            "expected_consumption": _q3(expected_total),
            "deviation_abs": _q3(deviation),
            "deviation_pct": _q2(deviation_pct),
            "waste_total": _q3(waste_total),
            "surplus_total": _q3(surplus_total),
            "waste_pct": _q2(waste_pct),
            "surplus_pct": _q2(surplus_pct),
            "waste_count": sum(
                1 for item in items if item.get("classification") == "waste"
            ),
            "surplus_count": sum(
                1 for item in items if item.get("classification") == "surplus"
            ),
            "estimated_waste_count": sum(
                1 for item in items if (item.get("waste_quantity") or 0) > 0
            ),
            "estimated_surplus_count": sum(
                1 for item in items if (item.get("surplus_quantity") or 0) > 0
            ),
        }

    def _biggest_variations(self, items, limit=8):
        rows = []
        for item in items:
            score = item.get("deviation_pct")
            if score is None:
                score = item.get("variation_pct")
            if score is None and item.get("difference_pct") is None:
                continue
            rows.append((abs(score or item.get("difference_pct") or 0), item))
        rows.sort(key=lambda pair: pair[0], reverse=True)
        result = []
        for _, item in rows[:limit]:
            product = self.product_map.get(item.get("product_id"))
            result.append({
                **item,
                "category": product.category if product else None,
            })
        return result

    def _product_ranking(self, items, limit=8):
        grouped = {}
        for item in items:
            key = (
                item.get("product_id"),
                item.get("product_name"),
                item.get("unit"),
            )
            bucket = grouped.setdefault(key, {
                "product_id": item.get("product_id"),
                "product_name": item.get("product_name"),
                "unit": item.get("unit"),
                "expected": Decimal("0"),
                "real": Decimal("0"),
                "surplus": Decimal("0"),
                "waste": Decimal("0"),
                "events": 0,
                "has_expected": False,
            })
            expected = _dec(item.get("expected_consumption"))
            real = _dec(item.get("real_consumption"))
            if expected is not None:
                bucket["expected"] += expected
                bucket["has_expected"] = True
            if real is not None:
                bucket["real"] += real
            surplus = _dec(item.get("surplus_quantity"))
            if surplus is not None:
                bucket["surplus"] += surplus
            waste = _dec(item.get("waste_quantity"))
            if waste is not None:
                bucket["waste"] += waste
            bucket["events"] += 1
        rows = []
        for bucket in grouped.values():
            expected = bucket["expected"]
            real = bucket["real"]
            deviation = real - expected if bucket["has_expected"] else None
            deviation_pct = None
            if deviation is not None and expected != 0:
                deviation_pct = abs(deviation / expected * Decimal("100"))
            elif deviation == 0:
                deviation_pct = Decimal("0")
            waste_pct = None
            surplus_pct = None
            if bucket["has_expected"] and expected != 0:
                waste_pct = _q2(bucket["waste"] / expected * Decimal("100"))
                surplus_pct = _q2(bucket["surplus"] / expected * Decimal("100"))
            rows.append({
                "product_id": bucket["product_id"],
                "product_name": bucket["product_name"],
                "unit": bucket["unit"],
                "expected": _q3(expected if bucket["has_expected"] else None),
                "real": _q3(real),
                "surplus": _q3(bucket["surplus"]),
                "waste": _q3(bucket["waste"]),
                "events": bucket["events"],
                "deviation_abs": _q3(deviation),
                "deviation_pct": _q2(deviation_pct),
                "waste_pct": waste_pct,
                "surplus_pct": surplus_pct,
            })
        rows.sort(key=lambda row: abs(row["deviation_pct"] or 0), reverse=True)
        return rows[:limit]

    # ---------- visao diaria ----------

    def _resolve_daily_closing(self):
        if self.closing_id is not None:
            closing = db.session.get(Closing, self.closing_id)
            if closing is None:
                raise DashboardError("Fechamento nao encontrado.", 404)
            if closing.status != "closed":
                raise DashboardError(
                    "Este fechamento ainda esta aberto e nao pode ser analisado.", 409
                )
            return closing

        query = Closing.query.filter(Closing.status == "closed")
        if self.closing_type in ("daily", "weekly"):
            query = query.filter(Closing.type == self.closing_type)
        if self.date:
            query = query.filter(Closing.operational_date == self.date)
        closing = query.order_by(
            Closing.operational_date.desc(),
            Closing.finished_at.desc(),
            Closing.id.desc(),
        ).first()
        return closing

    def _daily(self):
        closing = self._resolve_daily_closing()
        if closing is None:
            return {
                "closing": None,
                "metrics": self._aggregate_items([]),
                "orders_quantity": None,
                "default_pct": None,
                "entries_count": 0,
                "items": [],
                "biggest_variations": [],
                "product_ranking": [],
                "alerts": [],
                "available_closings": self._available_closings(),
            }

        items = self._closing_items(closing)
        metrics = self._aggregate_items(items)
        entries_count = closing.entries_count
        if entries_count is None:
            entries_count = StockEntry.query.filter_by(closing_id=closing.id).count()
        alerts = [
            self._metric_item(item)
            for item in items
            if item.get("classification") in ("waste", "surplus")
        ]
        return {
            "closing": serialize_closing(closing),
            "metrics": metrics,
            "orders_quantity": closing.orders_quantity,
            "default_pct": None,
            "entries_count": entries_count,
            "items": items,
            "biggest_variations": self._biggest_variations(items),
            "product_ranking": self._product_ranking(items),
            "alerts": alerts,
            "available_closings": self._available_closings(),
        }

    # ---------- visao semanal ----------

    def _week_range(self):
        if self.start and self.end:
            return self.start, self.end
        reference = self.date
        if reference is None:
            latest = (
                Closing.query.filter_by(status="closed")
                .order_by(Closing.operational_date.desc(), Closing.id.desc())
                .first()
            )
            reference = latest.operational_date if latest else current_count_date()
        week_start = reference - timedelta(days=reference.weekday())
        week_end = week_start + timedelta(days=6)
        start = self.start or week_start
        end = self.end or week_end
        if end < start:
            start, end = end, start
        return start, end

    def _weekly(self):
        start, end = self._week_range()
        query = Closing.query.filter(
            Closing.status == "closed",
            Closing.operational_date >= start,
            Closing.operational_date <= end,
        )
        if self.closing_type in ("daily", "weekly"):
            query = query.filter(Closing.type == self.closing_type)
        closings = query.order_by(
            Closing.operational_date.asc(), Closing.finished_at.asc(), Closing.id.asc()
        ).all()

        by_day = {}
        all_items = []
        closing_rows = []
        for closing in closings:
            items = self._closing_items(closing)
            all_items.extend(items)
            day_key = closing.operational_date.isoformat()
            bucket = by_day.setdefault(day_key, {"closing_ids": [], "items": []})
            bucket["closing_ids"].append(closing.id)
            bucket["items"].extend(items)
            closing_rows.append({
                **serialize_closing(closing),
                "operational_date": closing.operational_date.isoformat(),
                "orders_quantity": closing.orders_quantity,
                "metrics": self._aggregate_items(items),
                "entries_count": (
                    closing.entries_count
                    if closing.entries_count is not None
                    else StockEntry.query.filter_by(closing_id=closing.id).count()
                ),
            })

        entries_query = db.session.query(
            StockEntry.operational_date,
            func.count(StockEntry.id),
            func.coalesce(func.sum(StockEntry.quantity), 0),
        ).filter(
            StockEntry.operational_date >= start,
            StockEntry.operational_date <= end,
        )
        if self.product_id is not None:
            entries_query = entries_query.filter(StockEntry.product_id == self.product_id)
        if self.category:
            allowed = [
                product.id for product in self.products
                if (product.category or "").lower() == self.category.lower()
            ]
            if allowed:
                entries_query = entries_query.filter(
                    StockEntry.product_id.in_(allowed)
                )
            else:
                entries_query = entries_query.filter(StockEntry.id == -1)
        entries_query = entries_query.group_by(StockEntry.operational_date)
        entry_totals = {}
        for day, count, quantity in entries_query.all():
            key = day.isoformat()
            bucket = entry_totals.setdefault(key, {"count": 0, "quantity": Decimal("0")})
            bucket["count"] += count
            bucket["quantity"] += _dec(quantity) or Decimal("0")
        entries_by_day = {
            key: {"count": value["count"], "quantity": _q3(value["quantity"])}
            for key, value in entry_totals.items()
        }

        evolution = []
        current = start
        while current <= end:
            key = current.isoformat()
            bucket = by_day.get(key, {"closing_ids": [], "items": []})
            metrics = self._aggregate_items(bucket["items"])
            entry_data = entries_by_day.get(key, {"count": 0, "quantity": 0.0})
            evolution.append({
                "date": key,
                "closing_ids": bucket["closing_ids"],
                "closings_count": len(bucket["closing_ids"]),
                "entries_count": entry_data["count"],
                "entries_quantity": entry_data["quantity"],
                **metrics,
            })
            current += timedelta(days=1)

        total_entries = sum(
            (_dec(day["entries_quantity"]) or Decimal("0")) for day in evolution
        )
        total_entries_count = sum(day["entries_count"] for day in evolution)
        totals = self._aggregate_items(all_items)
        totals["entries_total"] = _q3(total_entries)
        totals["entries_count"] = total_entries_count

        total_closings = len(closing_rows)
        pages = max(1, (total_closings + self.per_page - 1) // self.per_page)
        page = min(self.page, pages)
        offset = (page - 1) * self.per_page
        history_page = closing_rows[offset: offset + self.per_page]

        return {
            "period": {"start": start.isoformat(), "end": end.isoformat()},
            "metrics": totals,
            "evolution": evolution,
            "biggest_variations": self._biggest_variations(all_items),
            "product_ranking": self._product_ranking(all_items),
            "surplus_waste_by_product": sorted(
                self._product_ranking(all_items, limit=50),
                key=lambda row: (row["surplus"] + row["waste"]),
                reverse=True,
            )[:12],
            "closing_history": history_page,
            "closing_history_total": total_closings,
            "page": page,
            "per_page": self.per_page,
            "pages": pages,
            "available_closings": self._available_closings(),
            "orders_quantity": None,
            "default_pct": None,
        }

    def data(self):
        payload_data = {
            "view": self.view,
            "filters": self._base_filters(),
            "categories": sorted({
                product.category for product in self.products if product.category
            }),
            "products": [
                {"id": product.id, "name": product.name, "unit": product.unit}
                for product in self.products
            ],
            "generated_at": iso(datetime.now(timezone.utc)),
        }
        if self.view == "daily":
            payload_data.update(self._daily())
        else:
            payload_data.update(self._weekly())
        return payload_data
