"""Testes de endurecimento: open redirect, CSV, upload, CSP e rate limit."""

import io
import os
import tempfile
import unittest
import zipfile
from types import SimpleNamespace
from unittest.mock import patch

from flask import request
from sqlalchemy.exc import SQLAlchemyError

from app import create_app
from models import LoginAttempt
from routes.auth import safe_next
from services.auth import AuthError, AuthService
from services.reports import ReportService
from services.users import UserService
from utils.db import db
from utils.spreadsheet import (
    MAX_UNCOMPRESSED_BYTES,
    MAX_UPLOAD_BYTES,
    SpreadsheetError,
    parse_spreadsheet,
)

ADMIN_USER = "admin.seguranca"
ADMIN_PASS = "SenhaMuitoForte#2026"
TOKEN_RE = __import__("re").compile(r'name="csrf_token"\s+value="([^"]+)"')


class HardeningTestCase(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tempdir.name, "hardening.db")
        self.app = create_app({
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///" + self.db_path,
            "LOGIN_MAX_ATTEMPTS": 3,
            "LOGIN_WINDOW_MINUTES": 10,
            "LOGIN_NETWORK_MAX_ATTEMPTS": 4,
            "LOGIN_RATE_LIMIT_MODE": "ip_user_agent",
        })
        with self.app.app_context():
            UserService.provision_admin(ADMIN_USER, ADMIN_PASS, temporary=False)

    def tearDown(self):
        self._dispose(self.app)
        self.tempdir.cleanup()

    def _dispose(self, app):
        with app.app_context():
            db.session.remove()
            db.engine.dispose()

    def _token(self, client, **kwargs):
        page = client.get("/auth/login", **kwargs)
        match = TOKEN_RE.search(page.get_data(as_text=True))
        self.assertIsNotNone(match)
        return match.group(1)

    def _post_login(self, client, username, password, ip="10.0.0.1", ua="Agente-A"):
        return client.post(
            "/auth/login",
            data={
                "username": username,
                "password": password,
                "csrf_token": self._token(
                    client, environ_base={"REMOTE_ADDR": ip},
                    headers={"User-Agent": ua},
                ),
            },
            environ_base={"REMOTE_ADDR": ip},
            headers={"User-Agent": ua},
        )

    def test_safe_next_blocks_backslash_and_control_characters(self):
        self.assertEqual(safe_next("/\\evil.com"), "/")
        self.assertEqual(safe_next("/\t/evil.com"), "/")
        self.assertEqual(safe_next("//evil.com"), "/")
        self.assertEqual(safe_next("https://evil.com"), "/")
        self.assertEqual(safe_next("/historico?closing=1"), "/historico?closing=1")

        client = self.app.test_client()
        page = client.get(
            "/auth/login?next=/%5Cevil.com",
            headers={"User-Agent": "Agente-A"},
        ).get_data(as_text=True)
        self.assertIn('name="next" value="/"', page)
        self.assertNotIn("evil.com", page)

    def test_csv_export_neutralizes_formula_injection(self):
        closing = SimpleNamespace(items=[
            SimpleNamespace(
                product_name="=HYPERLINK(\"http://evil.test\")",
                od_quantity=1,
                quantity=2,
                grams=None,
                consolidated=None,
                unit="KG",
            ),
            SimpleNamespace(
                product_name="-2+3",
                od_quantity=3,
                quantity=4,
                grams=100,
                consolidated=None,
                unit="UN",
            ),
        ])
        detail = ReportService.detail_csv(closing)
        pulse = ReportService.pulse_csv(closing)
        for content in (detail, pulse):
            self.assertIn('"\'=HYPERLINK(""http://evil.test"")"', content)
            self.assertIn("'-2+3", content)

    def test_spreadsheet_upload_size_and_zip_bomb_limits(self):
        with self.assertRaises(SpreadsheetError):
            parse_spreadsheet("grande.csv", b"a" * (MAX_UPLOAD_BYTES + 1))

        row = b'<row r="1"><c r="A1"><v>1</v></c></row>'
        repetitions = MAX_UNCOMPRESSED_BYTES // len(row) + 10
        xml = b"<worksheet><sheetData>" + row * repetitions + b"</sheetData></worksheet>"
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("xl/worksheets/sheet1.xml", xml)
        payload = buffer.getvalue()
        self.assertLess(len(payload), MAX_UPLOAD_BYTES)
        with self.assertRaises(SpreadsheetError):
            parse_spreadsheet("bomba.xlsx", payload)

    def test_rate_limit_ip_and_user_agent(self):
        # 4 falhas do mesmo IP + UA (usuarios distintos) esgotam o bucket de rede.
        for username in ("desconhecido1", "desconhecido2", "desconhecido3", "desconhecido4"):
            response = self._post_login(
                self.app.test_client(), username, "SenhaErrada#2026"
            )
            self.assertEqual(response.status_code, 401)

        blocked = self._post_login(
            self.app.test_client(), ADMIN_USER, ADMIN_PASS
        )
        self.assertEqual(blocked.status_code, 429)

        # Outro UA no mesmo IP, ou mesmo UA em outro IP, seguem liberados.
        other_ua = self._post_login(
            self.app.test_client(), ADMIN_USER, ADMIN_PASS, ua="Agente-B"
        )
        self.assertEqual(other_ua.status_code, 302)
        other_ip = self._post_login(
            self.app.test_client(), ADMIN_USER, ADMIN_PASS, ip="10.0.0.2"
        )
        self.assertEqual(other_ip.status_code, 302)

        with self.app.app_context():
            buckets = [row.bucket for row in LoginAttempt.query.all()]
            self.assertTrue(all(bucket.startswith(("u:", "ipua:")) for bucket in buckets))
            self.assertFalse(any("10.0.0.1" in bucket or "Agente-A" in bucket for bucket in buckets))

    def test_rate_limit_modes_ip_and_user_agent(self):
        ip_app = create_app({
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///" + self.db_path,
            "LOGIN_MAX_ATTEMPTS": 10,
            "LOGIN_NETWORK_MAX_ATTEMPTS": 2,
            "LOGIN_RATE_LIMIT_MODE": "ip",
        })
        for index, ua in enumerate(("UA-1", "UA-2")):
            response = self._post_login(
                ip_app.test_client(),
                f"ipfail{index}",
                "SenhaErrada#2026",
                ip="198.51.100.7",
                ua=ua,
            )
            self.assertEqual(response.status_code, 401)
        blocked = self._post_login(
            ip_app.test_client(), ADMIN_USER, ADMIN_PASS,
            ip="198.51.100.7", ua="UA-3",
        )
        self.assertEqual(blocked.status_code, 429)
        allowed = self._post_login(
            ip_app.test_client(), ADMIN_USER, ADMIN_PASS,
            ip="198.51.100.8", ua="UA-1",
        )
        self.assertEqual(allowed.status_code, 302)
        self._dispose(ip_app)

        ua_app = create_app({
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///" + self.db_path,
            "LOGIN_MAX_ATTEMPTS": 10,
            "LOGIN_NETWORK_MAX_ATTEMPTS": 2,
            "LOGIN_RATE_LIMIT_MODE": "user_agent",
        })
        for index, ip in enumerate(("203.0.113.1", "203.0.113.2")):
            response = self._post_login(
                ua_app.test_client(),
                f"uafail{index}",
                "SenhaErrada#2026",
                ip=ip,
                ua="UA-Compartilhado",
            )
            self.assertEqual(response.status_code, 401)
        blocked = self._post_login(
            ua_app.test_client(), ADMIN_USER, ADMIN_PASS,
            ip="203.0.113.3", ua="UA-Compartilhado",
        )
        self.assertEqual(blocked.status_code, 429)
        allowed = self._post_login(
            ua_app.test_client(), ADMIN_USER, ADMIN_PASS,
            ip="203.0.113.1", ua="UA-Outro",
        )
        self.assertEqual(allowed.status_code, 302)
        self._dispose(ua_app)

    def test_rate_limit_is_fail_closed(self):
        with (
            self.app.test_request_context("/auth/login", environ_base={"REMOTE_ADDR": "10.0.0.9"}),
            patch("services.auth.db.session.query", side_effect=SQLAlchemyError("db indisponivel")),
        ):
            with self.assertRaises(AuthError) as caught:
                AuthService.authenticate(ADMIN_USER, ADMIN_PASS, ip="10.0.0.9")
            self.assertEqual(caught.exception.status, 429)

        with (
            self.app.test_request_context("/auth/login", environ_base={"REMOTE_ADDR": "10.0.0.9"}),
            patch("services.auth.db.session.add_all", side_effect=SQLAlchemyError("db indisponivel")),
        ):
            with self.assertRaises(AuthError) as caught:
                AuthService.authenticate(ADMIN_USER, "SenhaErrada#2026", ip="10.0.0.9")
            self.assertEqual(caught.exception.status, 429)

    def test_security_headers_csp_hsts_and_proxy_fix(self):
        client = self.app.test_client()
        response = client.get("/auth/login")
        self.assertIn("Content-Security-Policy", response.headers)
        self.assertIn("script-src 'self'", response.headers["Content-Security-Policy"])

        with patch.dict(os.environ, {"PRODUCTION": "true"}):
            secure_app = create_app({
                "TESTING": True,
                "SQLALCHEMY_DATABASE_URI": "sqlite:///" + self.db_path,
            })
            self.assertTrue(secure_app.config["SESSION_COOKIE_SECURE"])
            secured = secure_app.test_client().get("/auth/login")
            self.assertIn("max-age=", secured.headers["Strict-Transport-Security"])
        self._dispose(secure_app)

        with patch.dict(os.environ, {"TRUST_PROXY": "1", "PROXY_FIX_HOPS": "1"}):
            proxy_app = create_app({
                "TESTING": True,
                "SQLALCHEMY_DATABASE_URI": "sqlite:///" + self.db_path,
            })

            @proxy_app.after_request
            def echo_ip(response):
                response.headers["X-Observed-IP"] = request.remote_addr or ""
                return response

            proxied = proxy_app.test_client().get(
                "/auth/login", headers={"X-Forwarded-For": "203.0.113.42"}
            )
            self.assertEqual(proxied.headers["X-Observed-IP"], "203.0.113.42")
        self._dispose(proxy_app)


if __name__ == "__main__":
    unittest.main()
