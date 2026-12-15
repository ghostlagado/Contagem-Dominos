from repositories.products import ProductRepository
from utils.db import db


class InventoryRepository:
    @staticmethod
    def products(term=None):
        return ProductRepository.list(term)

    @staticmethod
    def find(product_id):
        return ProductRepository.get(product_id)
