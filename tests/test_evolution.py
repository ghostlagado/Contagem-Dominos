import os
import tempfile
import threading
import unittest
from unittest.mock import patch

from sqlalchemy import text

from app import create_app
from models import Closing, ClosingItem, Product, StockEntry
from utils.db import db

MONDAY = "2026-12-14"
TUESDAY = "2026-12-15"
SUNDAY = "2026-12-13"


class EvolutionTestCase(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        db_path = os.path.join(self.tempdir.name, "evolution.db")
        self.app = create_app({
            "TESTING": True,
            "CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///" + db_path,
        })
        self.client = self.app.test_client()
        os.environ["COUNT_DATE"] = MONDAY
        with self.app.app_context():
            from services.users import UserService

            UserService.provision_admin(
                "guilherme.breve", "SenhaSegura#2026", temporary=False
            )
            db.session.add_all([
                Product(name="Mussarela", unit="KG", repeat="daily", od_quantity=10.0),
                Product(name="Presunto", unit="KG", repeat="daily", od_quantity=5.0),
                Product(name="Caixa", unit="UN", repeat="daily", od_quantity=25.0),
                Product(name="Farinha", unit="KG", repeat="weekly", od_quantity=20.0),
            ])
            db.session.commit()
        response = self.login(self.client)
        self.assertEqual(response.status_code, 302)

    def login(self, client):
        return client.post(
            "/auth/login",
            data={
                "username": "guilherme.breve",
                "password": "SenhaSegura#2026",
            },
        )

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()
        self.tempdir.cleanup()
        os.environ.pop("COUNT_DATE", None)

    def set_day(self, day):
        os.environ["COUNT_DATE"] = day

    def product(self, name):
        with self.app.app_context():
            return Product.query.filter_by(name=name).one()

    def product_id(self, name):
        return self.product(name).id

    def open_cycle(self, cycle_type=None):
        body = {} if cycle_type is None else {"type": cycle_type}
        response = self.client.post("/count/open", json=body)
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()["cycle"]

    def patch_quantity(self, name, quantity):
        return self.client.patch(
            f"/count/item/{self.product_id(name)}",
            json={"quantity": quantity},
        )

    def add_entry(self, name, quantity, unit=None, **extra):
        body = {"product_id": self.product_id(name), "quantity": quantity}
        if unit:
            body["unit"] = unit
        body.update(extra)
        return self.client.post("/stock/entries", json=body)

    def fill_daily(self, values):
        for name, quantity in values.items():
            response = self.patch_quantity(name, quantity)
            self.assertEqual(response.status_code, 200, response.get_json())

    def close_day(self):
        return self.client.post("/count/close", json={"confirm": True})

    def product_from_count(self, name):
        data = self.client.get("/count").get_json()
        return next(item for item in data["products"] if item["name"] == name)

    # ---------- entradas de estoque ----------

    def test_stock_entries_affect_availability_without_false_surplus(self):
        cycle = self.open_cycle()
        response = self.add_entry("Mussarela", 135, "KG", note="Entrega distribuidor")
        self.assertEqual(response.status_code, 201, response.get_json())
        entry = response.get_json()["entry"]
        self.assertEqual(entry["quantity"], 135.0)
        self.assertEqual(entry["unit"], "KG")
        self.assertEqual(entry["product_name"], "Mussarela")
        self.assertEqual(entry["closing_id"], cycle["id"])
        self.assertEqual(entry["operational_date"], MONDAY)
        self.assertEqual(entry["actor"], "guilherme.breve")

        item = self.product_from_count("Mussarela")
        self.assertEqual(item["entries_quantity"], 135.0)
        self.assertEqual(item["available_quantity"], 145.0)

        # 10 anterior + 135 entrada = 145 disponiveis; contar 140 gera consumo
        # normal, nunca sobra falsa de +1300% sobre o anterior isoladamente.
        updated = self.patch_quantity("Mussarela", 140)
        self.assertEqual(updated.status_code, 200, updated.get_json())
        product = updated.get_json()["product"]
        self.assertEqual(product["consumption_source"], "no_orders")
        self.assertEqual(product["variation"]["status"], "no_orders")
        self.assertIsNone(product["variation"]["diff"])
        self.assertIsNone(product["expected_consumption"])
        self.assertIsNone(product["waste_estimated"])
        self.assertIsNone(product["surplus_estimated"])
        self.assertAlmostEqual(product["real_consumption"], 5.0, places=3)
        self.assertEqual(product["available_quantity"], 145.0)

    def test_multiple_entries_grams_conversion_and_validation(self):
        self.open_cycle()
        self.assertEqual(self.add_entry("Mussarela", 135, "KG").status_code, 201)
        response = self.add_entry("Mussarela", 500, "GR", note="Ajuste")
        self.assertEqual(response.status_code, 201, response.get_json())
        entry = response.get_json()["entry"]
        self.assertEqual(entry["entered_quantity"], 500.0)
        self.assertEqual(entry["entered_unit"], "GR")
        self.assertAlmostEqual(entry["quantity"], 0.5, places=3)

        item = self.product_from_count("Mussarela")
        self.assertAlmostEqual(item["entries_quantity"], 135.5, places=3)
        self.assertAlmostEqual(item["available_quantity"], 145.5, places=3)

        listing = self.client.get("/stock/entries?for-test=1").get_json()
        self.assertEqual(listing["total"], 2)
        self.assertAlmostEqual(listing["total_quantity"], 135.5, places=3)
        paged = self.client.get("/stock/entries?per_page=1&page=2").get_json()
        self.assertEqual(paged["pages"], 2)
        self.assertEqual(len(paged["entries"]), 1)

        self.assertEqual(self.add_entry("Caixa", 5, "KG").status_code, 402)
        self.assertEqual(self.add_entry("Mussarela", 5, "UN").status_code, 402)
        self.assertEqual(self.add_entry("Mussarela", 0, "KG").status_code, 402)
        self.assertEqual(self.add_entry("Mussarela", "abc", "KG").status_code, 402)
        self.assertEqual(
            self.add_entry("Mussarela", 999999999999, "KG").status_code, 402
        )
        self.assertEqual(
            self.add_entry("Mussarela", 1, "KG", note="x" * 301).status_code, 402
        )
        self.assertEqual(
            self.add_entry("Mussarela", 1, "KG", occurred_at="invalida").status_code,
            402,
        )
        missing = self.client.post(
            "/stock/entries", json={"product_id": 999999, "quantity": 1}
        )
        self.assertEqual(missing.status_code, 404)

    def test_stock_entries_are_immutable_and_emit_after_persistence(self):
        self.open_cycle()
        with patch("routes.stock.emit_state") as emit:
            response = self.add_entry("Mussarela", 135, "KG")
            self.assertEqual(response.status_code, 201)
            emit.assert_called_once()
            self.assertIn("stock", emit.call_args.args[0])
            entry_id = response.get_json()["entry"]["id"]

            emit.reset_mock()
            self.assertEqual(self.add_entry("Mussarela", -1, "KG").status_code, 402)
            emit.assert_not_called()

        self.assertEqual(self.client.delete(f"/stock/entries/{entry_id}").status_code, 409)
        self.assertEqual(
            self.client.patch(
                f"/stock/entries/{entry_id}", json={"quantity": 1}
            ).status_code,
            409,
        )

        with self.app.app_context():
            with self.assertRaises(Exception):
                db.session.execute(
                    text("UPDATE stock_entry SET quantity = 999 WHERE id = :id"),
                    {"id": entry_id},
                )
                db.session.commit()
            db.session.rollback()
            with self.assertRaises(Exception):
                db.session.execute(
                    text("DELETE FROM stock_entry WHERE id = :id"),
                    {"id": entry_id},
                )
                db.session.commit()
            db.session.rollback()
            stored = db.session.get(StockEntry, entry_id)
            self.assertEqual(stored.quantity, 135.0)

        # O fechamento preserva a entrada e nao pode ser apagado/alterado.
        response = self.close_day()
        self.assertEqual(response.status_code, 402)  # pendentes ainda

    # ---------- analise de consumo ----------

    def test_consumption_with_orders_and_product_reference(self):
        pid = self.product_id("Mussarela")
        response = self.client.patch(
            f"/products?id={pid}",
            json={"consumption_per_order": 0.150, "category": "Queijos"},
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        self.open_cycle()
        orders = self.client.post("/count/orders", json={"orders": 115})
        self.assertEqual(orders.status_code, 200, orders.get_json())
        self.assertEqual(orders.get_json()["orders_quantity"], 115)

        self.assertEqual(self.add_entry("Mussarela", 135, "KG").status_code, 201)
        self.fill_daily({"Mussarela": 130, "Presunto": 5, "Caixa": 25})

        mussarela = self.product_from_count("Mussarela")
        self.assertEqual(mussarela["orders_quantity"], 115)
        self.assertEqual(mussarela["consumption_source"], "orders_reference")
        self.assertAlmostEqual(mussarela["expected_consumption"], 17.25, places=3)
        self.assertAlmostEqual(mussarela["real_consumption"], 15.0, places=3)
        self.assertAlmostEqual(mussarela["deviation_abs"], -2.25, places=3)
        self.assertAlmostEqual(mussarela["deviation_pct"], 13.04, places=2)
        self.assertAlmostEqual(mussarela["surplus_estimated"], 2.25, places=3)
        self.assertAlmostEqual(mussarela["waste_estimated"], 0.0, places=3)
        self.assertEqual(mussarela["variation"]["status"], "below_expected")
        self.assertAlmostEqual(mussarela["variation"]["diff"], -2.25, places=3)

        presunto = self.product_from_count("Presunto")
        self.assertEqual(presunto["consumption_source"], "missing_reference")
        self.assertIsNone(presunto["expected_consumption"])
        self.assertIsNone(presunto["deviation_abs"])

        self.assertEqual(self.close_day().status_code, 201)
        with self.app.app_context():
            closing = Closing.query.filter_by(status="closed").one()
            item = ClosingItem.query.filter_by(
                closing_id=closing.id, product_name="Mussarela"
            ).one()
            self.assertEqual(closing.orders_quantity, 115)
            self.assertEqual(closing.entries_count, 1)
            self.assertAlmostEqual(item.expected_consumption, 17.25, places=3)
            self.assertAlmostEqual(item.real_consumption, 15.0, places=3)
            self.assertEqual(item.consumption_source, "orders_reference")
            self.assertAlmostEqual(item.entries_quantity, 135.0, places=3)
            closing_id = closing.id

        # Alterar cadastro depois do fechamento nao pode reescrever o snapshot.
        self.client.patch(
            f"/products?id={pid}", json={"consumption_per_order": 0.5}
        )
        detail = self.client.get(f"/history/{closing_id}").get_json()
        item = next(row for row in detail["items"] if row["product_name"] == "Mussarela")
        self.assertAlmostEqual(item["expected_consumption"], 17.25, places=3)
        self.assertAlmostEqual(item["consumption_reference"], 0.15, places=3)

        # Sem ciclo aberto, pedidos nao podem ser alterados.
        blocked = self.client.post("/count/orders", json={"orders": 200})
        self.assertEqual(blocked.status_code, 409)

    def test_consumption_without_orders_has_no_fabricated_expected(self):
        settings = self.client.get("/settings").get_json()
        self.assertEqual(settings["default_pct"], 20.0)
        self.assertEqual(settings["default_pct_default"], 20.0)

        self.open_cycle()
        self.assertEqual(self.add_entry("Mussarela", 135, "KG").status_code, 201)
        self.fill_daily({"Mussarela": 130, "Presunto": 5, "Caixa": 25})
        mussarela = self.product_from_count("Mussarela")
        self.assertEqual(mussarela["consumption_source"], "no_orders")
        self.assertEqual(mussarela["variation"]["status"], "no_orders")
        self.assertNotIn("default_pct", mussarela)
        self.assertIsNone(mussarela["expected_consumption"])
        self.assertAlmostEqual(mussarela["real_consumption"], 15.0, places=3)
        self.assertIsNone(mussarela["variation"]["diff"])
        self.assertIsNone(mussarela["waste_estimated"])
        self.assertIsNone(mussarela["surplus_estimated"])

        # O percentual legado da API de configuracoes nao fabrica consumo esperado.
        bad = self.client.post("/settings", json={"default_pct": -1})
        self.assertEqual(bad.status_code, 402)
        bad = self.client.post("/settings", json={"default_pct": 2000})
        self.assertEqual(bad.status_code, 402)
        saved = self.client.post("/settings", json={"default_pct": 25})
        self.assertEqual(saved.status_code, 200, saved.get_json())
        self.assertEqual(saved.get_json()["default_pct"], 25.0)

        mussarela = self.product_from_count("Mussarela")
        self.assertEqual(mussarela["consumption_source"], "no_orders")
        self.assertIsNone(mussarela["expected_consumption"])
        self.assertIsNone(mussarela["deviation_abs"])
        self.assertIsNone(mussarela["variation"]["diff"])

        self.assertEqual(self.client.post("/count/orders", json={"orders": "2.5"}).status_code, 402)
        self.assertEqual(self.client.post("/count/orders", json={"orders": -3}).status_code, 402)
        self.assertEqual(
            self.client.post("/count/orders", json={"orders": 2_000_000}).status_code, 402
        )

    # ---------- dashboard ----------

    def _close_two_days(self):
        references = {
            "Mussarela": {"consumption_per_order": 0.15, "category": "Queijos"},
            "Presunto": {"consumption_per_order": 0.01},
            "Caixa": {"consumption_per_order": 0.04},
        }
        for name, values in references.items():
            configured = self.client.patch(
                f"/products?id={self.product_id(name)}", json=values
            )
            self.assertEqual(configured.status_code, 200, configured.get_json())
        self.open_cycle()
        self.assertEqual(
            self.client.post("/count/orders", json={"orders": 100}).status_code, 200
        )
        self.assertEqual(self.add_entry("Mussarela", 135, "KG").status_code, 201)
        self.fill_daily({"Mussarela": 130, "Presunto": 3, "Caixa": 30})
        monday = self.close_day()
        self.assertEqual(monday.status_code, 201, monday.get_json())
        monday_id = monday.get_json()["closing"]["id"]

        self.set_day(TUESDAY)
        self.open_cycle()
        self.assertEqual(
            self.client.post("/count/orders", json={"orders": 100}).status_code, 200
        )
        self.fill_daily({"Mussarela": 125, "Presunto": 2, "Caixa": 30})
        tuesday = self.close_day()
        self.assertEqual(tuesday.status_code, 201, tuesday.get_json())
        tuesday_id = tuesday.get_json()["closing"]["id"]
        return monday_id, tuesday_id

    def test_dashboard_daily_metrics_filters_and_snapshot(self):
        monday_id, tuesday_id = self._close_two_days()
        response = self.client.get(f"/dashboard/data?view=daily&closing_id={monday_id}")
        self.assertEqual(response.status_code, 200, response.get_json())
        data = response.get_json()
        self.assertEqual(data["view"], "daily")
        self.assertEqual(data["closing"]["id"], monday_id)
        self.assertEqual(data["metrics"]["products_count"], 3)
        self.assertAlmostEqual(data["metrics"]["entries_total"], 135.0, places=3)
        self.assertEqual(data["entries_count"], 1)
        self.assertEqual(data["metrics"]["waste_count"], 1)  # Presunto: real 2 x esperado 1
        self.assertEqual(data["metrics"]["surplus_count"], 1)  # Caixa: real -5 x esperado 4
        self.assertEqual(len(data["alerts"]), data["metrics"]["waste_count"] + data["metrics"]["surplus_count"])
        self.assertEqual(data["metrics"]["estimated_waste_count"], 1)
        self.assertEqual(
            data["metrics"]["estimated_surplus_count"],
            sum(1 for item in data["items"] if (item["surplus_estimated"] or 0) > 0),
        )
        self.assertEqual(
            data["metrics"]["estimated_waste_count"],
            sum(1 for item in data["items"] if (item["waste_estimated"] or 0) > 0),
        )
        self.assertAlmostEqual(data["metrics"]["real_consumption"], 12.0, places=3)
        self.assertAlmostEqual(data["metrics"]["expected_consumption"], 20.0, places=3)
        self.assertAlmostEqual(data["metrics"]["deviation_abs"], -8.0, places=3)
        self.assertAlmostEqual(data["metrics"]["deviation_pct"], 40.0, places=2)
        self.assertAlmostEqual(data["metrics"]["waste_total"], 1.0, places=3)
        self.assertAlmostEqual(data["metrics"]["waste_pct"], 5.0, places=2)
        self.assertAlmostEqual(data["metrics"]["surplus_total"], 9.0, places=3)
        self.assertAlmostEqual(data["metrics"]["surplus_pct"], 45.0, places=2)

        filtered = self.client.get(
            f"/dashboard/data?view=daily&closing_id={monday_id}&product_id={self.product_id('Mussarela')}"
        ).get_json()
        self.assertEqual(filtered["metrics"]["products_count"], 1)
        self.assertEqual([row["product_name"] for row in filtered["items"]], ["Mussarela"])

        by_category = self.client.get(
            f"/dashboard/data?view=daily&closing_id={monday_id}&category=Queijos"
        ).get_json()
        self.assertEqual(by_category["metrics"]["products_count"], 1)
        self.assertEqual(by_category["items"][0]["product_name"], "Mussarela")

        # Filtros nao misturam fechamentos diferentes.
        tuesday = self.client.get(
            f"/dashboard/data?view=daily&closing_id={tuesday_id}"
        ).get_json()
        self.assertEqual(tuesday["closing"]["id"], tuesday_id)
        self.assertEqual(tuesday["entries_count"], 0)
        self.assertAlmostEqual(tuesday["metrics"]["real_consumption"], 6.0, places=3)

    def test_dashboard_weekly_consolidates_respects_range_and_paginates(self):
        monday_id, tuesday_id = self._close_two_days()

        # Fechamento semanal de domingo nao pode entrar no periodo diario.
        self.set_day(SUNDAY)
        self.open_cycle("weekly")
        self.fill_daily({"Mussarela": 120, "Presunto": 2, "Caixa": 30})
        self.assertEqual(self.patch_quantity("Farinha", 18).status_code, 200)
        self.assertEqual(self.close_day().status_code, 201)

        weekly = self.client.get(
            f"/dashboard/data?view=weekly&start={MONDAY}&end={TUESDAY}&type=daily&per_page=1&page=1"
        )
        self.assertEqual(weekly.status_code, 200, weekly.get_json())
        data = weekly.get_json()
        self.assertEqual(data["period"], {"start": MONDAY, "end": TUESDAY})
        self.assertEqual(len(data["evolution"]), 2)
        self.assertEqual([day["closings_count"] for day in data["evolution"]], [1, 1])
        self.assertAlmostEqual(data["metrics"]["entries_total"], 135.0, places=3)
        self.assertEqual(data["metrics"]["products_count"], 6)
        self.assertAlmostEqual(data["metrics"]["real_consumption"], 18.0, places=3)
        self.assertEqual(data["closing_history_total"], 2)
        self.assertEqual(data["pages"], 2)
        self.assertEqual(len(data["closing_history"]), 1)
        self.assertEqual(data["closing_history"][0]["id"], monday_id)

        page2 = self.client.get(
            f"/dashboard/data?view=weekly&start={MONDAY}&end={TUESDAY}&type=daily&per_page=1&page=2"
        ).get_json()
        self.assertEqual(page2["page"], 2)
        self.assertEqual(len(page2["closing_history"]), 1)
        self.assertEqual(page2["closing_history"][0]["id"], tuesday_id)

        only_weekly = self.client.get(
            f"/dashboard/data?view=weekly&start={SUNDAY}&end={SUNDAY}&type=weekly"
        ).get_json()
        self.assertEqual(only_weekly["closing_history_total"], 1)
        self.assertEqual(only_weekly["closing_history"][0]["type"], "weekly")
        self.assertEqual(only_weekly["metrics"]["products_count"], 4)

        self.assertEqual(
            self.client.get("/dashboard/data?view=invalid").status_code, 402
        )
        self.assertEqual(
            self.client.get("/dashboard/data?view=daily&date=invalida").status_code, 402
        )

    # ---------- seguranca, integridade e concorrencia ----------

    def test_closed_count_cannot_be_modified_and_triggers_hold(self):
        monday_id, _ = self._close_two_days()
        with self.app.app_context():
            closing = db.session.get(Closing, monday_id)
            self.assertEqual(closing.status, "closed")
            item_id = closing.items[0].id
            entry_id = StockEntry.query.one().id

        # Sem ciclo aberto, alteracao da contagem e bloqueada.
        self.assertEqual(self.patch_quantity("Mussarela", 1).status_code, 409)
        self.assertEqual(self.client.post("/count/orders", json={"orders": 10}).status_code, 409)
        self.assertEqual(
            self.client.post("/count/close", json={"confirm": True}).status_code, 409
        )

        with self.app.app_context():
            for statement in (
                "UPDATE closing SET status = 'open' WHERE id = :id",
                "DELETE FROM closing WHERE id = :id",
                "UPDATE closing_item SET quantity = 999 WHERE id = :item",
                "DELETE FROM closing_item WHERE id = :item",
                "UPDATE stock_entry SET quantity = 1 WHERE id = :entry",
            ):
                params = {"id": monday_id, "item": item_id, "entry": entry_id}
                with self.assertRaises(Exception):
                    db.session.execute(text(statement), params)
                    db.session.commit()
                db.session.rollback()

            # Vinculo da entrada ao fechamento e preservado.
            stored = db.session.get(StockEntry, entry_id)
            self.assertEqual(stored.closing_id, monday_id)

        # Correcao vira novo evento e nao modifica o snapshot original.
        product_id = self.product_id("Mussarela")
        correction = self.client.post(
            f"/history/{monday_id}/corrections",
            json={"product_id": product_id, "quantity": 129, "reason": "Recontagem"},
        )
        self.assertEqual(correction.status_code, 201, correction.get_json())
        detail = self.client.get(f"/history/{monday_id}").get_json()
        item = next(row for row in detail["items"] if row["product_name"] == "Mussarela")
        self.assertEqual(item["quantity"], 130.0)
        self.assertEqual(len(detail["corrections"]), 1)

        bad = self.client.post(
            f"/history/{monday_id}/corrections",
            json={"product_id": product_id, "quantity": -5},
        )
        self.assertEqual(bad.status_code, 402)
        bad_product = self.client.post(
            f"/history/{monday_id}/corrections",
            json={"product_id": self.product_id("Farinha"), "quantity": 1},
        )
        self.assertEqual(bad_product.status_code, 402)

    def test_invalid_backend_values_are_rejected(self):
        self.open_cycle()
        for value in (-1, "abc", "nan"):
            response = self.patch_quantity("Mussarela", value)
            self.assertIn(response.status_code, (400, 402), (value, response.get_json()))
        grams = self.client.patch(
            f"/count/item/{self.product_id('Mussarela')}",
            json={"grams": "abc"},
        )
        self.assertEqual(grams.status_code, 402)
        hidden = self.patch_quantity("Farinha", 10)
        self.assertNotEqual(hidden.status_code, 200)
        bad_product = self.client.post(
            "/products",
            json={"name": "Teste", "unit": "LT", "repeat": "daily"},
        )
        self.assertEqual(bad_product.status_code, 402)
        bad_ref = self.client.patch(
            f"/products?id={self.product_id('Mussarela')}",
            json={"consumption_per_order": -1},
        )
        self.assertEqual(bad_ref.status_code, 402)

    def test_theme_christmas_particles_pages_and_assets(self):
        settings = self.client.get("/configuracoes").get_data(as_text=True)
        self.assertIn('data-theme-value="christmas"', settings)
        self.assertIn("Natal Domino", settings)
        self.assertNotIn('id="default-pct"', settings)
        self.assertIn("Virada operacional", settings)
        self.assertIn("Horario de virada", settings)
        self.assertNotIn("Tolerancia", settings)

        theme_js = self.client.get("/static/js/theme.js").get_data(as_text=True)
        self.assertIn("christmas:", theme_js)
        self.assertIn("prefersReducedMotion", theme_js)
        self.assertIn("dominos-theme", theme_js)
        self.assertIn("prefers-reduced-motion", theme_js)
        common = self.client.get("/static/js/common.js").get_data(as_text=True)
        self.assertIn("DominosTheme", common)
        self.assertIn("csrfToken", common)

        css = self.client.get("/static/css/app.css").get_data(as_text=True)
        self.assertIn('html[data-theme="christmas"]', css)
        self.assertIn(".theme-particles", css)
        self.assertIn("pointer-events: none", css)
        self.assertIn("@media (prefers-reduced-motion: reduce)", css)
        self.assertIn(".theme-swatch.christmas", css)
        self.assertIn(".app-navbar::after", css)

        sw = self.client.get("/sw.js").get_data(as_text=True)
        self.assertIn("dominos-static-v9", sw)
        self.assertIn("/static/js/stock.js", sw)
        self.assertIn("/static/js/dashboard.js", sw)

        for path in (
            "/",
            "/entradas",
            "/calculadora",
            "/dashboard",
            "/historico",
            "/relatorios",
            "/produtos",
            "/configuracoes",
        ):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            html = response.get_data(as_text=True)
            self.assertIn('id="theme-particles"', html, path)

        dashboard_js = self.client.get("/static/js/dashboard.js")
        self.assertEqual(dashboard_js.status_code, 200)
        body = dashboard_js.get_data(as_text=True)
        for fragment in ("/dashboard/data", "lineChart", "barChart", "kpiComparisonChart"):
            self.assertIn(fragment, body)

    def test_simultaneous_close_only_finalizes_once(self):
        self.open_cycle()
        self.assertEqual(self.add_entry("Mussarela", 135, "KG").status_code, 201)
        self.fill_daily({"Mussarela": 130, "Presunto": 3, "Caixa": 30})
        barrier = threading.Barrier(2)
        statuses = []

        def worker():
            client = self.app.test_client()
            self.assertEqual(self.login(client).status_code, 302)
            barrier.wait()
            status = client.post("/count/close", json={"confirm": True}).status_code
            statuses.append(status)

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(sorted(statuses), [201, 409], statuses)
        with self.app.app_context():
            self.assertEqual(Closing.query.filter_by(status="closed").count(), 1)
            self.assertEqual(ClosingItem.query.count(), 3)


if __name__ == "__main__":
    unittest.main()
