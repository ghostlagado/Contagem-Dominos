from flask import Blueprint, request as rq
from utils.infos import BadRequest, Created, Success
from utils.db import db
from models.product import Product

# Blueprint dos prosutos
products_bp = Blueprint("Produtos", __name__)

@products_bp.get("")
def get():
    id = rq.args.get("id")
    # Obtem o produto do id
    if id: products = Product.query.filter(Product.id == id).all()
    # Obtem todos produts cadastrados
    else: products = Product.query.all()

    # Itera e gera o dicionario de retorno
    return [
        {
            "id": product.id,
            "name": product.name,
            "old_quantity": product.old_quantity,
            "quantity": product.quantity,
            "updated_at": product.updated_at,
            "on_system": product.on_system
        } for product in products
    ], 200

@products_bp.post("")
def create():
    # Dados do produto
    data = rq.form
    print(data)
    name = data.get("name")
    quantity = data.get("quantity")

    # Caso nao seja passado nome nem quantidade
    if not name or not quantity: return BadRequest()

    # Criação do produto
    new_product = Product(
        name=name, 
        quantity=quantity 
    )
    db.session.add(new_product)
    db.session.commit()

    return Created()

@products_bp.patch("")
def update():
    id = rq.args.get("id")
    # Obter produto alvo
    prod = Product.query.filter(Product.id == id).first_or_404()

    # Dados para atualização
    data = rq.form
    name = data.get("name")
    if name: prod.name = name

    quantity = data.get("quantity")
    if quantity:
        prod.old_quantity = prod.quantity
        prod.quantity = quantity

    db.session.commit()
    return Success("Alterado com sucesso!")

@products_bp.delete("")
def delete():
    # Seleciona o produto
    id = rq.args.get("id")
    prod = Product.query.filter_by(id=id).first_or_404()

    # Remove o produto
    db.session.delete(prod)
    db.session.commit()
    return Success("Removido com sucesso")