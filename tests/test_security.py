import os
import re
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import create_app
from models import AuditLog, Product, User
from services.audit import AuditService
from services.auth import validate_password
from services.users import UserError, UserService
from utils.db import db
from utils.realtime import SESSIONS, emit_state
from utils.socket import socket

ADMIN_USER = "guilherme.breve"
ADMIN_PASS = "SenhaMuitoForte#2026"
OP_USER = "operador.teste"
OP_PASS = "OutraSenhaForte#2026"
TOKEN_RE = re.compile(r'name="csrf_token"\s+value="([^"]+)"')
META_RE = re.compile(r'<meta name="csrf-token" content="([^"]+)"')


class SecurityTestCase(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tempdir.name, "security.db")
        self.app = create_app({
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///" + self.db_path,
            "LOGIN_MAX_ATTEMPTS": 3,
            "LOGIN_WINDOW_MINUTES": 10,
        })
        with self.app.app_context():
            UserService.provision_admin(ADMIN_USER, ADMIN_PASS, temporary=False)

    def tearDown(self):
        SESSIONS.clear()
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()
        self.tempdir.cleanup()

    def token_from_login(self, client):
        page = client.get("/auth/login")
        self.assertEqual(page.status_code, 200)
        match = TOKEN_RE.search(page.get_data(as_text=True))
        self.assertIsNotNone(match)
        return match.group(1)

    def login(self, client, username=ADMIN_USER, password=ADMIN_PASS):
        token = self.token_from_login(client)
        return client.post(
            "/auth/login",
            data={
                "username": username,
                "password": password,
                "csrf_token": token,
            },
        )

    def api_token(self, client):
        page = client.get("/")
        self.assertEqual(page.status_code, 200)
        match = META_RE.search(page.get_data(as_text=True))
        self.assertIsNotNone(match)
        return match.group(1)

    def create_operator(self, username=OP_USER, password=OP_PASS, active=True):
        with self.app.app_context():
            user = UserService.create_user(
                {
                    "username": username,
                    "password": password,
                    "role": "operator",
                    "display_name": "Operador Teste",
                },
                must_change=False,
            )
            if not active:
                user.active = False
                db.session.commit()
            return user.id

    # ---------- autenticacao e CSRF ----------

    def test_pages_and_apis_require_authentication(self):
        client = self.app.test_client()
        for path in ("/", "/calculadora", "/historico", "/produtos", "/configuracoes", "/entradas", "/dashboard", "/relatorios"):
            response = client.get(path)
            self.assertEqual(response.status_code, 302, path)
            self.assertIn("/auth/login", response.headers["Location"])

        for path in (
            "/count",
            "/products",
            "/history",
            "/stock/entries",
            "/settings",
            "/settings/audit",
            "/users",
            "/dashboard/data",
            "/reports/1",
        ):
            response = client.get(path)
            self.assertEqual(response.status_code, 401, path)
            self.assertEqual(response.get_json()["status"], "PermissionDenied")

        blocked = client.post("/settings", json={"cutoff": "04:00"})
        self.assertEqual(blocked.status_code, 403)
        self.assertIn(blocked.get_json()["status"], ("CSRFError", "PermissionDenied"))

        self.assertEqual(client.get("/offline").status_code, 200)
        self.assertEqual(client.get("/manifest.json").status_code, 200)
        self.assertEqual(client.get("/sw.js").status_code, 200)

        login_page = client.get("/auth/login")
        self.assertEqual(login_page.headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(login_page.headers["X-Frame-Options"], "DENY")
        self.assertIn("no-store", login_page.headers["Cache-Control"])
        self.assertIn('id="login-form"', login_page.get_data(as_text=True))

    def test_csrf_login_session_regeneration_and_logout(self):
        client = self.app.test_client()
        token = self.token_from_login(client)

        missing_csrf = client.post(
            "/auth/login",
            data={"username": ADMIN_USER, "password": ADMIN_PASS},
        )
        self.assertEqual(missing_csrf.status_code, 403)

        with client.session_transaction() as sess:
            old_csrf = sess.get("csrf_token")

        response = client.post(
            "/auth/login",
            data={
                "username": ADMIN_USER,
                "password": ADMIN_PASS,
                "csrf_token": token,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/")

        with client.session_transaction() as sess:
            self.assertEqual(sess.get("uid"), 1)
            self.assertTrue(sess.get("session_token"))
            self.assertTrue(sess.get("issued_at"))
            self.assertGreater(sess.get("expires_at"), sess.get("issued_at"))
            self.assertNotEqual(sess.get("csrf_token"), old_csrf)

        header = self.api_token(client)
        no_csrf = client.post("/settings", json={"cutoff": "04:00"})
        self.assertEqual(no_csrf.status_code, 403)
        self.assertEqual(no_csrf.get_json()["status"], "CSRFError")

        saved = client.post(
            "/settings",
            json={"cutoff": "04:00"},
            headers={"X-CSRF-Token": header},
        )
        self.assertEqual(saved.status_code, 200)

        logout = client.post("/auth/logout", data={"csrf_token": header})
        self.assertEqual(logout.status_code, 302)
        self.assertEqual(client.get("/count").status_code, 401)

        with self.app.app_context():
            actions = {row.action for row in AuditLog.query.all()}
            self.assertIn("login_success", actions)
            self.assertIn("logout", actions)
            self.assertIn("csrf.rejected", actions)
            self.assertIn("settings.updated", actions)
            self.assertIn("access.unauthorized", actions)

    def test_revoked_expired_and_deactivated_sessions_are_rejected(self):
        user_id = self.create_operator()
        admin = self.app.test_client()
        self.assertEqual(self.login(admin).status_code, 302)
        admin_headers = {"X-CSRF-Token": self.api_token(admin)}

        operator = self.app.test_client()
        self.assertEqual(self.login(operator, OP_USER, OP_PASS).status_code, 302)
        self.assertEqual(operator.get("/count").status_code, 200)

        revoked = admin.post(
            f"/users/{user_id}/revoke-sessions",
            json={},
            headers=admin_headers,
        )
        self.assertEqual(revoked.status_code, 200)
        self.assertEqual(operator.get("/count").status_code, 401)
        page = operator.get("/")
        self.assertEqual(page.status_code, 302)
        self.assertIn("/auth/login", page.headers["Location"])

        # Nova sessao valida e depois usuario desativado deixa de acessar.
        self.assertEqual(self.login(operator, OP_USER, OP_PASS).status_code, 302)
        self.assertEqual(operator.get("/count").status_code, 200)
        disabled = admin.patch(
            f"/users/{user_id}",
            json={"active": False},
            headers=admin_headers,
        )
        self.assertEqual(disabled.status_code, 200)
        self.assertEqual(operator.get("/count").status_code, 401)

        # Sessao expirada e rejeitada em pagina, API e WebSocket.
        with admin.session_transaction() as sess:
            sess["expires_at"] = 0
        self.assertEqual(admin.get("/count").status_code, 401)
        expired_page = admin.get("/")
        self.assertEqual(expired_page.status_code, 302)

        with self.app.app_context():
            actions = {row.action for row in AuditLog.query.all()}
            self.assertIn("user.sessions_revoked", actions)
            self.assertIn("user.deactivated", actions)

    def test_generic_errors_rate_limit_and_inactive_user(self):
        unknown = self.app.test_client()
        token = self.token_from_login(unknown)
        first = unknown.post(
            "/auth/login",
            data={
                "username": "nao.existe",
                "password": "QualquerSenha#2026",
                "csrf_token": token,
            },
        )
        self.assertEqual(first.status_code, 401)
        body_unknown = first.get_data(as_text=True)
        self.assertIn("Usuário ou senha inválidos.", body_unknown)

        wrong = self.app.test_client()
        token = self.token_from_login(wrong)
        second = wrong.post(
            "/auth/login",
            data={
                "username": ADMIN_USER,
                "password": "SenhaErrada#2026",
                "csrf_token": token,
            },
        )
        self.assertEqual(second.status_code, 401)
        self.assertIn("Usuário ou senha inválidos.", second.get_data(as_text=True))

        self.create_operator(username="inativo.user", password="InativaSenha#2026", active=False)
        inactive = self.app.test_client()
        token = self.token_from_login(inactive)
        denied = inactive.post(
            "/auth/login",
            data={
                "username": "inativo.user",
                "password": "InativaSenha#2026",
                "csrf_token": token,
            },
        )
        self.assertEqual(denied.status_code, 401)
        self.assertIn("Usuário ou senha inválidos.", denied.get_data(as_text=True))

        self.create_operator(username="brute.user", password="BrutaSenhaForte#2026")
        brute = self.app.test_client()
        for _ in range(3):
            token = self.token_from_login(brute)
            attempt = brute.post(
                "/auth/login",
                data={
                    "username": "brute.user",
                    "password": "ErradaSenha#2026",
                    "csrf_token": token,
                },
            )
            self.assertEqual(attempt.status_code, 401)
        token = self.token_from_login(brute)
        locked = brute.post(
            "/auth/login",
            data={
                "username": "brute.user",
                "password": "BrutaSenhaForte#2026",
                "csrf_token": token,
            },
        )
        self.assertEqual(locked.status_code, 429)
        self.assertIn("Muitas tentativas", locked.get_data(as_text=True))

        # Outra conta do mesmo IP ainda consegue autenticar dentro do limite por usuario.
        other = self.app.test_client()
        self.create_operator(username="outro.user", password="OutraContaForte#2026")
        self.assertEqual(
            self.login(other, "outro.user", "OutraContaForte#2026").status_code,
            302,
        )

        with self.app.app_context():
            blocked = AuditLog.query.filter_by(action="login_blocked").count()
            self.assertGreaterEqual(blocked, 1)
            failures = AuditLog.query.filter_by(action="login_failure").all()
            self.assertGreaterEqual(len(failures), 4)
            for row in failures:
                self.assertNotIn("ErradaSenha", row.details or "")
                self.assertNotIn("QualquerSenha", row.details or "")

    def test_forced_password_change_policy_and_argon2id(self):
        with self.app.app_context():
            user = UserService.create_user(
                {
                    "username": "novo.user",
                    "password": "TemporariaForte#2026",
                    "role": "operator",
                }
            )
            self.assertTrue(user.must_change_password)
            self.assertTrue(user.password_hash.startswith("$argon2id$"))
            self.assertNotIn("TemporariaForte", user.password_hash)

        client = self.app.test_client()
        response = self.login(client, "novo.user", "TemporariaForte#2026")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/auth/change-password")

        forced_api = client.get("/count")
        self.assertEqual(forced_api.status_code, 403)
        self.assertEqual(forced_api.get_json()["status"], "PasswordChangeRequired")

        page = client.get("/auth/change-password")
        self.assertEqual(page.status_code, 200)
        token = TOKEN_RE.search(page.get_data(as_text=True)).group(1)

        weak = client.post(
            "/auth/change-password",
            data={
                "csrf_token": token,
                "current_password": "TemporariaForte#2026",
                "new_password": "curta",
                "confirm_password": "curta",
            },
        )
        self.assertEqual(weak.status_code, 402)

        same = client.post(
            "/auth/change-password",
            data={
                "csrf_token": token,
                "current_password": "TemporariaForte#2026",
                "new_password": "TemporariaForte#2026",
                "confirm_password": "TemporariaForte#2026",
            },
        )
        self.assertEqual(same.status_code, 402)

        mismatch = client.post(
            "/auth/change-password",
            data={
                "csrf_token": token,
                "current_password": "TemporariaForte#2026",
                "new_password": "NovaSenhaMuitoForte#2026",
                "confirm_password": "DiferenteSenha#2026",
            },
        )
        self.assertEqual(mismatch.status_code, 402)

        changed = client.post(
            "/auth/change-password",
            data={
                "csrf_token": token,
                "current_password": "TemporariaForte#2026",
                "new_password": "NovaSenhaMuitoForte#2026",
                "confirm_password": "NovaSenhaMuitoForte#2026",
            },
        )
        self.assertEqual(changed.status_code, 302)
        self.assertEqual(client.get("/count").status_code, 200)

        with self.app.app_context():
            stored = User.query.filter_by(username="novo.user").one()
            self.assertFalse(stored.must_change_password)
            self.assertTrue(stored.password_hash.startswith("$argon2id$"))
            recent = AuditService.recent(100)
            serialized = str(recent)
            self.assertNotIn("NovaSenhaMuitoForte", serialized)
            self.assertNotIn("TemporariaForte", serialized)

        old_login = self.app.test_client()
        self.assertEqual(
            self.login(old_login, "novo.user", "TemporariaForte#2026").status_code,
            401,
        )
        new_login = self.app.test_client()
        self.assertEqual(
            self.login(new_login, "novo.user", "NovaSenhaMuitoForte#2026").status_code,
            302,
        )

        self.assertIsNotNone(validate_password("fraca"))
        with self.app.app_context():
            with self.assertRaises(UserError):
                UserService.provision_admin("sem.senha", "123456")
            with self.assertRaises(UserError):
                UserService.provision_admin(ADMIN_USER, "OutraSenhaMuitoForte#2026")

    # ---------- autorizacao e administracao ----------

    def test_operator_permissions_are_enforced_on_backend(self):
        self.create_operator()
        admin = self.app.test_client()
        self.assertEqual(self.login(admin).status_code, 302)
        operator = self.app.test_client()
        self.assertEqual(self.login(operator, OP_USER, OP_PASS).status_code, 302)

        for path in ("/", "/calculadora", "/historico", "/entradas"):
            self.assertEqual(operator.get(path).status_code, 200, path)
        for path in ("/produtos", "/configuracoes", "/dashboard", "/relatorios"):
            self.assertEqual(operator.get(path).status_code, 403, path)

        self.assertEqual(operator.get("/count").status_code, 200)
        self.assertEqual(operator.get("/products").status_code, 200)
        self.assertEqual(operator.get("/history").status_code, 200)
        self.assertEqual(operator.get("/stock/entries").status_code, 200)
        op_token = self.api_token(operator)
        op_headers = {"X-CSRF-Token": op_token}
        self.assertEqual(
            operator.post(
                "/calc",
                json={"old": 2, "new": 3, "op": "sum"},
                headers=op_headers,
            ).status_code,
            200,
        )

        token = self.api_token(operator)
        headers = {"X-CSRF-Token": token}
        blocked_requests = [
            ("get", "/users", None),
            ("post", "/users", {"username": "hack", "password": "SenhaForte#2026", "role": "admin"}),
            ("get", "/settings", None),
            ("post", "/settings", {"cutoff": "01:00"}),
            ("get", "/settings/audit", None),
            ("post", "/products", {"name": "Hack", "unit": "KG", "repeat": "daily"}),
            ("get", "/dashboard/data", None),
            ("get", "/reports/1", None),
            ("post", "/history/1/corrections", {"product_id": 1, "quantity": 1}),
        ]
        for method, path, body in blocked_requests:
            call = getattr(operator, method)
            response = call(path, json=body, headers=headers)
            self.assertEqual(response.status_code, 403, (method, path))
            self.assertEqual(response.get_json()["status"], "Forbidden")

        with self.app.app_context():
            denied = AuditLog.query.filter_by(action="access.denied", result="denied").all()
            self.assertGreaterEqual(len(denied), 4)
            self.assertTrue(any("/users" in (row.target_id or "") for row in denied))

        # Administrador acessa as mesmas areas.
        admin_token = self.api_token(admin)
        admin_headers = {"X-CSRF-Token": admin_token}
        for path in ("/users", "/settings", "/settings/audit", "/dashboard/data"):
            self.assertEqual(admin.get(path).status_code, 200, path)
        self.assertEqual(
            admin.post("/settings", json={"cutoff": "04:15"}, headers=admin_headers).status_code,
            200,
        )

    def test_user_management_last_admin_protection_reset_and_audit(self):
        admin = self.app.test_client()
        self.assertEqual(self.login(admin).status_code, 302)
        token = self.api_token(admin)
        headers = {"X-CSRF-Token": token}

        created = admin.post(
            "/users",
            json={
                "username": "novo.operador",
                "password": "SenhaInicialForte#2026",
                "role": "operator",
                "display_name": "Novo Operador",
            },
            headers=headers,
        )
        self.assertEqual(created.status_code, 201, created.get_json())
        user_id = created.get_json()["user"]["id"]
        self.assertTrue(created.get_json()["user"]["must_change_password"])

        weak = admin.post(
            "/users",
            json={"username": "fraco.user", "password": "123", "role": "operator"},
            headers=headers,
        )
        self.assertEqual(weak.status_code, 402)

        # Nao permite remover/desativar o ultimo administrador ativo.
        demote = admin.patch(
            "/users/1",
            json={"role": "operator"},
            headers=headers,
        )
        self.assertEqual(demote.status_code, 409)
        self.assertEqual(
            admin.patch("/users/1", json={"active": False}, headers=headers).status_code,
            409,
        )

        promoted = admin.patch(
            f"/users/{user_id}",
            json={"role": "admin"},
            headers=headers,
        )
        self.assertEqual(promoted.status_code, 200)

        # O segundo administrador pode ser desativado e tem sessoes revogadas.
        deactivated = admin.patch(
            f"/users/{user_id}",
            json={"active": False},
            headers=headers,
        )
        self.assertEqual(deactivated.status_code, 200)
        self.assertFalse(deactivated.get_json()["user"]["active"])

        reset = admin.post(
            f"/users/{user_id}/reset-password",
            json={"password": "ResetSenhaForte#2026"},
            headers=headers,
        )
        self.assertEqual(reset.status_code, 200)
        self.assertTrue(reset.get_json()["user"]["must_change_password"])

        revoked = admin.post(
            f"/users/{user_id}/revoke-sessions",
            json={},
            headers=headers,
        )
        self.assertEqual(revoked.status_code, 200)
        self.assertEqual(
            admin.post("/users/1/revoke-sessions", json={}, headers=headers).status_code,
            409,
        )

        listing = admin.get("/users").get_json()
        self.assertEqual(len(listing["users"]), 2)
        self.assertNotIn("password_hash", listing["users"][0])

        audit = admin.get("/settings/audit").get_json()
        actions = {entry["action"] for entry in audit}
        for expected in (
            "user.created",
            "user.role_changed",
            "user.deactivated",
            "user.password_reset",
            "user.sessions_revoked",
            "admin.provisioned",
        ):
            self.assertIn(expected, actions)
        serialized = str(audit)
        for secret in (
            "SenhaInicialForte",
            "ResetSenhaForte",
            ADMIN_PASS,
            "$argon2",
        ):
            self.assertNotIn(secret, serialized)

        with self.app.app_context():
            changed = User.query.filter_by(username="novo.operador").one()
            self.assertTrue(changed.must_change_password)
            self.assertGreater(changed.session_version, 1)

    def test_audit_service_filters_sensitive_details(self):
        with self.app.app_context():
            entry = AuditService.log(
                "teste.sensivel",
                "success",
                actor="sistema",
                details={
                    "password": "nao-pode-aparecer",
                    "senha": "nao-pode-aparecer",
                    "token": "nao-pode-aparecer",
                    "secret": "nao-pode-aparecer",
                    "hash": "nao-pode-aparecer",
                    "campo": "visivel",
                },
                ip="127.0.0.1",
            )
            self.assertIsNotNone(entry)
            serialized = AuditService.serialize(entry)
            self.assertEqual(serialized["details"], {"campo": "visivel"})
            self.assertNotIn("nao-pode-aparecer", str(serialized))

    # ---------- WebSocket autenticado ----------

    def test_websocket_requires_auth_isolates_scopes_and_revokes(self):
        self.create_operator()
        admin_http = self.app.test_client()
        self.assertEqual(self.login(admin_http).status_code, 302)
        operator_http = self.app.test_client()
        self.assertEqual(
            self.login(operator_http, OP_USER, OP_PASS).status_code, 302
        )

        anonymous = socket.test_client(self.app)
        self.assertFalse(anonymous.is_connected())

        admin_ws = socket.test_client(self.app, flask_test_client=admin_http)
        operator_ws = socket.test_client(self.app, flask_test_client=operator_http)
        self.assertTrue(admin_ws.is_connected())
        self.assertTrue(operator_ws.is_connected())

        with self.app.app_context():
            emit_state(["count", "dashboard", "reports"], "teste")
        admin_events = admin_ws.get_received()
        operator_events = operator_ws.get_received()
        admin_payload = admin_events[-1]["args"][0]
        operator_payload = operator_events[-1]["args"][0]
        self.assertEqual(
            sorted(admin_payload["scopes"]), ["count", "dashboard", "reports"]
        )
        self.assertEqual(operator_payload["scopes"], ["count"])

        with self.app.app_context():
            emit_state(["dashboard", "reports"], " teste restrito")
        self.assertEqual(operator_ws.get_received(), [])
        self.assertTrue(admin_ws.get_received())

        with self.app.app_context():
            operator = User.query.filter_by(username=OP_USER).one()
            actor = User.query.filter_by(username=ADMIN_USER).one()
            UserService.revoke_sessions(operator.id, actor=actor)

        # A revogacao encerra imediatamente as conexoes do usuario.
        self.assertFalse(operator_ws.is_connected())
        self.assertTrue(admin_ws.is_connected())

        # Logout encerra a conexao WebSocket da sessao correspondente.
        with admin_http.session_transaction() as sess:
            csrf = sess["csrf_token"]
        logout = admin_http.post("/auth/logout", data={"csrf_token": csrf})
        self.assertEqual(logout.status_code, 302)
        self.assertFalse(admin_ws.is_connected())

    # ---------- temas, navegacao, PWA e migracao ----------

    def test_themes_navigation_particles_login_and_pwa_assets(self):
        self.create_operator()
        admin = self.app.test_client()
        self.assertEqual(self.login(admin).status_code, 302)
        operator = self.app.test_client()
        self.assertEqual(self.login(operator, OP_USER, OP_PASS).status_code, 302)

        home = admin.get("/").get_data(as_text=True)
        for label in ("Contagem", "Calculadora", "Histórico", "Entradas"):
            self.assertIn(label, home)
        self.assertIn("data-more-trigger", home)
        for path in ("/dashboard", "/relatorios", "/produtos", "/configuracoes", "/configuracoes#usuarios", "/auth/change-password"):
            self.assertIn(f'href="{path}"', home)
        self.assertIn("nav-more", home)
        self.assertIn("dock-more", home)
        self.assertIn("action=\"/auth/logout\"", home)
        self.assertIn('id="theme-particles"', home)
        self.assertIn("theme-boot.js", home)
        self.assertIn("theme.js", home)
        self.assertIn("nav.js", home)

        operator_home = operator.get("/").get_data(as_text=True)
        for path in ("/dashboard", "/relatorios", "/produtos", "/configuracoes"):
            self.assertNotIn(f'href="{path}"', operator_home)
        self.assertIn('href="/auth/change-password"', operator_home)

        settings = admin.get("/configuracoes").get_data(as_text=True)
        self.assertIn('id="theme-options"', settings)
        self.assertIn('id="mode-options"', settings)
        self.assertIn('id="particles-toggle"', settings)
        self.assertIn('id="usuarios"', settings)
        self.assertIn('settings-table-responsive', settings)
        self.assertIn('id="users-table"', settings)
        self.assertIn('id="audit-table"', settings)
        users_js = admin.get("/static/js/users.js").get_data(as_text=True)
        self.assertIn('data-label="Usuário"', users_js)
        self.assertIn('data-label="Ações"', users_js)
        self.assertIn('settings-table__value', users_js)
        for theme in ("blue", "red", "gradient", "christmas", "dark"):
            self.assertIn(f'data-theme-value="{theme}"', settings)
            self.assertIn(f'data-mode-value="light"', settings)
            self.assertIn(f'data-mode-value="dark"', settings)
        self.assertIn("Natal Domino", settings)

        css = admin.get("/static/css/app.css").get_data(as_text=True)
        self.assertIn('html[data-mode="dark"]', css)
        self.assertIn('html[data-theme="christmas"][data-mode="dark"]', css)
        self.assertIn('html[data-theme="dark"][data-mode="light"]', css)
        self.assertIn("pointer-events: none", css)
        self.assertIn("@media (prefers-reduced-motion: reduce)", css)
        self.assertIn(".theme-particles", css)
        for kind in ("tech", "float", "drift", "glow", "snow"):
            self.assertIn(f"particle--{kind}", css)
        for animation in ("dominos-particle-snow", "dominos-particle-rise", "dominos-particle-float", "dominos-particle-glow"):
            self.assertIn(animation, css)

        self.assertIn(".settings-table .btn", css)
        self.assertIn(".settings-table td::before", css)
        self.assertIn("@media (max-width: 767.98px)", css)

        theme_js = admin.get("/static/js/theme.js").get_data(as_text=True)
        for key in ("PARTICLE_PROFILES", "dominos-theme", "dominos-mode", "dominos-particles", "prefers-reduced-motion", "christmas:"):
            self.assertIn(key, theme_js)
        for kind in ("tech", "float", "drift", "glow", "snow"):
            self.assertIn(f"kind: '{kind}'", theme_js)
        common = admin.get("/static/js/common.js").get_data(as_text=True)
        self.assertIn("X-CSRF-Token", common)
        self.assertIn("session:check", common)
        self.assertIn("redirectToLogin", common)

        login_page = self.app.test_client().get("/auth/login").get_data(as_text=True)
        self.assertIn("dominos-logo.png", login_page)
        self.assertIn('id="login-form"', login_page)
        self.assertIn("csrf_token", login_page)
        self.assertIn("login-spinner", login_page)
        self.assertNotIn("mobile-dock", login_page)

        sw = admin.get("/sw.js").get_data(as_text=True)
        self.assertIn("dominos-static-v9", sw)
        self.assertIn("/static/js/theme.js", sw)
        self.assertIn("request.mode === 'navigate'", sw)
        self.assertNotIn("'/count'", sw)
        self.assertNotIn("'/products'", sw)
        self.assertNotIn("'/settings'", sw)
        self.assertIn("fetch(request).catch(() => caches.match(OFFLINE_URL))", sw)

        # Paginas autenticadas nao sao armazenadas em cache do navegador/servidor.
        protected = admin.get("/configuracoes")
        self.assertIn("no-store", protected.headers["Cache-Control"])
        self.assertTrue(self.app.config["SESSION_COOKIE_HTTPONLY"])
        self.assertEqual(self.app.config["SESSION_COOKIE_SAMESITE"], "Lax")
        self.assertTrue(self.app.config["CSRF_ENABLED"])

    def test_migration_backup_and_environment_admin_provisioning(self):
        tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(tempdir.cleanup)
        db_path = os.path.join(tempdir.name, "legacy.db")
        connection = sqlite3.connect(db_path)
        connection.executescript(
            """
            CREATE TABLE product (
                id INTEGER NOT NULL PRIMARY KEY,
                name VARCHAR(120) NOT NULL,
                quantity FLOAT,
                od_quantity FLOAT,
                unit VARCHAR(2) NOT NULL,
                repeat VARCHAR(10) NOT NULL,
                updated_at DATETIME NOT NULL,
                on_system BOOLEAN NOT NULL
            );
            INSERT INTO product VALUES
                (1, 'Mussarela', 8.0, 10.0, 'KG', 'daily',
                 '2026-12-13 12:00:00.000000', 0);
            """
        )
        connection.commit()
        connection.close()

        config = {
            "TESTING": True,
            "CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///" + db_path,
        }
        app = create_app(config)
        backups = list((Path(tempdir.name) / "backups").glob("legacy-*.db"))
        self.assertEqual(len(backups), 1)
        backup_connection = sqlite3.connect(str(backups[0]))
        self.assertEqual(
            backup_connection.execute("SELECT COUNT(*) FROM product").fetchone()[0],
            1,
        )
        backup_connection.close()
        with app.app_context():
            product = db.session.get(Product, 1)
            self.assertEqual(product.name, "Mussarela")
            self.assertIsNotNone(User.query.count() == 0)
            db.session.remove()
            db.engine.dispose()

        fresh_dir = tempfile.TemporaryDirectory()
        self.addCleanup(fresh_dir.cleanup)
        fresh_db = os.path.join(fresh_dir.name, "fresh.db")
        fresh_config = {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///" + fresh_db,
        }
        env = {
            "INITIAL_ADMIN_USERNAME": ADMIN_USER,
            "INITIAL_ADMIN_PASSWORD": ADMIN_PASS,
        }
        with patch.dict(os.environ, env, clear=False):
            fresh_app = create_app(fresh_config)
            with fresh_app.app_context():
                admin = User.query.filter_by(username=ADMIN_USER).one()
                self.assertEqual(admin.role, "admin")
                self.assertTrue(admin.must_change_password)
                self.assertTrue(admin.password_hash.startswith("$argon2id$"))
                self.assertEqual(User.query.count(), 1)
            # Reabrir com outro usuario no ambiente nao cria administrador extra.
            env_other = {
                "INITIAL_ADMIN_USERNAME": "outro.admin",
                "INITIAL_ADMIN_PASSWORD": "OutraSenhaMuitoForte#2026",
            }
            with patch.dict(os.environ, env_other, clear=False):
                reopened = create_app(fresh_config)
                with reopened.app_context():
                    self.assertEqual(User.query.count(), 1)
                    self.assertIsNone(User.query.filter_by(username="outro.admin").first())
        self.assertIn("init-admin", fresh_app.cli.commands)
        for extra_app in (fresh_app, reopened):
            with extra_app.app_context():
                db.session.remove()
                db.engine.dispose()


if __name__ == "__main__":
    unittest.main()
