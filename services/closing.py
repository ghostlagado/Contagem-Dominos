"""Servicos de abertura, fechamento e correcoes de ciclos."""

from models.counting import Closing, Correction
from utils.counting import (
    ClosingError,
    close_cycle,
    current_cycle,
    open_cycle,
)
from utils.db import db


def _current_user_id():
    try:
        from services.auth import get_current_user

        user = get_current_user()
        return user.id if user is not None else None
    except RuntimeError:
        return None


class ClosingService:
    @staticmethod
    def open(requested_type=None):
        return open_cycle(requested_type, user_id=_current_user_id())

    @staticmethod
    def close_current():
        return close_cycle(user_id=_current_user_id())

    @staticmethod
    def add_correction(cycle, product_id, quantity, reason=None):
        if cycle.status != "closed":
            raise ClosingError(
                "Fechamento ainda aberto: correcoes nao permitidas."
            )
        item = next(
            (row for row in cycle.items if row.product_id == product_id), None
        )
        if item is None:
            raise ClosingError("Produto nao faz parte deste fechamento.")
        correction = Correction(
            closing_id=cycle.id,
            product_id=item.product_id,
            product_name=item.product_name,
            quantity=quantity,
            reason=(reason or "").strip() or None,
            created_by_id=_current_user_id(),
        )
        db.session.add(correction)
        db.session.commit()
        return correction

    @staticmethod
    def current():
        return current_cycle()

    @staticmethod
    def get(closing_id):
        return db.session.get(Closing, closing_id)
