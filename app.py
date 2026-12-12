from dotenv import load_dotenv

load_dotenv()  # Load .env in debug mode

import os
from pathlib import Path

from flask import Flask, render_template
from sqlalchemy import text

from models import Closing, ClosingItem, Correction, Product, Setting  # noqa: F401
from utils.blueprints import bps
from utils.db import db
from utils.socket import socket

BASE_DIR = Path(__file__).resolve().parent

DEBUG = str(os.getenv("DEBUG"))
DEBUG = True if DEBUG.upper() in ("TRUE", "YES") else False
HOST = os.getenv("HOST", "0.0.0.0")
PORT = os.getenv("PORT", 5000)

# O historico fechado e imutavel tambem no nivel do SQLite
IMMUTABLE_TRIGGERS = (
    """
    CREATE TRIGGER IF NOT EXISTS closing_block_update
    BEFORE UPDATE ON closing
    BEGIN SELECT RAISE(ABORT, 'Fechamento imutavel'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS closing_block_delete
    BEFORE DELETE ON closing
    BEGIN SELECT RAISE(ABORT, 'Fechamento imutavel'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS closing_item_block_update
    BEFORE UPDATE ON closing_item
    BEGIN SELECT RAISE(ABORT, 'Item de fechamento imutavel'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS closing_item_block_delete
    BEFORE DELETE ON closing_item
    BEGIN SELECT RAISE(ABORT, 'Item de fechamento imutavel'); END
    """,
)


# Migracoes aditivas compativeis com bancos ja existentes
MIGRATIONS = (
    ("product", "grams", "ALTER TABLE product ADD COLUMN grams FLOAT"),
    (
        "closing_item",
        "grams",
        "ALTER TABLE closing_item ADD COLUMN grams FLOAT",
    ),
    (
        "closing_item",
        "consolidated",
        "ALTER TABLE closing_item ADD COLUMN consolidated FLOAT",
    ),
)


def _default_db_uri():
    return "sqlite:///" + str(BASE_DIR / "instance" / "contagem.db")


def _migrate_schema():
    with db.engine.begin() as connection:
        for table, column, statement in MIGRATIONS:
            existing = {
                row[1]
                for row in connection.exec_driver_sql(
                    f"PRAGMA table_info({table})"
                )
            }
            if existing and column not in existing:
                connection.exec_driver_sql(statement)


def _install_triggers():
    with db.engine.begin() as connection:
        for statement in IMMUTABLE_TRIGGERS:
            connection.execute(text(statement))


def create_app(config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config["SQLALCHEMY_DATABASE_URI"] = (
        os.getenv("DB_URI") or _default_db_uri()
    )
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["JSON_SORT_KEYS"] = False
    if config:
        app.config.update(config)

    os.makedirs(app.instance_path, exist_ok=True)

    socket.init_app(app=app)
    db.init_app(app)

    for blueprint in bps:
        app.register_blueprint(blueprint, url_prefix=bps[blueprint])

    @app.get("/")
    def home():
        return render_template("index.html", active="count")

    @app.get("/calculadora")
    def calculator_page():
        return render_template("calc.html", active="calc")

    @app.get("/historico")
    def history_page():
        return render_template("history.html", active="history")

    @app.get("/relatorios")
    def reports_page():
        return render_template("reports.html", active="reports")

    @app.get("/produtos")
    def products_page():
        return render_template("products.html", active="products")

    @app.get("/configuracoes")
    def settings_page():
        return render_template("settings.html", active="settings")

    with app.app_context():
        db.create_all()
        _migrate_schema()
        _install_triggers()

    return app


app = create_app()

if __name__ == "__main__":
    socket.run(
        app=app,
        debug=DEBUG,
        host=HOST,
        port=PORT,
        allow_unsafe_werkzeug=True,
    )
