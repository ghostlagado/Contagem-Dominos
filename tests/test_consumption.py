import json
import os
import tempfile
import unittest

from app import create_app
from models import Closing, ClosingItem, Product
from utils.db import db

MONDAY = "2026-12-14"
TUESDAY = "2026-12-15"
SUNDAY = "2026-12-20"


class ConsumptionTestCase(unittest.TestCase):
    """Cenarios obrigatorios da regra de consumo, desperdicio e sobra."""

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        db_path = os.path.join(self.tempdir.name, "consumption.db")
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
        response = self.client.post(
            "/auth/login",
            data={"username": "guilherme.breve", "password": "SenhaSegura#2026"},
        )
        self.assertEqual(response.status_code, 302)

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()
        self.tempdir.cleanup()
        os.environ.pop("COUNT_DATE", None)

    def set_day(self, day):
        os.environ["COUNT_DATE"] = day

    def add_product(self, name, unit, repeat, od_quantity, reference=None):
        with self.app.app_context():
            product = Product(
                name=name,
                unit=unit,
                repeat=repeat,
                od_quantity=od_quantity,
                consumption_per_order=reference,
            )
            db.session.add(product)
            db.session.commit()
            return product.id

    def open_cycle(self, cycle_type=None, expected=201):
        body = {"type": cycle_type} if cycle_type else {}
        response = self.client.post("/count/open", json=body)
        self.assertEqual(response.status_code, expected, response.get_json())
        return response.get_json().get("cycle")

    def set_orders(self, orders):
        response = self.client.post("/count/orders", json={"orders": orders})
        self.assertEqual(response.status_code, 200, response.get_json())
        return response.get_json()

    def patch_quantity(self, product_id, quantity, status=200):
        response = self.client.patch(
            f"/count/item/{product_id}", json={"quantity": quantity}
        )
        self.assertEqual(response.status_code, status, response.get_json())
        return response.get_json()

    def close(self, status=201):
        response = self.client.post("/count/close", json={"confirm": True})
        self.assertEqual(response.status_code, status, response.get_json())
        return response.get_json()

    def history_item(self, closing_id, name):
        detail = self.client.get(f"/history/{closing_id}")
        self.assertEqual(detail.status_code, 200, detail.get_json())
        return next(
            item for item in detail.get_json()["items"]
            if item["product_name"] == name
        )

    def report_row(self, closing_id, name):
        report = self.client.get(f"/reports/{closing_id}")
        self.assertEqual(report.status_code, 200, report.get_json())
        return next(
            row for row in report.get_json()["rows"]
            if row["product"] == name
        )

    def configure_tolerance(self, waste_pct=5.0, surplus_pct=15.0, min_diff=0.5):
        response = self.client.post("/settings", json={
            "tolerance": {
                "KG": {
                    "waste_pct": waste_pct,
                    "surplus_pct": surplus_pct,
                    "min_diff": min_diff,
                },
                "UN": {
                    "waste_pct": 20.0,
                    "surplus_pct": 10.0,
                    "min_diff": 1.0,
                },
            }
        })
        self.assertEqual(response.status_code, 200, response.get_json())

    # ---------- exemplo real da mussarela ----------

    def test_mussarela_reference_example_snapshot_report_and_immutability(self):
        mariadb = "Mussarela"
        product_id = self.add_product(mariadb, "KG", "daily", 67.5, 0.24)
        self.configure_tolerance(waste_pct=5.0)

        cycle = self.open_cycle()
        self.set_orders(117)
        live = self.patch_quantity(product_id, 37.5)["product"]
        self.assertAlmostEqual(live["available_quantity"], 67.5, places=3)
        self.assertAlmostEqual(live["expected_consumption"], 28.08, places=3)
        self.assertAlmostEqual(live["real_consumption"], 30.0, places=3)
        self.assertAlmostEqual(live["waste_quantity"], 1.92, places=3)
        self.assertAlmostEqual(live["waste_pct"], 6.84, places=2)
        self.assertAlmostEqual(live["surplus_quantity"], 0.0, places=3)
        self.assertAlmostEqual(live["physical_balance"], 37.5, places=3)
        self.assertAlmostEqual(live["expected_final_balance"], 39.42, places=3)
        self.assertAlmostEqual(live["variation"]["diff"], 1.92, places=3)
        self.assertAlmostEqual(live["variation"]["pct"], 6.84, places=2)
        self.assertEqual(live["variation"]["status"], "waste")

        closed = self.close()["closing"]
        closing_id = closed["id"]
        self.assertEqual(closed["waste_count"], 1)

        with self.app.app_context():
            closing = db.session.get(Closing, closing_id)
            item = ClosingItem.query.filter_by(
                closing_id=closing_id, product_name=mariadb
            ).one()
            self.assertEqual(closing.orders_quantity, 117)
            self.assertAlmostEqual(item.od_quantity, 67.5, places=3)
            self.assertAlmostEqual(item.available_quantity, 67.5, places=3)
            self.assertAlmostEqual(item.entries_quantity, 0.0, places=3)
            self.assertAlmostEqual(item.expected_consumption, 28.08, places=3)
            self.assertAlmostEqual(item.real_consumption, 30.0, places=3)
            self.assertAlmostEqual(item.waste_estimated, 1.92, places=3)
            self.assertAlmostEqual(item.waste_pct, 6.84, places=2)
            self.assertAlmostEqual(item.surplus_estimated, 0.0, places=3)
            self.assertAlmostEqual(item.expected_final_balance, 39.42, places=3)
            self.assertAlmostEqual(item.consolidated, 37.5, places=3)
            self.assertEqual(item.classification, "waste")
            tolerance = json.loads(closing.tolerance_json)
            self.assertAlmostEqual(tolerance["KG"]["waste_pct"], 5.0, places=2)

        history = self.history_item(closing_id, mariadb)
        self.assertTrue(history["analysis_available"])
        self.assertEqual(history["classification"], "waste")
        self.assertAlmostEqual(history["expected_consumption"], 28.08, places=3)
        self.assertAlmostEqual(history["real_consumption"], 30.0, places=3)
        self.assertAlmostEqual(history["waste_quantity"], 1.92, places=3)
        self.assertAlmostEqual(history["waste_pct"], 6.84, places=2)

        report = self.report_row(closing_id, mariadb)
        self.assertAlmostEqual(report["expected_consumption"], 28.08, places=3)
        self.assertAlmostEqual(report["real_consumption"], 30.0, places=3)
        self.assertAlmostEqual(report["waste_pct"], 6.84, places=2)
        self.assertEqual(report["classification"], "waste")

        pulse = self.client.get(f"/reports/{closing_id}/pulse.csv")
        self.assertEqual(pulse.status_code, 200)
        body = pulse.get_data(as_text=True)
        self.assertIn("Produto;OLD;Atual;Unidade", body)
        self.assertIn("Mussarela;67,5;37,5;KG", body)

        # Alterar cadastro, tolerancia e tentar reabrir nao muda o fechamento.
        updated = self.client.patch(
            f"/products?id={product_id}",
            json={"consumption_per_order": 0.5, "name": "Mussarela Alterada"},
        )
        self.assertEqual(updated.status_code, 200, updated.get_json())
        self.configure_tolerance(waste_pct=20.0, surplus_pct=15.0, min_diff=0.5)

        frozen = self.history_item(closing_id, mariadb)
        self.assertEqual(frozen["classification"], "waste")
        self.assertAlmostEqual(frozen["expected_consumption"], 28.08, places=3)
        self.assertAlmostEqual(frozen["consumption_reference"], 0.24, places=3)
        frozen_report = self.report_row(closing_id, mariadb)
        self.assertAlmostEqual(frozen_report["waste_pct"], 6.84, places=2)

        self.patch_quantity(product_id, 10, status=409)
        self.close(status=409)

    # ---------- cenarios de consumo ----------

    def test_actual_equals_expected_is_normal(self):
        product_id = self.add_product("Queijo", "KG", "daily", 10.0, 0.1)
        self.open_cycle()
        self.set_orders(100)
        product = self.patch_quantity(product_id, 0)["product"]
        self.assertAlmostEqual(product["expected_consumption"], 10.0, places=3)
        self.assertAlmostEqual(product["real_consumption"], 10.0, places=3)
        self.assertEqual(product["variation"]["status"], "normal")
        self.assertAlmostEqual(product["variation"]["diff"], 0.0, places=3)
        self.assertAlmostEqual(product["waste_quantity"], 0.0, places=3)
        self.assertAlmostEqual(product["surplus_quantity"], 0.0, places=3)
        self.assertAlmostEqual(product["expected_final_balance"], 0.0, places=3)

        closing_id = self.close()["closing"]["id"]
        item = self.history_item(closing_id, "Queijo")
        self.assertEqual(item["classification"], "normal")
        self.assertAlmostEqual(item["expected_consumption"], 10.0, places=3)
        self.assertAlmostEqual(item["real_consumption"], 10.0, places=3)
        self.assertAlmostEqual(item["waste_quantity"], 0.0, places=3)
        self.assertAlmostEqual(item["surplus_quantity"], 0.0, places=3)

    def test_actual_below_expected_reports_surplus_not_negative_waste(self):
        product_id = self.add_product("Presunto", "KG", "daily", 10.0, 0.2)
        self.open_cycle()
        self.set_orders(50)
        product = self.patch_quantity(product_id, 2)["product"]
        self.assertAlmostEqual(product["expected_consumption"], 10.0, places=3)
        self.assertAlmostEqual(product["real_consumption"], 8.0, places=3)
        self.assertAlmostEqual(product["variation"]["diff"], -2.0, places=3)
        self.assertAlmostEqual(product["surplus_quantity"], 2.0, places=3)
        self.assertAlmostEqual(product["surplus_pct"], 20.0, places=2)
        self.assertAlmostEqual(product["waste_quantity"], 0.0, places=3)
        self.assertEqual(product["variation"]["status"], "surplus")

        closing_id = self.close()["closing"]["id"]
        item = self.history_item(closing_id, "Presunto")
        self.assertEqual(item["classification"], "surplus")
        self.assertEqual(item["consumption_source"], "orders_reference")
        self.assertAlmostEqual(item["surplus_quantity"], 2.0, places=3)
        self.assertAlmostEqual(item["surplus_pct"], 20.0, places=2)
        self.assertAlmostEqual(item["waste_quantity"], 0.0, places=3)
        self.assertIsNotNone(item["real_consumption"])

    def test_actual_above_expected_reports_waste(self):
        product_id = self.add_product("Mussarela", "KG", "daily", 12.0, 0.1)
        self.open_cycle()
        self.set_orders(80)
        product = self.patch_quantity(product_id, 0)["product"]
        self.assertAlmostEqual(product["expected_consumption"], 8.0, places=3)
        self.assertAlmostEqual(product["real_consumption"], 12.0, places=3)
        self.assertAlmostEqual(product["waste_quantity"], 4.0, places=3)
        self.assertAlmostEqual(product["waste_pct"], 50.0, places=2)
        self.assertAlmostEqual(product["surplus_quantity"], 0.0, places=3)
        self.assertEqual(product["variation"]["status"], "waste")

        closing_id = self.close()["closing"]["id"]
        item = self.history_item(closing_id, "Mussarela")
        self.assertEqual(item["classification"], "waste")
        self.assertAlmostEqual(item["waste_quantity"], 4.0, places=3)
        self.assertAlmostEqual(item["waste_pct"], 50.0, places=2)
        self.assertAlmostEqual(item["expected_final_balance"], 4.0, places=3)

    def test_stock_entries_enter_available_and_real_consumption(self):
        product_id = self.add_product("Mussarela", "KG", "daily", 20.0, 0.1)
        self.open_cycle()
        entry = self.client.post("/stock/entries", json={
            "product_id": product_id,
            "quantity": 30,
            "unit": "KG",
        })
        self.assertEqual(entry.status_code, 201, entry.get_json())
        self.set_orders(100)
        product = self.patch_quantity(product_id, 42)["product"]
        self.assertAlmostEqual(product["entries_quantity"], 30.0, places=3)
        self.assertAlmostEqual(product["available_quantity"], 50.0, places=3)
        self.assertAlmostEqual(product["real_consumption"], 8.0, places=3)
        self.assertAlmostEqual(product["expected_consumption"], 10.0, places=3)
        self.assertAlmostEqual(product["surplus_quantity"], 2.0, places=3)
        self.assertAlmostEqual(product["surplus_pct"], 20.0, places=2)
        self.assertEqual(product["variation"]["status"], "surplus")

        closing_id = self.close()["closing"]["id"]
        item = self.history_item(closing_id, "Mussarela")
        self.assertAlmostEqual(item["entries_quantity"], 30.0, places=3)
        self.assertAlmostEqual(item["available_quantity"], 50.0, places=3)
        self.assertAlmostEqual(item["real_consumption"], 8.0, places=3)
        self.assertEqual(item["classification"], "surplus")

    def test_no_orders_and_missing_reference_stay_neutral(self):
        mussarela_id = self.add_product("Mussarela", "KG", "daily", 10.0, 0.1)
        presunto_id = self.add_product("Presunto", "KG", "daily", 5.0, None)
        self.open_cycle()

        self.patch_quantity(mussarela_id, 6)
        presunto = self.patch_quantity(presunto_id, 2)["product"]
        self.assertEqual(presunto["consumption_source"], "no_orders")
        self.assertEqual(presunto["variation"]["status"], "no_orders")
        self.assertIsNone(presunto["expected_consumption"])
        self.assertIsNone(presunto["variation"]["diff"])
        self.assertIsNone(presunto["waste_quantity"])
        self.assertIsNone(presunto["surplus_quantity"])
        self.assertAlmostEqual(presunto["real_consumption"], 3.0, places=3)

        first_closing = self.close()["closing"]
        first_id = first_closing["id"]
        first_item = self.history_item(first_id, "Mussarela")
        self.assertEqual(first_item["classification"], "no_orders")
        self.assertIsNone(first_item["expected_consumption"])
        self.assertAlmostEqual(first_item["real_consumption"], 4.0, places=3)
        self.assertIsNone(first_item["waste_quantity"])
        self.assertIsNone(first_item["surplus_quantity"])
        self.assertIsNone(first_item["variation"]["diff"])

        with self.app.app_context():
            self.assertAlmostEqual(db.session.get(Product, mussarela_id).od_quantity, 6.0, places=3)
            self.assertAlmostEqual(db.session.get(Product, presunto_id).od_quantity, 2.0, places=3)
            self.assertIsNone(db.session.get(Product, mussarela_id).quantity)

        # Proximo ciclo: com pedidos, produto sem referencia permanece neutro.
        self.set_day(TUESDAY)
        self.open_cycle()
        self.set_orders(50)
        normal = self.patch_quantity(mussarela_id, 1)["product"]
        self.assertEqual(normal["variation"]["status"], "normal")
        missing = self.patch_quantity(presunto_id, 1)["product"]
        self.assertEqual(missing["consumption_source"], "missing_reference")
        self.assertEqual(missing["variation"]["status"], "missing_reference")
        self.assertIsNone(missing["expected_consumption"])
        self.assertIsNone(missing["variation"]["diff"])
        self.assertIsNone(missing["waste_quantity"])

        second_id = self.close()["closing"]["id"]
        second_item = self.history_item(second_id, "Presunto")
        self.assertEqual(second_item["classification"], "missing_reference")
        self.assertIsNone(second_item["expected_consumption"])
        self.assertIsNone(second_item["waste_quantity"])
        self.assertIsNone(second_item["surplus_quantity"])

    def test_kg_and_un_products_and_daily_weekly_closings(self):
        mussarela_id = self.add_product("Mussarela", "KG", "daily", 10.0, 0.1)
        caixa_id = self.add_product("Caixa", "UN", "daily", 25.0, 0.2)
        farinha_id = self.add_product("Farinha", "KG", "weekly", 20.0, 0.05)

        daily_cycle = self.open_cycle()
        self.assertNotIn(
            "Farinha",
            [row["name"] for row in self.client.get("/count").get_json()["products"]],
        )
        self.patch_quantity(farinha_id, 18, status=402)
        self.set_orders(50)

        mussarela = self.patch_quantity(mussarela_id, 7)["product"]
        self.assertAlmostEqual(mussarela["expected_consumption"], 5.0, places=3)
        self.assertAlmostEqual(mussarela["real_consumption"], 3.0, places=3)
        self.assertEqual(mussarela["variation"]["status"], "surplus")
        self.assertEqual(mussarela["unit"], "KG")

        caixa = self.patch_quantity(caixa_id, 12)["product"]
        self.assertAlmostEqual(caixa["expected_consumption"], 10.0, places=3)
        self.assertAlmostEqual(caixa["real_consumption"], 13.0, places=3)
        self.assertAlmostEqual(caixa["waste_quantity"], 3.0, places=3)
        self.assertAlmostEqual(caixa["waste_pct"], 30.0, places=2)
        self.assertEqual(caixa["variation"]["status"], "waste")
        self.assertEqual(caixa["unit"], "UN")
        self.assertEqual(daily_cycle["type"], "daily")

        daily_id = self.close()["closing"]["id"]
        daily_items = self.client.get(f"/history/{daily_id}").get_json()["items"]
        self.assertEqual(sorted(item["product_name"] for item in daily_items), ["Caixa", "Mussarela"])
        self.assertEqual(
            {item["product_name"]: item["unit"] for item in daily_items},
            {"Mussarela": "KG", "Caixa": "UN"},
        )

        self.set_day(SUNDAY)
        weekly_cycle = self.open_cycle("weekly")
        self.assertEqual(weekly_cycle["type"], "weekly")
        self.set_orders(100)
        self.patch_quantity(mussarela_id, 5)
        self.patch_quantity(caixa_id, 10)
        farinha = self.patch_quantity(farinha_id, 18)["product"]
        self.assertAlmostEqual(farinha["expected_consumption"], 5.0, places=3)
        self.assertAlmostEqual(farinha["real_consumption"], 2.0, places=3)
        self.assertEqual(farinha["variation"]["status"], "surplus")

        weekly_id = self.close()["closing"]["id"]
        weekly_items = self.client.get(f"/history/{weekly_id}").get_json()["items"]
        self.assertEqual(
            sorted(item["product_name"] for item in weekly_items),
            ["Caixa", "Farinha", "Mussarela"],
        )
        farinha_snapshot = self.history_item(weekly_id, "Farinha")
        self.assertEqual(farinha_snapshot["repeat"], "weekly")
        self.assertEqual(farinha_snapshot["unit"], "KG")
        self.assertAlmostEqual(farinha_snapshot["expected_consumption"], 5.0, places=3)
        self.assertEqual(farinha_snapshot["classification"], "surplus")

        history = self.client.get("/history").get_json()
        self.assertEqual(len(history), 2)
        self.assertEqual(
            sorted(item["type"] for item in history), ["daily", "weekly"]
        )

    def test_consumption_reference_validation(self):
        product_id = self.add_product("Molho", "KG", "daily", 5.0, None)
        for invalid in (-0.1, "abc", 1_000_001):
            response = self.client.patch(
                f"/products?id={product_id}",
                json={"consumption_per_order": invalid},
            )
            self.assertEqual(response.status_code, 402, (invalid, response.get_json()))
        valid = self.client.patch(
            f"/products?id={product_id}", json={"consumption_per_order": 0.1234}
        )
        self.assertEqual(valid.status_code, 200, valid.get_json())
        self.assertAlmostEqual(valid.get_json()["product"]["consumption_per_order"], 0.123, places=3)


if __name__ == "__main__":
    unittest.main()
