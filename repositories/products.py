from sqlalchemy import func

from models.product import Product
from utils.db import db


class ProductRepository:
    @staticmethod
    def get(product_id):
        return db.session.get(Product, product_id)

    @staticmethod
    def list(term=None):
        query = Product.query
        if term:
            query = query.filter(func.lower(Product.name).like(f"%{term.lower()}%"))
        return query.order_by(Product.name.asc()).all()

    @staticmethod
    def by_name(name):
        return Product.query.filter(func.lower(Product.name) == name.lower()).first()

    @staticmethod
    def by_name_excluding(name, product_id):
        return (
            Product.query.filter(func.lower(Product.name) == name.lower())
            .filter(Product.id != product_id)
            .first()
        )
