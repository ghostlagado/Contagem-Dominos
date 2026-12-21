"""Regras de negocio para entradas de estoque e volume de pedidos."""

from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from sqlalchemy.exc import SQLAlchemyError

from models.stock import OrderVolume, StockEntry
from repositories.stock import StockRepository
from utils.counting import (
    current_count_date,
    current_cycle,
    iso,
)
from utils.db import db

ENTRY_UNITS = ("KG", "UN", "GR")
THOUSANDTH = Decimal("0.001")


class StockError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def _parse_decimal(raw, label):
    if raw is None or str(raw).strip() == "":
        raise StockError(f"Informe {label}.")
    text = str(raw).strip().replace(",", ".")
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise StockError("Valor numerico invalido.")
    if not value.is_finite():
        raise StockError("Valor numerico invalido.")
    return value


def _parse_occurred_at(raw):
    if raw is None or str(raw).strip() == "":
        return datetime.now(timezone.utc)
    text = str(raw).strip().replace("Z", "+00:00")
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            parsed = datetime.strptime(text, fmt)
            return parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise StockError("Data e horario da entrada invalidos.")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def parse_orders(raw, allow_empty=False):
    if raw is None or str(raw).strip() == "":
        if allow_empty:
            return None, None
        return None, "Informe a quantidade de pedidos."
    text = str(raw).strip()
    try:
        value = Decimal(text.replace(",", "."))
    except InvalidOperation:
        return None, "Quantidade de pedidos invalida."
    if not value.is_finite() or value != value.to_integral_value():
        return None, "A quantidade de pedidos deve ser um numero inteiro."
    if value < 0:
        return None, "A quantidade de pedidos nao pode ser negativa."
    if value > 1_000_000:
        return None, "Quantidade de pedidos acima do limite permitido."
    return int(value), None


class StockEntryService:
    """Registra cada recebimento individualmente, sem alterar a contagem atual."""

    def _current_actor(self, data):
        user = None
        try:
            from services.auth import get_current_user

            user = get_current_user()
        except RuntimeError:
            user = None
        actor = user.username if user is not None else data.get("actor")
        actor = str(actor).strip()[:80] if actor else "operacao-local"
        return user, actor

    def _prepare(self, data, cycle, operational_date, user, actor):
        if not isinstance(data, dict):
            raise StockError("Dados da entrada invalidos.")

        try:
            product_id = int(data.get("product_id"))
        except (TypeError, ValueError):
            raise StockError("Selecione o produto da entrada.")

        from models.product import Product

        product = db.session.get(Product, product_id)
        if product is None:
            raise StockError(f"Produto {product_id} nao encontrado.", 404)

        entered_unit = str(data.get("unit") or product.unit).strip().upper()
        if entered_unit not in ENTRY_UNITS:
            raise StockError("Unidade invalida. Use KG, UN ou GR.")

        if product.unit == "KG":
            if entered_unit not in ("KG", "GR"):
                raise StockError("Produto em KG aceita entradas em KG ou GR.")
        elif entered_unit != "UN":
            raise StockError("Produto em UN aceita entradas somente em UN.")

        entered_decimal = _parse_decimal(data.get("quantity"), "a quantidade recebida")
        if entered_decimal <= 0:
            raise StockError("A quantidade recebida deve ser maior que zero.")
        if entered_decimal > Decimal("100000000"):
            raise StockError("Quantidade recebida acima do limite permitido.")

        if entered_unit == "GR":
            base_quantity = entered_decimal / Decimal(1000)
        else:
            base_quantity = entered_decimal
        stored_entered = entered_decimal.quantize(THOUSANDTH, rounding=ROUND_HALF_UP)
        base_quantity = base_quantity.quantize(THOUSANDTH, rounding=ROUND_HALF_UP)
        if base_quantity <= 0:
            raise StockError("A quantidade recebida deve ser maior que zero.")

        note = data.get("note")
        note = str(note).strip() if note is not None else ""
        if len(note) > 300:
            raise StockError("A observacao deve ter no maximo 300 caracteres.")

        occurred_at = _parse_occurred_at(data.get("occurred_at"))
        entry = StockEntry(
            product_id=product.id,
            product_name=product.name,
            quantity=float(base_quantity),
            unit=product.unit,
            entered_quantity=float(stored_entered),
            entered_unit=entered_unit,
            note=note or None,
            actor=actor,
            user_id=user.id if user is not None else None,
            occurred_at=occurred_at,
            operational_date=operational_date,
            closing_id=cycle.id if cycle else None,
        )
        return entry, product

    def create(self, data):
        cycle = current_cycle()
        operational_date = cycle.operational_date if cycle else current_count_date()
        user, actor = self._current_actor(data if isinstance(data, dict) else {})
        entry, _ = self._prepare(data, cycle, operational_date, user, actor)
        try:
            db.session.add(entry)
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            raise StockError("Nao foi possivel registrar a entrada.", 409)
        db.session.refresh(entry)
        return entry

    def bulk(self, data):
        """Registra varias entradas em uma unica transacao.

        Itens sem quantidade preenchida sao ignorados para permitir o
        lancamento parcial de uma nota com muitos produtos.
        """
        if not isinstance(data, dict):
            raise StockError("Dados das entradas invalidos.")
        items = data.get("items")
        if not isinstance(items, list):
            raise StockError("Informe os itens das entradas.")

        cycle = current_cycle()
        operational_date = cycle.operational_date if cycle else current_count_date()
        user, actor = self._current_actor(data)

        pending = []
        errors = []
        for index, item in enumerate(items, start=1):
            if not isinstance(item, dict):
                errors.append(f"Linha {index}: dados invalidos.")
                continue
            raw_quantity = item.get("quantity")
            if raw_quantity is None or str(raw_quantity).strip() == "":
                continue
            merged = {
                "product_id": item.get("product_id"),
                "quantity": raw_quantity,
                "unit": item.get("unit") or data.get("unit"),
                "note": item.get("note") if item.get("note") is not None else data.get("note"),
                "occurred_at": item.get("occurred_at") or data.get("occurred_at"),
            }
            try:
                entry, product = self._prepare(
                    merged, cycle, operational_date, user, actor
                )
            except StockError as error:
                errors.append(f"Linha {index}: {error.message}")
                continue
            pending.append((entry, product))

        if errors:
            first = errors[0]
            if len(errors) > 1:
                first = f"{first} (+{len(errors) - 1} erro(s))"
            raise StockError(first)
        if not pending:
            raise StockError("Informe a quantidade de pelo menos um produto.")

        entries = []
        try:
            for entry, _ in pending:
                db.session.add(entry)
                entries.append(entry)
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            raise StockError("Nao foi possivel registrar as entradas.", 409)
        for entry in entries:
            db.session.refresh(entry)
        return entries

    @staticmethod
    def serialize(entry):
        return {
            "id": entry.id,
            "product_id": entry.product_id,
            "product_name": entry.product_name,
            "quantity": entry.quantity,
            "unit": entry.unit,
            "entered_quantity": entry.entered_quantity,
            "entered_unit": entry.entered_unit,
            "note": entry.note,
            "actor": entry.actor,
            "user_id": entry.user_id,
            "occurred_at": iso(entry.occurred_at),
            "created_at": iso(entry.created_at),
            "operational_date": entry.operational_date.isoformat(),
            "closing_id": entry.closing_id,
        }

    def list(self, args):
        query = StockRepository.entries_query()

        product_id = (args.get("product_id") or "").strip()
        if product_id:
            try:
                query = query.filter(StockEntry.product_id == int(product_id))
            except ValueError:
                raise StockError("Produto invalido para o filtro.")

        day = (args.get("date") or "").strip()
        if day:
            try:
                query = query.filter(StockEntry.operational_date == date.fromisoformat(day))
            except ValueError:
                raise StockError("Data invalida para o filtro.")

        start = (args.get("start") or "").strip()
        end = (args.get("end") or "").strip()
        try:
            if start:
                query = query.filter(StockEntry.operational_date >= date.fromisoformat(start))
            if end:
                query = query.filter(StockEntry.operational_date <= date.fromisoformat(end))
        except ValueError:
            raise StockError("Periodo invalido para o filtro.")

        try:
            page = max(1, int(args.get("page", 1)))
        except (TypeError, ValueError):
            page = 1
        try:
            per_page = min(100, max(1, int(args.get("per_page", 20))))
        except (TypeError, ValueError):
            per_page = 20

        total = query.count()
        total_quantity = query.with_entities(
            db.func.coalesce(db.func.sum(StockEntry.quantity), 0.0)
        ).scalar()
        entries = (
            query.order_by(
                StockEntry.occurred_at.desc(),
                StockEntry.id.desc(),
            )
            .offset((page - 1) * per_page)
            .limit(per_page)
            .all()
        )
        return {
            "entries": [self.serialize(item) for item in entries],
            "total": total,
            "page": page,
            "per_page": per_page,
            "pages": max(1, (total + per_page - 1) // per_page),
            "total_quantity": round(float(total_quantity or 0), 3),
        }


class OrderVolumeService:
    """Volume de pedidos por data operacional, separado do percentual sistemico."""

    def get(self, day=None):
        day = day or current_count_date()
        item = StockRepository.orders_for_date(day)
        return item.orders if item is not None else None

    def set(self, raw_orders, day=None):
        orders, error = parse_orders(raw_orders, allow_empty=True)
        if error:
            raise StockError(error)
        day = day or current_count_date()
        cycle = current_cycle()
        if cycle is not None and cycle.status == "closed":
            raise StockError("A contagem atual ja foi finalizada.")
        item = StockRepository.orders_for_date(day)
        if item is None:
            item = OrderVolume(operational_date=day, orders=orders)
            db.session.add(item)
        else:
            item.orders = orders
        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            raise StockError("Nao foi possivel salvar a quantidade de pedidos.", 409)
        return orders
