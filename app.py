from dotenv import load_dotenv

load_dotenv()  # Carrega variaveis do arquivo .env quando presentes

import getpass
import os
import secrets
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import click
from flask import (
    Flask,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.middleware.proxy_fix import ProxyFix

from models import (  # noqa: F401
    AuditLog,
    Closing,
    LoginAttempt,
    ClosingItem,
    Correction,
    OrderVolume,
    Product,
    Setting,
    StockEntry,
    User,
)
from services.audit import AuditService
from services.auth import (
    AuthService,
    csrf_token,
    csrf_valid,
    get_current_user,
)
from services.authorization import permission_required, user_permissions
from services.navigation import NavigationService
from services.users import UserError, UserService
from utils.blueprints import bps
from utils.db import db
from utils.http import is_api_request
from utils.infos import PermissionDenied
from utils.socket import socket

BASE_DIR = Path(__file__).resolve().parent

DEBUG = str(os.getenv("DEBUG")).strip().lower() in ("true", "yes", "1", "sim")
HOST = os.getenv("HOST", "0.0.0.0")
PORT = os.getenv("PORT", 5000)

DEFAULT_CSP = (
    "default-src 'self'; "
    "script-src 'self' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "font-src 'self' https://cdn.jsdelivr.net data:; "
    "img-src 'self' data:; "
    "connect-src 'self' ws: wss:; "
    "worker-src 'self'; manifest-src 'self'; "
    "object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'"
)

PAGE_ENDPOINTS = {
    "home": "count",
    "calculator_page": "calc",
    "history_page": "history",
    "reports_page": "reports",
    "products_page": "products",
    "settings_page": "settings",
    "stock_entries_page": "stock",
    "dashboard_page": "dashboard",
    "auth.change_password": "account",
    "auth.change_password_submit": "account",
}

PUBLIC_ENDPOINTS = {
    "static",
    "offline_page",
    "manifest",
    "service_worker",
    "auth.login",
    "auth.login_submit",
    "login_alias",
}

# O historico fechado e imutavel tambem no nivel do SQLite
TRIGGER_RESETS = (
    "DROP TRIGGER IF EXISTS closing_block_update",
    "DROP TRIGGER IF EXISTS closing_block_delete",
    "DROP TRIGGER IF EXISTS closing_item_block_update",
    "DROP TRIGGER IF EXISTS closing_item_block_delete",
    "DROP TRIGGER IF EXISTS stock_entry_block_update",
    "DROP TRIGGER IF EXISTS stock_entry_block_delete",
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
    # Movimentacoes de estoque sao imutaveis; so o vinculo inicial com o ciclo e permitido
    """
    CREATE TRIGGER IF NOT EXISTS stock_entry_block_delete
    BEFORE DELETE ON stock_entry
    BEGIN SELECT RAISE(ABORT, 'Movimentacao de estoque imutavel'); END
    """,
    """
    CREATE TRIGGER IF NOT EXISTS stock_entry_block_update
    BEFORE UPDATE ON stock_entry
    WHEN OLD.closing_id IS NOT NULL
        OR NEW.product_id != OLD.product_id
        OR NEW.product_name != OLD.product_name
        OR NEW.quantity != OLD.quantity
        OR NEW.unit != OLD.unit
        OR NEW.entered_quantity != OLD.entered_quantity
        OR NEW.entered_unit != OLD.entered_unit
        OR COALESCE(NEW.note, '') != COALESCE(OLD.note, '')
        OR COALESCE(NEW.actor, '') != COALESCE(OLD.actor, '')
        OR COALESCE(NEW.user_id, 0) != COALESCE(OLD.user_id, 0)
        OR NEW.occurred_at != OLD.occurred_at
        OR NEW.operational_date != OLD.operational_date
        OR NEW.created_at != OLD.created_at
    BEGIN SELECT RAISE(ABORT, 'Movimentacao de estoque imutavel'); END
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
    ("product", "category", "ALTER TABLE product ADD COLUMN category VARCHAR(60)"),
    (
        "product",
        "consumption_per_order",
        "ALTER TABLE product ADD COLUMN consumption_per_order FLOAT",
    ),
    (
        "closing",
        "orders_quantity",
        "ALTER TABLE closing ADD COLUMN orders_quantity INTEGER",
    ),
    (
        "closing",
        "default_pct",
        "ALTER TABLE closing ADD COLUMN default_pct FLOAT",
    ),
    (
        "closing",
        "entries_count",
        "ALTER TABLE closing ADD COLUMN entries_count INTEGER",
    ),
    (
        "closing_item",
        "entries_quantity",
        "ALTER TABLE closing_item ADD COLUMN entries_quantity FLOAT",
    ),
    (
        "closing_item",
        "available_quantity",
        "ALTER TABLE closing_item ADD COLUMN available_quantity FLOAT",
    ),
    (
        "closing_item",
        "orders_quantity",
        "ALTER TABLE closing_item ADD COLUMN orders_quantity INTEGER",
    ),
    (
        "closing_item",
        "consumption_reference",
        "ALTER TABLE closing_item ADD COLUMN consumption_reference FLOAT",
    ),
    (
        "closing_item",
        "expected_consumption",
        "ALTER TABLE closing_item ADD COLUMN expected_consumption FLOAT",
    ),
    (
        "closing_item",
        "real_consumption",
        "ALTER TABLE closing_item ADD COLUMN real_consumption FLOAT",
    ),
    (
        "closing_item",
        "consumption_source",
        "ALTER TABLE closing_item ADD COLUMN consumption_source VARCHAR(24)",
    ),
    (
        "closing_item",
        "deviation_abs",
        "ALTER TABLE closing_item ADD COLUMN deviation_abs FLOAT",
    ),
    (
        "closing_item",
        "deviation_pct",
        "ALTER TABLE closing_item ADD COLUMN deviation_pct FLOAT",
    ),
    (
        "closing_item",
        "surplus_estimated",
        "ALTER TABLE closing_item ADD COLUMN surplus_estimated FLOAT",
    ),
    (
        "closing_item",
        "waste_estimated",
        "ALTER TABLE closing_item ADD COLUMN waste_estimated FLOAT",
    ),
    (
        "closing",
        "opened_by_id",
        "ALTER TABLE closing ADD COLUMN opened_by_id INTEGER",
    ),
    (
        "closing",
        "closed_by_id",
        "ALTER TABLE closing ADD COLUMN closed_by_id INTEGER",
    ),
    (
        "stock_entry",
        "user_id",
        "ALTER TABLE stock_entry ADD COLUMN user_id INTEGER",
    ),
    (
        "correction",
        "created_by_id",
        "ALTER TABLE correction ADD COLUMN created_by_id INTEGER",
    ),
    (
        "closing_item",
        "waste_pct",
        "ALTER TABLE closing_item ADD COLUMN waste_pct FLOAT",
    ),
    (
        "closing_item",
        "surplus_pct",
        "ALTER TABLE closing_item ADD COLUMN surplus_pct FLOAT",
    ),
    (
        "closing_item",
        "expected_final_balance",
        "ALTER TABLE closing_item ADD COLUMN expected_final_balance FLOAT",
    ),
)


def _default_db_uri():
    return "sqlite:///" + str(BASE_DIR / "instance" / "contagem.db")


def _env_bool(name, default=False):
    raw = os.getenv(name)
    if raw is None:
        return default
    return str(raw).strip().lower() in ("1", "true", "yes", "sim")


def _sqlite_path(uri):
    if not uri or not uri.startswith("sqlite:///"):
        return None
    path = uri[len("sqlite:///"):]
    if not path or path == ":memory:":
        return None
    return Path(path)


def _needs_migration(path):
    """Detecta migracoes pendentes antes de alterar o banco existente."""
    connection = sqlite3.connect(str(path))
    try:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        if not tables:
            return False
        if "user" not in tables or "audit_log" not in tables:
            return True
        for table, column, _ in MIGRATIONS:
            if table not in tables:
                continue
            columns = {
                row[1]
                for row in connection.execute(f"PRAGMA table_info({table})")
            }
            if columns and column not in columns:
                return True
        if "closing" in tables:
            columns = {
                row[1]
                for row in connection.execute("PRAGMA table_info(closing)")
            }
            if "count_date" in columns and "operational_date" not in columns:
                return True
        return False
    finally:
        connection.close()


def _backup_before_migrations(app):
    """Copia o SQLite com backup API antes de qualquer migracao estrutural."""
    path = _sqlite_path(app.config.get("SQLALCHEMY_DATABASE_URI"))
    if path is None or not path.exists() or path.stat().st_size == 0:
        return None
    if not _needs_migration(path):
        return None

    backup_dir = path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = backup_dir / f"{path.stem}-{stamp}.db"
    source = sqlite3.connect(str(path))
    destination = sqlite3.connect(str(target))
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()
    return target


def _apply_migrations(connection):
    for table, column, statement in MIGRATIONS:
        existing = {
            row[1]
            for row in connection.exec_driver_sql(f"PRAGMA table_info({table})")
        }
        if existing and column not in existing:
            connection.exec_driver_sql(statement)


def _migrate_schema():
    with db.engine.begin() as connection:
        _apply_migrations(connection)
        _migrate_closing_cycles(connection)
        # A recriacao do fechamento legado pode remover colunas recem-criadas
        _apply_migrations(connection)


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


def _load_secret_key(app):
    if app.config.get("SECRET_KEY"):
        return
    env_key = os.getenv("SECRET_KEY")
    if env_key:
        app.config["SECRET_KEY"] = env_key
        return
    if app.config.get("TESTING"):
        app.config["SECRET_KEY"] = secrets.token_hex(32)
        return
    secret_file = Path(app.instance_path) / ".secret_key"
    if secret_file.exists():
        value = secret_file.read_text().strip()
        if value:
            app.config["SECRET_KEY"] = value
            return
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    value = secrets.token_hex(32)
    secret_file.write_text(value)
    try:
        os.chmod(secret_file, 0o600)
    except OSError:
        pass
    app.config["SECRET_KEY"] = value


def _configure_security(app, config=None):
    app.config.setdefault("SESSION_COOKIE_HTTPONLY", True)
    if not app.config.get("SESSION_COOKIE_SAMESITE"):
        app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config.setdefault("SESSION_COOKIE_NAME", "dominos_session")
    raw_secure = os.getenv("SESSION_COOKIE_SECURE")
    if raw_secure is not None:
        app.config["SESSION_COOKIE_SECURE"] = _env_bool("SESSION_COOKIE_SECURE", False)
    elif not config or "SESSION_COOKIE_SECURE" not in config:
        # Flask ja traz SESSION_COOKIE_SECURE=False no default_config.
        app.config["SESSION_COOKIE_SECURE"] = (
            str(os.getenv("FLASK_ENV", "")).lower() == "production"
            or _env_bool("PRODUCTION", False)
        )
    if "PERMANENT_SESSION_LIFETIME" not in app.config:
        minutes = int(os.getenv("SESSION_MINUTES", "60") or "60")
        app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(
            minutes=max(5, minutes)
        )
    app.config.setdefault("CONTENT_SECURITY_POLICY", DEFAULT_CSP)
    app.config.setdefault("CSRF_ENABLED", True)
    app.config.setdefault("LOGIN_MAX_ATTEMPTS", 5)
    app.config.setdefault("LOGIN_WINDOW_MINUTES", 10)
    app.config.setdefault(
        "LOGIN_RATE_LIMIT_MODE",
        os.getenv("LOGIN_RATE_LIMIT_MODE", "ip_user_agent"),
    )
    if "LOGIN_NETWORK_MAX_ATTEMPTS" not in app.config:
        raw_limit = os.getenv("LOGIN_NETWORK_MAX_ATTEMPTS")
        if raw_limit:
            app.config["LOGIN_NETWORK_MAX_ATTEMPTS"] = int(raw_limit)
    _load_secret_key(app)


def _provision_initial_admin(app):
    """Provisiona o administrador inicial por ambiente, somente em banco sem usuarios."""
    password = os.getenv("INITIAL_ADMIN_PASSWORD")
    if not password:
        return
    username = os.getenv("INITIAL_ADMIN_USERNAME", "guilherme.breve")
    with app.app_context():
        if User.query.count() > 0:
            return
        try:
            user = UserService.provision_admin(
                username, password, temporary=True
            )
            app.logger.warning(
                "Administrador inicial provisionado via ambiente: %s (troca de senha obrigatoria)",
                user.username,
            )
        except UserError as error:
            raise RuntimeError(
                "Falha ao provisionar administrador inicial: " + error.message
            )


def create_app(config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config["SQLALCHEMY_DATABASE_URI"] = (
        os.getenv("DB_URI") or _default_db_uri()
    )
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["JSON_SORT_KEYS"] = False
    if config:
        app.config.update(config)

    _configure_security(app, config)
    os.makedirs(app.instance_path, exist_ok=True)

    if _env_bool("TRUST_PROXY", False):
        hops = max(1, int(os.getenv("PROXY_FIX_HOPS", "1") or "1"))
        app.wsgi_app = ProxyFix(
            app.wsgi_app, x_for=hops, x_proto=hops, x_host=hops, x_port=hops
        )

    socket.init_app(app=app)
    db.init_app(app)

    for blueprint in bps:
        app.register_blueprint(blueprint, url_prefix=bps[blueprint])

    @app.before_request
    def security_guard():
        endpoint = request.endpoint
        if endpoint == "static":
            return None

        if request.method in ("POST", "PUT", "PATCH", "DELETE") and not csrf_valid():
            AuditService.log(
                "csrf.rejected",
                "denied",
                actor=session.get("uid") or "anonimo",
                target_type="route",
                target_id=request.path,
                details={"method": request.method},
                ip=request.remote_addr,
            )
            if is_api_request():
                return jsonify({
                    "ok": False,
                    "msg": "Sessão inválida ou token CSRF ausente. Recarregue a página.",
                    "status": "CSRFError",
                }), 403
            return render_template(
                "403.html",
                message="Sessão inválida ou token CSRF ausente. Recarregue a página e tente novamente.",
            ), 403

        user = None
        if session.get("uid"):
            user = AuthService.load_request_user()
        g.user = user

        if endpoint in PUBLIC_ENDPOINTS:
            return None

        if user is None:
            if is_api_request():
                AuditService.log(
                    "access.unauthorized",
                    "denied",
                    actor="anonimo",
                    target_type="route",
                    target_id=request.path,
                    details={"method": request.method},
                    ip=request.remote_addr,
                )
                return PermissionDenied("Autenticação obrigatória.")
            next_url = request.full_path if request.query_string else request.path
            return redirect(url_for("auth.login", next=next_url))

        if user.must_change_password and endpoint not in (
            "auth.change_password",
            "auth.change_password_submit",
            "auth.logout",
        ):
            if is_api_request():
                return jsonify({
                    "ok": False,
                    "msg": "Altere sua senha para continuar.",
                    "status": "PasswordChangeRequired",
                }), 403
            return redirect(url_for("auth.change_password"))
        return None

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        csp = app.config.get("CONTENT_SECURITY_POLICY")
        if csp:
            response.headers.setdefault("Content-Security-Policy", csp)
        if app.config.get("SESSION_COOKIE_SECURE"):
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000"
            )
        path = request.path
        if (
            path != "/offline"
            and not path.startswith("/static/")
            and path not in ("/manifest.json", "/sw.js")
        ):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
            response.headers["Pragma"] = "no-cache"
        return response

    @app.context_processor
    def inject_navigation():
        user = getattr(g, "user", None)
        active = PAGE_ENDPOINTS.get(request.endpoint)
        current = UserService.serialize(user) if user is not None else None
        return {
            "current_user": current,
            "navigation": NavigationService.for_user(user, active=active),
            "csrf_token_value": csrf_token() if user is not None else "",
            "can": lambda permission: permission in user_permissions(user),
            "is_admin": bool(user is not None and user.role == "admin"),
        }

    @app.get("/")
    @permission_required("count.view", api=False)
    def home():
        return render_template("index.html", active="count")

    @app.get("/calculadora")
    @permission_required("calc.use", api=False)
    def calculator_page():
        return render_template("calc.html", active="calc")

    @app.get("/historico")
    @permission_required("history.view", api=False)
    def history_page():
        return render_template("history.html", active="history")

    @app.get("/relatorios")
    @permission_required("reports.view", api=False)
    def reports_page():
        return render_template("reports.html", active="reports")

    @app.get("/produtos")
    @permission_required("products.manage", api=False)
    def products_page():
        return render_template("products.html", active="products")

    @app.get("/configuracoes")
    @permission_required("settings.manage", api=False)
    def settings_page():
        return render_template("settings.html", active="settings")

    @app.get("/entradas")
    @permission_required("stock.view", api=False)
    def stock_entries_page():
        return render_template("stock.html", active="stock")

    @app.get("/dashboard")
    @permission_required("dashboard.view", api=False)
    def dashboard_page():
        return render_template("dashboard.html", active="dashboard")

    @app.get("/login")
    def login_alias():
        next_url = request.args.get("next")
        if next_url:
            return redirect(url_for("auth.login", next=quote(next_url)))
        return redirect(url_for("auth.login"))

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

    @app.cli.command("init-admin")
    @click.option(
        "--username",
        default="guilherme.breve",
        show_default=True,
        help="Identificador do administrador inicial.",
    )
    @click.option(
        "--temporary",
        is_flag=True,
        help="Exige definicao de nova senha no primeiro acesso.",
    )
    def init_admin_command(username, temporary):
        """Provisiona o administrador inicial sem senha fixa no codigo."""
        password = getpass.getpass("Senha do administrador: ")
        confirm = getpass.getpass("Confirme a senha: ")
        if password != confirm:
            raise click.ClickException("As senhas informadas nao conferem.")
        with app.app_context():
            try:
                user = UserService.provision_admin(
                    username, password, temporary=temporary
                )
            except UserError as error:
                raise click.ClickException(error.message)
            click.echo(f"Administrador provisionado com sucesso: {user.username}")

    with app.app_context():
        _backup_before_migrations(app)
        db.create_all()
        _migrate_schema()
        _install_triggers()

    _provision_initial_admin(app)
    return app


app = create_app()

if __name__ == "__main__":
    if (
        DEBUG
        and HOST not in ("127.0.0.1", "localhost", "::1")
        and not _env_bool("ALLOW_REMOTE_DEBUG", False)
    ):
        raise RuntimeError(
            "DEBUG nao pode ser usado com HOST externo; use somente em 127.0.0.1 "
            "ou defina ALLOW_REMOTE_DEBUG=1 em ambiente isolado."
        )
    socket.run(
        app=app,
        debug=DEBUG,
        host=HOST,
        port=PORT,
        allow_unsafe_werkzeug=DEBUG,
    )
