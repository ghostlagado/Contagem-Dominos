"""Agregacoes gerenciais diarias e semanais derivadas dos fechamentos persistidos."""

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func

from models.counting import Closing
from models.product import Product
from models.stock import StockEntry
from utils.counting import current_count_date, iso, serialize_closing, serialize_item
from utils.db import db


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


def _round(value, digits=3):
    return round(float(value or 0), digits)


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

    def _filter_items(self, items):
        return [item for item in items if self._product_matches(item.product_id)]

    def _filter_closings(self, query):
        query = query.filter(Closing.status == "closed")
        if self.closing_type in ("daily", "weekly"):
            query = query.filter(Closing.type == self.closing_type)
        if self.start:
            query = query.filter(Closing.operational_date >= self.start)
        if self.end:
            query = query.filter(Closing.operational_date <= self.end)
        return query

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
        data = serialize_item(item)
        data["entries_quantity"] = item.entries_quantity
        data["available_quantity"] = item.available_quantity
        data["expected_consumption"] = item.expected_consumption
        data["real_consumption"] = item.real_consumption
        data["deviation_abs"] = item.deviation_abs
        data["deviation_pct"] = item.deviation_pct
        data["surplus_estimated"] = item.surplus_estimated
        data["waste_estimated"] = item.waste_estimated
        data["orders_quantity"] = item.orders_quantity
        data["consumption_reference"] = item.consumption_reference
        data["consumption_source"] = item.consumption_source
        return data

    def _aggregate_items(self, items):
        expected_values = [
            item.expected_consumption for item in items
            if item.expected_consumption is not None
        ]
        real_values = [
            item.real_consumption for item in items
            if item.real_consumption is not None
        ]
        real_total = _round(sum(real_values)) if real_values else None
        expected_total = _round(sum(expected_values)) if expected_values else None
        deviation = (
            _round(real_total - expected_total)
            if real_total is not None and expected_total is not None
            else None
        )
        deviation_pct = None
        if deviation is not None:
            if expected_total:
                deviation_pct = round(abs(deviation) / abs(expected_total) * 100, 1)
            elif deviation == 0:
                deviation_pct = 0.0
        return {
            "products_count": len(items),
            "entries_total": _round(sum(item.entries_quantity or 0 for item in items)),
            "real_consumption": real_total,
            "expected_consumption": expected_total,
            "deviation_abs": deviation,
            "deviation_pct": deviation_pct,
            "surplus_total": _round(sum(item.surplus_estimated or 0 for item in items)),
            "waste_total": _round(sum(item.waste_estimated or 0 for item in items)),
            "waste_count": sum(1 for item in items if item.classification == "waste"),
            "surplus_count": sum(1 for item in items if item.classification == "surplus"),
            "estimated_waste_count": sum(
                1 for item in items if (item.waste_estimated or 0) > 0
            ),
            "estimated_surplus_count": sum(
                1 for item in items if (item.surplus_estimated or 0) > 0
            ),
        }

    def _biggest_variations(self, items, limit=8):
        rows = []
        for item in items:
            if item.difference_pct is None and item.deviation_pct is None:
                continue
            score = item.difference_pct if item.difference_pct is not None else 0
            rows.append((score, item))
        rows.sort(key=lambda pair: abs(pair[0] or 0), reverse=True)
        result = []
        for _, item in rows[:limit]:
            product = self.product_map.get(item.product_id)
            result.append({
                "product_id": item.product_id,
                "product_name": item.product_name,
                "unit": item.unit,
                "category": product.category if product else None,
                "od_quantity": item.od_quantity,
                "quantity": item.quantity,
                "consolidated": (
                    item.consolidated
                    if item.consolidated is not None
                    else item.quantity
                ),
                "difference": item.difference,
                "difference_pct": item.difference_pct,
                "classification": item.classification,
                "entries_quantity": item.entries_quantity,
                "available_quantity": item.available_quantity,
                "expected_consumption": item.expected_consumption,
                "real_consumption": item.real_consumption,
                "deviation_abs": item.deviation_abs,
                "deviation_pct": item.deviation_pct,
                "surplus_estimated": item.surplus_estimated,
                "waste_estimated": item.waste_estimated,
            })
        return result

    def _product_ranking(self, items, limit=8):
        grouped = {}
        for item in items:
            key = (item.product_id, item.product_name, item.unit)
            bucket = grouped.setdefault(key, {
                "product_id": item.product_id,
                "product_name": item.product_name,
                "unit": item.unit,
                "expected": 0.0,
                "real": 0.0,
                "surplus": 0.0,
                "waste": 0.0,
                "events": 0,
            })
            if item.expected_consumption is not None:
                bucket["expected"] += item.expected_consumption
            if item.real_consumption is not None:
                bucket["real"] += item.real_consumption
            bucket["surplus"] += item.surplus_estimated or 0
            bucket["waste"] += item.waste_estimated or 0
            bucket["events"] += 1
        rows = []
        for bucket in grouped.values():
            bucket["expected"] = _round(bucket["expected"])
            bucket["real"] = _round(bucket["real"])
            bucket["surplus"] = _round(bucket["surplus"])
            bucket["waste"] = _round(bucket["waste"])
            deviation = bucket["real"] - bucket["expected"]
            bucket["deviation_abs"] = _round(deviation)
            bucket["deviation_pct"] = (
                round(abs(deviation) / abs(bucket["expected"]) * 100, 1)
                if bucket["expected"]
                else None
            )
            rows.append(bucket)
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

        items = self._filter_items(closing.items)
        metrics = self._aggregate_items(items)
        entries_count = closing.entries_count
        if entries_count is None:
            entries_count = StockEntry.query.filter_by(closing_id=closing.id).count()
        alerts = [
            self._metric_item(item)
            for item in items
            if item.classification in ("waste", "surplus")
        ]
        return {
            "closing": serialize_closing(closing),
            "metrics": metrics,
            "orders_quantity": closing.orders_quantity,
            "default_pct": closing.default_pct,
            "entries_count": entries_count,
            "items": [self._metric_item(item) for item in items],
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
            items = self._filter_items(closing.items)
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
            func.coalesce(func.sum(StockEntry.quantity), 0.0),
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
        entries_by_day = {
            day.isoformat(): {"count": count, "quantity": _round(total)}
            for day, count, total in entries_query.group_by(
                StockEntry.operational_date
            ).all()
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

        total_entries = _round(sum(day["entries_quantity"] for day in evolution))
        total_entries_count = sum(day["entries_count"] for day in evolution)
        totals = self._aggregate_items(all_items)
        totals["entries_total"] = total_entries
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
            "default_pct": self._latest_default_pct(closings),
        }

    @staticmethod
    def _latest_default_pct(closings):
        for closing in reversed(closings):
            if closing.default_pct is not None:
                return closing.default_pct
        from services.consumption import get_default_pct

        return get_default_pct()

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
