from dotenv import load_dotenv

load_dotenv()  # Load .env in debug mode

import os
from pathlib import Path

from flask import Flask, render_template, send_from_directory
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
TRIGGER_RESETS = (
    "DROP TRIGGER IF EXISTS closing_block_update",
    "DROP TRIGGER IF EXISTS closing_block_delete",
    "DROP TRIGGER IF EXISTS closing_item_block_update",
    "DROP TRIGGER IF EXISTS closing_item_block_delete",
)

IMMUTABLE_TRIGGERS = (
    # A transicao open -> closed e permitida; depois disso nada mais muda
    """
    CREATE TRIGGER IF NOT EXISTS closing_block_update
    BEFORE UPDATE ON closing
    WHEN OLD.status = 'closed'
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
        _migrate_closing_cycles(connection)


def _migrate_closing_cycles(connection):
    """Substitui o fechamento unico por data pelo modelo de ciclos."""
    columns = {
        row[1]
        for row in connection.exec_driver_sql("PRAGMA table_info(closing)")
    }
    if not columns or "operational_date" in columns:
        return
    if "count_date" not in columns:
        return

    connection.exec_driver_sql("DROP TRIGGER IF EXISTS closing_block_update")
    connection.exec_driver_sql("DROP TRIGGER IF EXISTS closing_block_delete")
    connection.exec_driver_sql("DROP TABLE IF EXISTS closing_cycle_new")
    connection.exec_driver_sql(
        """
        CREATE TABLE closing_cycle_new (
            id INTEGER NOT NULL,
            type VARCHAR(10) NOT NULL,
            operational_date DATE NOT NULL,
            started_at DATETIME NOT NULL,
            finished_at DATETIME,
            status VARCHAR(10) NOT NULL,
            tolerance_json TEXT NOT NULL,
            products_count INTEGER NOT NULL,
            waste_count INTEGER NOT NULL,
            surplus_count INTEGER NOT NULL,
            PRIMARY KEY (id)
        )
        """
    )
    connection.exec_driver_sql(
        """
        INSERT INTO closing_cycle_new (
            id, type, operational_date, started_at, finished_at, status,
            tolerance_json, products_count, waste_count, surplus_count
        )
        SELECT
            id,
            'daily',
            count_date,
            COALESCE(closed_at, CURRENT_TIMESTAMP),
            closed_at,
            'closed',
            tolerance_json,
            products_count,
            waste_count,
            surplus_count
        FROM closing
        """
    )
    connection.exec_driver_sql("DROP TABLE closing")
    connection.exec_driver_sql(
        "ALTER TABLE closing_cycle_new RENAME TO closing"
    )
    connection.exec_driver_sql(
        "CREATE INDEX ix_closing_operational_date ON closing (operational_date)"
    )
    connection.exec_driver_sql(
        """
        CREATE UNIQUE INDEX uq_closing_weekly
        ON closing (operational_date) WHERE type = 'weekly'
        """
    )
    connection.exec_driver_sql(
        """
        CREATE UNIQUE INDEX uq_closing_open
        ON closing (status) WHERE status = 'open'
        """
    )


def _install_triggers():
    with db.engine.begin() as connection:
        for statement in TRIGGER_RESETS:
            connection.exec_driver_sql(statement)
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

    @app.get("/offline")
    def offline_page():
        return render_template("offline.html", active="offline")

    @app.get("/manifest.json")
    def manifest():
        response = send_from_directory(
            app.static_folder, "manifest.json", mimetype="application/manifest+json"
        )
        response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/sw.js")
    def service_worker():
        response = send_from_directory(
            app.static_folder, "sw.js", mimetype="application/javascript"
        )
        response.headers["Service-Worker-Allowed"] = "/"
        response.headers["Cache-Control"] = "no-cache"
        return response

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
