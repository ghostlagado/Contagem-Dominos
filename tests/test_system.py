import io
import os
import sqlite3
import zipfile
import tempfile
import unittest
from datetime import datetime, time
from unittest.mock import patch

from sqlalchemy import text

from app import create_app
from models import Closing, ClosingItem, Correction, Product
from utils.counting import (
    operational_date_for,
    parse_cutoff,
    serialize_item,
)
from utils.db import db

MONDAY = "2026-12-14"
TUESDAY = "2026-12-15"
SUNDAY = "2026-12-13"


class SystemTestCase(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        db_path = os.path.join(self.tempdir.name, "test.db")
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
                Product(name="Farinha", unit="KG", repeat="weekly", od_quantity=20.0),
                Product(name="Caixa", unit="UN", repeat="daily", od_quantity=25.0),
                Product(name="Presunto", unit="KG", repeat="daily"),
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

    # ---------- helpers ----------

    def set_day(self, day):
        os.environ["COUNT_DATE"] = day

    def product_id(self, name):
        with self.app.app_context():
            return Product.query.filter_by(name=name).one().id

    def open_cycle(self, cycle_type=None):
        body = {} if cycle_type is None else {"type": cycle_type}
        return self.client.post("/count/open", json=body)

    def ensure_cycle(self, cycle_type=None):
        response = self.open_cycle(cycle_type)
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()["cycle"]

    def patch_quantity(self, name, quantity):
        return self.client.patch(
            f"/count/item/{self.product_id(name)}",
            json={"quantity": quantity},
        )

    def patch_grams(self, name, grams):
        return self.client.patch(
            f"/count/item/{self.product_id(name)}",
            json={"grams": grams},
        )

    def count_data(self):
        return self.client.get("/count").get_json()

    def fill_daily(self):
        for name, quantity in (
            ("Mussarela", 8),
            ("Caixa", 30),
            ("Presunto", 4),
        ):
            self.assertEqual(
                self.patch_quantity(name, quantity).status_code, 200
            )

    def close_day(self, confirm=True):
        return self.client.post("/count/close", json={"confirm": confirm})

    def current_cycle(self):
        with self.app.app_context():
            return Closing.query.filter_by(status="open").one()

    # ---------- abertura de ciclos ----------

    def test_products_are_hidden_until_a_cycle_is_opened(self):
        data = self.count_data()
        self.assertIsNone(data["cycle"])
        self.assertTrue(data["can_open"])
        self.assertEqual(data["next_type"], "daily")
        self.assertEqual(data["products"], [])
        self.assertEqual(data["hidden_weekly"], 1)
        self.assertFalse(data["weekly_available"])

        cycle = self.ensure_cycle()
        self.assertEqual(cycle["type"], "daily")
        data = self.count_data()
        self.assertIsNotNone(data["cycle"])
        self.assertEqual(data["cycle"]["id"], cycle["id"])
        self.assertEqual(data["cycle"]["status"], "open")
        self.assertEqual(
            sorted(item["name"] for item in data["products"]),
            ["Caixa", "Mussarela", "Presunto"],
        )
        self.assertEqual(data["stats"]["weekly"], 0)
        self.assertEqual(data["hidden_weekly"], 1)

        blocked = self.patch_quantity("Farinha", 10)
        self.assertEqual(blocked.status_code, 402)
        self.assertIn("nao faz parte", blocked.get_json()["msg"])

    def test_only_one_open_cycle_and_valid_types(self):
        self.ensure_cycle("daily")
        duplicate = self.open_cycle("daily")
        self.assertEqual(duplicate.status_code, 409)

        invalid = self.open_cycle("monthly")
        self.assertEqual(invalid.status_code, 402)

    def test_weekly_only_on_sunday_and_daily_after_weekly(self):
        self.set_day(SUNDAY)
        data = self.count_data()
        self.assertTrue(data["is_sunday"])
        self.assertTrue(data["weekly_available"])
        self.assertEqual(data["next_type"], "weekly")

        weekly = self.ensure_cycle()  # domingo abre semanal por padrao
        self.assertEqual(weekly["type"], "weekly")
        data = self.count_data()
        self.assertEqual(data["stats"]["weekly"], 1)
        self.assertEqual(
            sorted(item["name"] for item in data["products"]),
            ["Caixa", "Farinha", "Mussarela", "Presunto"],
        )

        self.fill_daily()
        self.assertEqual(self.patch_quantity("Farinha", 18).status_code, 200)
        self.assertEqual(self.close_day().status_code, 201)

        # Exatamente um fechamento semanal por domingo
        again = self.open_cycle("weekly")
        self.assertEqual(again.status_code, 409)
        invalid = self.open_cycle("monthly")
        self.assertEqual(invalid.status_code, 402)

        data = self.count_data()
        self.assertFalse(data["weekly_available"])
        self.assertEqual(data["next_type"], "daily")

        # Depois do semanal, o proximo ciclo e diario; semanais ficam fora
        daily = self.ensure_cycle()
        self.assertEqual(daily["type"], "daily")
        data = self.count_data()
        self.assertEqual(
            sorted(item["name"] for item in data["products"]),
            ["Caixa", "Mussarela", "Presunto"],
        )
        self.assertNotIn(
            "Farinha", [item["name"] for item in data["products"]]
        )
        self.assertEqual(data["hidden_weekly"], 1)

        self.fill_daily()
        self.assertEqual(self.close_day().status_code, 201)

        with self.app.app_context():
            types = [
                closing.type
                for closing in Closing.query.filter_by(
                    operational_date=datetime.fromisoformat(SUNDAY).date()
                ).all()
            ]
            self.assertEqual(sorted(types), ["daily", "weekly"])
            farinha = Product.query.filter_by(name="Farinha").one()
            self.assertEqual(farinha.od_quantity, 18.0)
            self.assertIsNone(farinha.quantity)

    def test_weekly_cannot_be_opened_on_a_weekday(self):
        blocked = self.open_cycle("weekly")
        self.assertEqual(blocked.status_code, 402)

    # ---------- classificacao / gramagem ----------

    def test_tolerance_classification_respects_unit(self):
        for name, reference in (("Mussarela", 0.1), ("Caixa", 0.2)):
            response = self.client.patch(
                f"/products?id={self.product_id(name)}",
                json={"consumption_per_order": reference},
            )
            self.assertEqual(response.status_code, 200, response.get_json())
        self.ensure_cycle()
        orders = self.client.post("/count/orders", json={"orders": 80})
        self.assertEqual(orders.status_code, 200, orders.get_json())

        # KG: anterior 10, esperado 80 * 0.1 = 8.
        waste = self.patch_quantity("Mussarela", 0).get_json()["product"]
        self.assertEqual(waste["variation"]["status"], "waste")
        self.assertAlmostEqual(waste["variation"]["diff"], 2.0, places=3)
        self.assertAlmostEqual(waste["variation"]["pct"], 25.0, places=2)
        self.assertAlmostEqual(waste["real_consumption"], 10.0, places=3)
        self.assertAlmostEqual(waste["expected_consumption"], 8.0, places=3)
        self.assertAlmostEqual(waste["waste_quantity"], 2.0, places=3)
        self.assertAlmostEqual(waste["waste_pct"], 25.0, places=2)
        self.assertAlmostEqual(waste["expected_final_balance"], 2.0, places=3)

        above = self.patch_quantity("Mussarela", 0.5).get_json()["product"]
        self.assertEqual(above["variation"]["status"], "above_expected")
        self.assertAlmostEqual(above["waste_quantity"], 1.5, places=3)
        self.assertAlmostEqual(above["waste_pct"], 18.75, places=2)

        normal = self.patch_quantity("Mussarela", 2).get_json()["product"]
        self.assertEqual(normal["variation"]["status"], "normal")
        self.assertAlmostEqual(normal["variation"]["diff"], 0.0, places=3)

        below = self.patch_quantity("Mussarela", 3).get_json()["product"]
        self.assertEqual(below["variation"]["status"], "below_expected")
        self.assertAlmostEqual(below["variation"]["diff"], -1.0, places=3)
        self.assertAlmostEqual(below["surplus_quantity"], 1.0, places=3)
        self.assertAlmostEqual(below["surplus_pct"], 12.5, places=2)

        surplus = self.patch_quantity("Mussarela", 5).get_json()["product"]
        self.assertEqual(surplus["variation"]["status"], "surplus")
        self.assertAlmostEqual(surplus["variation"]["diff"], -3.0, places=3)
        self.assertAlmostEqual(surplus["variation"]["pct"], 37.5, places=2)

        # UN: anterior 25, esperado 80 * 0.2 = 16 (tolerancia de sobra menor).
        unit_waste = self.patch_quantity("Caixa", 5).get_json()["product"]
        self.assertEqual(unit_waste["variation"]["status"], "waste")
        self.assertAlmostEqual(unit_waste["waste_quantity"], 4.0, places=3)

        unit_normal = self.patch_quantity("Caixa", 9).get_json()["product"]
        self.assertEqual(unit_normal["variation"]["status"], "normal")

        unit_below = self.patch_quantity("Caixa", 10.5).get_json()["product"]
        self.assertEqual(unit_below["variation"]["status"], "below_expected")
        self.assertAlmostEqual(unit_below["surplus_quantity"], 1.5, places=3)
        self.assertAlmostEqual(unit_below["surplus_pct"], 9.38, places=2)

        unit_surplus = self.patch_quantity("Caixa", 11).get_json()["product"]
        self.assertEqual(unit_surplus["variation"]["status"], "surplus")
        self.assertAlmostEqual(unit_surplus["surplus_pct"], 12.5, places=2)

    def test_clearing_quantity_returns_pending(self):
        self.ensure_cycle()
        self.patch_quantity("Mussarela", 9)
        cleared = self.patch_quantity("Mussarela", "").get_json()["product"]
        self.assertIsNone(cleared["quantity"])
        self.assertEqual(cleared["variation"]["status"], "pending")

        negative = self.patch_quantity("Mussarela", -1)
        self.assertEqual(negative.status_code, 402)

    def test_grams_above_999_are_consolidated_and_preserved(self):
        self.ensure_cycle()
        self.assertEqual(self.patch_quantity("Mussarela", 2).status_code, 200)
        self.assertEqual(self.patch_grams("Mussarela", 1280).status_code, 200)

        mussarela = next(
            item for item in self.count_data()["products"]
            if item["name"] == "Mussarela"
        )
        self.assertEqual(mussarela["quantity"], 2.0)
        self.assertEqual(mussarela["grams"], 1280.0)
        self.assertEqual(mussarela["consolidated"], 3.28)

        self.assertEqual(self.patch_quantity("Caixa", 30).status_code, 200)
        self.assertEqual(self.patch_quantity("Presunto", 4).status_code, 200)
        self.assertEqual(self.close_day().status_code, 201)

        with self.app.app_context():
            item = ClosingItem.query.filter_by(product_name="Mussarela").one()
            self.assertEqual(item.quantity, 2.0)
            self.assertEqual(item.grams, 1280.0)
            self.assertAlmostEqual(item.consolidated, 3.28)
            product = Product.query.filter_by(name="Mussarela").one()
            self.assertAlmostEqual(product.od_quantity, 3.28)
            self.assertIsNone(product.quantity)
            self.assertIsNone(product.grams)

        report = self.client.get("/reports/1").get_json()
        row = next(item for item in report["rows"] if item["product"] == "Mussarela")
        self.assertEqual(row["grams"], 1280.0)
        self.assertAlmostEqual(row["consolidated"], 3.28)

        body = self.client.get("/reports/1/csv").get_data(as_text=True)
        self.assertIn("Mussarela;10;2;1280;3,28;KG", body)

    def test_grams_validation_and_un_keeps_units(self):
        self.ensure_cycle()
        self.assertEqual(self.patch_grams("Mussarela", 1000).status_code, 200)
        self.assertEqual(self.patch_grams("Mussarela", -5).status_code, 402)
        self.assertEqual(self.patch_grams("Mussarela", "abc").status_code, 402)

        self.assertEqual(self.patch_quantity("Mussarela", 8).status_code, 200)
        self.assertEqual(self.patch_quantity("Caixa", 5).status_code, 200)
        self.assertEqual(self.patch_grams("Caixa", 200).status_code, 200)
        self.assertEqual(self.patch_quantity("Presunto", 1).status_code, 200)

        caixa = next(
            item for item in self.count_data()["products"]
            if item["name"] == "Caixa"
        )
        self.assertEqual(caixa["quantity"], 5.0)
        self.assertEqual(caixa["grams"], 200.0)
        self.assertEqual(caixa["consolidated"], 5.0)

        self.assertEqual(self.close_day().status_code, 201)
        with self.app.app_context():
            item = ClosingItem.query.filter_by(product_name="Caixa").one()
            self.assertEqual(item.grams, 200.0)
            self.assertEqual(item.consolidated, 5.0)
            product = Product.query.filter_by(name="Caixa").one()
            self.assertEqual(product.od_quantity, 5.0)

        body = self.client.get("/reports/1/csv").get_data(as_text=True)
        self.assertIn("Caixa;25;5;200;5;UN", body)

    def test_partial_updates_do_not_clear_the_other_field(self):
        self.ensure_cycle()
        self.assertEqual(self.patch_quantity("Mussarela", 8).status_code, 200)
        self.assertEqual(self.patch_grams("Mussarela", 250).status_code, 200)
        self.assertEqual(self.patch_quantity("Mussarela", 9).status_code, 200)

        product = next(
            item for item in self.count_data()["products"]
            if item["name"] == "Mussarela"
        )
        self.assertEqual(product["quantity"], 9.0)
        self.assertEqual(product["grams"], 250.0)

        cleared = self.patch_grams("Mussarela", "").get_json()["product"]
        self.assertIsNone(cleared["grams"])
        self.assertEqual(cleared["quantity"], 9.0)

    # ---------- fechamento ----------

    def test_close_requires_open_cycle_confirmation_and_all_quantities(self):
        no_cycle = self.close_day()
        self.assertEqual(no_cycle.status_code, 409)

        self.ensure_cycle()
        self.assertEqual(self.close_day(confirm=False).status_code, 402)

        self.patch_quantity("Mussarela", 8)
        self.patch_quantity("Caixa", 30)
        pending = self.close_day()
        self.assertEqual(pending.status_code, 402)
        self.assertIn("Presunto", pending.get_json()["msg"])

        self.patch_quantity("Presunto", 4)
        response = self.close_day()
        self.assertEqual(response.status_code, 201)
        closing = response.get_json()["closing"]
        self.assertEqual(closing["type"], "daily")
        self.assertEqual(closing["operational_date"], MONDAY)
        self.assertEqual(closing["status"], "closed")

        with self.app.app_context():
            stored = Closing.query.one()
            self.assertEqual(stored.products_count, 3)
            self.assertEqual(ClosingItem.query.count(), 3)
            farinha = Product.query.filter_by(name="Farinha").one()
            self.assertEqual(farinha.od_quantity, 20.0)
            self.assertIsNone(farinha.quantity)
            mussarela = Product.query.filter_by(name="Mussarela").one()
            self.assertEqual(mussarela.od_quantity, 8.0)
            self.assertIsNone(mussarela.quantity)

        self.assertEqual(self.close_day().status_code, 409)
        self.assertEqual(self.patch_quantity("Mussarela", 4).status_code, 409)

    def test_multiple_daily_closings_on_same_operational_date(self):
        self.ensure_cycle()
        self.fill_daily()
        first = self.close_day()
        self.assertEqual(first.status_code, 201)
        first_id = first.get_json()["closing"]["id"]

        self.ensure_cycle()
        self.patch_quantity("Mussarela", 7)
        self.patch_quantity("Caixa", 31)
        self.patch_quantity("Presunto", 5)
        second = self.close_day()
        self.assertEqual(second.status_code, 201)
        second_id = second.get_json()["closing"]["id"]
        self.assertNotEqual(first_id, second_id)

        with self.app.app_context():
            closings = (
                Closing.query.filter_by(type="daily", operational_date=datetime.fromisoformat(MONDAY).date())
                .order_by(Closing.id.asc())
                .all()
            )
            self.assertEqual([item.id for item in closings], [first_id, second_id])
            self.assertEqual(ClosingItem.query.count(), 6)
            second_item = ClosingItem.query.filter_by(
                closing_id=second_id, product_name="Mussarela"
            ).one()
            self.assertEqual(second_item.quantity, 7.0)
            self.assertEqual(second_item.od_quantity, 8.0)

        history = self.client.get("/history").get_json()
        self.assertEqual([item["id"] for item in history], [second_id, first_id])
        detail = self.client.get(f"/history/{first_id}").get_json()
        self.assertEqual(detail["operational_date"], MONDAY)
        first_item = next(
            item for item in detail["items"]
            if item["product_name"] == "Mussarela"
        )
        self.assertEqual(first_item["quantity"], 8.0)
        self.assertEqual(first_item["od_quantity"], 10.0)

    def test_cycle_keeps_operational_date_when_finished_on_another_day(self):
        self.ensure_cycle()
        self.fill_daily()
        self.set_day(TUESDAY)  # fechamento acontece depois da virada do calendario

        response = self.close_day()
        self.assertEqual(response.status_code, 201)
        closing = response.get_json()["closing"]
        self.assertEqual(closing["operational_date"], MONDAY)
        self.assertIsNotNone(closing["finished_at"])

        with self.app.app_context():
            stored = Closing.query.one()
            self.assertEqual(stored.operational_date.isoformat(), MONDAY)
            self.assertIsNotNone(stored.finished_at)

        data = self.count_data()
        self.assertIsNone(data["cycle"])
        self.assertEqual(data["date"], TUESDAY)
        self.assertEqual(data["last_closing"]["operational_date"], MONDAY)

    def test_events_are_emitted_after_successful_changes(self):
        with patch("routes.count.emit_state") as emit:
            self.ensure_cycle()
            emit.assert_called_once()
            self.assertEqual(emit.call_args.args[0], ["count", "calc"])

            emit.reset_mock()
            self.patch_quantity("Mussarela", 8)
            emit.assert_called_once()
            self.assertEqual(
                emit.call_args.args[0],
                ["count", "calc"],
            )

            emit.reset_mock()
            self.patch_quantity("Mussarela", -1)
            emit.assert_not_called()

            self.patch_quantity("Caixa", 30)
            self.patch_quantity("Presunto", 4)
            emit.reset_mock()
            self.assertEqual(self.close_day().status_code, 201)
            emit.assert_called_once()
            self.assertIn("history", emit.call_args.args[0])

    # ---------- historico / imutabilidade ----------

    def test_history_is_immutable_and_corrections_are_new_events(self):
        self.ensure_cycle()
        self.fill_daily()
        self.assertEqual(self.close_day().status_code, 201)

        with self.app.app_context():
            with self.assertRaises(Exception):
                db.session.execute(
                    text("UPDATE closing_item SET quantity = 999 WHERE 1=1")
                )
                db.session.commit()
            db.session.rollback()

            with self.assertRaises(Exception):
                db.session.execute(text("DELETE FROM closing_item"))
                db.session.commit()
            db.session.rollback()

            with self.assertRaises(Exception):
                db.session.execute(text("UPDATE closing SET products_count = 0"))
                db.session.commit()
            db.session.rollback()

        detail = self.client.get("/history/1").get_json()
        self.assertEqual(detail["products_count"], 3)
        self.assertEqual(len(detail["items"]), 3)

        mussarela_id = self.product_id("Mussarela")
        created = self.client.post(
            "/history/1/corrections",
            json={
                "product_id": mussarela_id,
                "quantity": 7.5,
                "reason": "Recontagem autorizada",
            },
        )
        self.assertEqual(created.status_code, 201)

        with self.app.app_context():
            self.assertEqual(Correction.query.count(), 1)
            item = ClosingItem.query.filter_by(product_name="Mussarela").one()
            self.assertEqual(item.quantity, 8.0)

        detail = self.client.get("/history/1").get_json()
        self.assertEqual(len(detail["corrections"]), 1)
        self.assertEqual(detail["corrections"][0]["quantity"], 7.5)

        farinha_id = self.product_id("Farinha")
        invalid = self.client.post(
            "/history/1/corrections",
            json={"product_id": farinha_id, "quantity": 1},
        )
        self.assertEqual(invalid.status_code, 402)

    def test_history_lists_only_closed_cycles(self):
        self.ensure_cycle()
        self.fill_daily()
        self.assertEqual(self.close_day().status_code, 201)

        open_cycle = self.ensure_cycle()
        history = self.client.get("/history").get_json()
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["id"], 1)

        opening_detail = self.client.get(f"/history/{open_cycle['id']}")
        self.assertEqual(opening_detail.status_code, 409)

        opening_correction = self.client.post(
            f"/history/{open_cycle['id']}/corrections",
            json={"product_id": self.product_id("Mussarela"), "quantity": 1},
        )
        self.assertEqual(opening_correction.status_code, 402)

    # ---------- relatorios ----------

    def test_report_uses_closed_snapshot_and_new_filename(self):
        self.ensure_cycle()
        self.fill_daily()
        self.assertEqual(self.close_day().status_code, 201)

        mussarela_id = self.product_id("Mussarela")
        self.assertEqual(
            self.client.patch(
                f"/products?id={mussarela_id}",
                json={"name": "Mussarela Premium"},
            ).status_code,
            200,
        )

        report = self.client.get("/reports/1").get_json()
        self.assertEqual(len(report["rows"]), 3)
        self.assertEqual(report["closing"]["type"], "daily")
        self.assertEqual(report["closing"]["operational_date"], MONDAY)
        row = next(item for item in report["rows"] if item["product"] == "Mussarela")
        self.assertEqual(row["od_quantity"], 10.0)
        self.assertEqual(row["quantity"], 8.0)
        self.assertEqual(row["grams"], None)
        self.assertEqual(row["consolidated"], 8.0)
        self.assertEqual(row["unit"], "KG")

        csv_response = self.client.get("/reports/1/csv")
        self.assertEqual(csv_response.status_code, 200)
        self.assertIn("text/csv", csv_response.headers["Content-Type"])
        self.assertIn(
            "pulse_2026-12-14_daily_1.csv",
            csv_response.headers["Content-Disposition"],
        )
        body = csv_response.get_data(as_text=True)
        self.assertIn(
            "Produto;Quantidade anterior;Quantidade principal;"
            "Gramagem (GR);Total consolidado;Unidade",
            body,
        )
        self.assertIn("Mussarela;10;8;;8;KG", body)
        self.assertIn("Caixa;25;30;;30;UN", body)

    def test_report_rejects_open_cycle(self):
        cycle = self.ensure_cycle()
        response = self.client.get(f"/reports/{cycle['id']}")
        self.assertEqual(response.status_code, 409)
        csv_response = self.client.get(f"/reports/{cycle['id']}/csv")
        self.assertEqual(csv_response.status_code, 409)

    # ---------- calculadora ----------

    def test_calculator_endpoint(self):
        sum_result = self.client.post("/calc", json={"old": "2.5", "new": "1.3", "op": "sum"})
        self.assertEqual(sum_result.status_code, 200)
        self.assertAlmostEqual(sum_result.get_json()["result"], 3.8)

        sub = self.client.post("/calc", json={"old": "10", "new": "4", "op": "sub"})
        self.assertEqual(sub.get_json()["result"], 6.0)

        mul = self.client.post("/calc", json={"old": "2", "new": "3.5", "op": "mlt"})
        self.assertEqual(mul.get_json()["result"], 7.0)

        div = self.client.post("/calc", json={"old": "9", "new": "3", "op": "div"})
        self.assertEqual(div.get_json()["result"], 3.0)

        pct = self.client.post("/calc", json={"old": "200", "new": "10", "op": "pct"})
        self.assertEqual(pct.get_json()["result"], 20.0)

        zero = self.client.post("/calc", json={"old": "1", "new": "0", "op": "div"})
        self.assertEqual(zero.status_code, 402)

        invalid = self.client.post("/calc", json={"old": "1", "new": "2", "op": "xyz"})
        self.assertEqual(invalid.status_code, 402)

    def test_calculator_apply_uses_count_validation(self):
        no_cycle = self.patch_quantity("Mussarela", 3.8)
        self.assertEqual(no_cycle.status_code, 409)

        self.ensure_cycle()
        self.assertEqual(self.patch_quantity("Mussarela", 3.8).status_code, 200)
        applied = self.patch_quantity("Mussarela", 3.8).get_json()["product"]
        self.assertAlmostEqual(applied["quantity"], 3.8)

        self.fill_daily()
        self.assertEqual(self.close_day().status_code, 201)
        blocked = self.patch_quantity("Mussarela", 3.8)
        self.assertEqual(blocked.status_code, 409)

    # ---------- configuracoes ----------

    def test_cutoff_setting_and_operational_date(self):
        settings = self.client.get("/settings").get_json()
        self.assertEqual(settings["cutoff"], "")

        saved = self.client.post("/settings", json={"cutoff": "04:30"})
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.get_json()["cutoff"], "04:30")

        settings = self.client.get("/settings").get_json()
        self.assertEqual(settings["cutoff"], "04:30")

        invalid = self.client.post("/settings", json={"cutoff": "25:00"})
        self.assertEqual(invalid.status_code, 402)

        cleared = self.client.post("/settings", json={"cutoff": ""})
        self.assertEqual(cleared.status_code, 200)
        self.assertEqual(cleared.get_json()["cutoff"], "")

        cutoff, error = parse_cutoff("04:00")
        self.assertIsNone(error)
        self.assertEqual(
            operational_date_for(datetime(2026, 12, 14, 3, 59), cutoff).isoformat(),
            "2026-12-13",
        )
        self.assertEqual(
            operational_date_for(datetime(2026, 12, 14, 4, 0), cutoff).isoformat(),
            "2026-12-14",
        )

    def test_tolerance_settings_are_configurable_and_applied(self):
        response = self.client.post("/settings", json={
            "tolerance": {
                "KG": {"waste_pct": 5, "surplus_pct": 5, "min_diff": 0.1},
                "UN": {"waste_pct": 1, "surplus_pct": 1, "min_diff": 0},
            }
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["tolerance"]["KG"]["waste_pct"], 5.0)

        settings = self.client.get("/settings").get_json()
        self.assertEqual(settings["tolerance"]["UN"]["surplus_pct"], 1.0)

        for name, reference in (("Mussarela", 0.1), ("Caixa", 0.2)):
            configured = self.client.patch(
                f"/products?id={self.product_id(name)}",
                json={"consumption_per_order": reference},
            )
            self.assertEqual(configured.status_code, 200, configured.get_json())
        self.ensure_cycle()
        orders = self.client.post("/count/orders", json={"orders": 50})
        self.assertEqual(orders.status_code, 200, orders.get_json())

        # Esperado: Mussarela 5 KG (real 6 -> 20% de desperdicio);
        # Caixa 10 UN (real 11 -> 10% de desperdicio).
        waste = self.patch_quantity("Mussarela", 4).get_json()["product"]
        self.assertEqual(waste["variation"]["status"], "waste")
        self.assertAlmostEqual(waste["waste_pct"], 20.0, places=2)

        unit_waste = self.patch_quantity("Caixa", 14).get_json()["product"]
        self.assertEqual(unit_waste["variation"]["status"], "waste")
        self.assertAlmostEqual(unit_waste["waste_pct"], 10.0, places=2)

        invalid = self.client.post("/settings", json={
            "tolerance": {"KG": {"waste_pct": -1}}
        })
        self.assertEqual(invalid.status_code, 402)

    # ---------- produtos ----------

    def test_product_validation_and_history_protection(self):
        missing_name = self.client.post("/products", json={"unit": "KG", "repeat": "daily"})
        self.assertEqual(missing_name.status_code, 402)

        bad_unit = self.client.post(
            "/products", json={"name": "Molho", "unit": "CX", "repeat": "daily"}
        )
        self.assertEqual(bad_unit.status_code, 402)

        bad_repeat = self.client.post(
            "/products", json={"name": "Molho", "unit": "KG", "repeat": "monthly"}
        )
        self.assertEqual(bad_repeat.status_code, 402)

        duplicate = self.client.post(
            "/products", json={"name": "mussarela", "unit": "KG", "repeat": "daily"}
        )
        self.assertEqual(duplicate.status_code, 409)

        created = self.client.post("/products", json={
            "name": "Molho",
            "unit": "KG",
            "repeat": "weekly",
            "quantity": 4,
            "od_quantity": 5,
        })
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.get_json()["product"]["unit"], "KG")

        quantity_patch = self.client.patch(
            f"/products?id={created.get_json()['product']['id']}",
            json={"quantity": 3},
        )
        self.assertEqual(quantity_patch.status_code, 402)

        self.ensure_cycle()
        self.fill_daily()
        self.assertEqual(self.close_day().status_code, 201)

        protected = self.client.delete(f"/products?id={self.product_id('Mussarela')}")
        self.assertEqual(protected.status_code, 409)

        removable_id = created.get_json()["product"]["id"]
        removed = self.client.delete(f"/products?id={removable_id}")
        self.assertEqual(removed.status_code, 200)

    # ---------- importacao de planilha e entradas em lote ----------

    def import_file(self, filename, content, mimetype="text/csv"):
        return self.client.post(
            "/products/import",
            data={"file": (io.BytesIO(content), filename, mimetype)},
            content_type="multipart/form-data",
        )

    def test_product_import_csv_template_and_automatic_ids(self):
        template = self.client.get("/products/import/template")
        self.assertEqual(template.status_code, 200)
        self.assertIn("text/csv", template.headers["Content-Type"])
        template_text = template.get_data(as_text=True)
        self.assertIn("Nome;Unidade;Frequencia;Categoria", template_text)

        csv_content = (
            "ID;Nome;Unidade;Frequencia;Categoria\n"
            "999;Catupiry;KG;diaria;Queijos\n"
            ";Guardanapo;UN;;\n"
        ).encode("utf-8")
        response = self.import_file("produtos.csv", csv_content)
        self.assertEqual(response.status_code, 201, response.get_json())
        data = response.get_json()
        self.assertEqual(data["created_count"], 2)

        with self.app.app_context():
            catupiry = Product.query.filter_by(name="Catupiry").one()
            guardanapo = Product.query.filter_by(name="Guardanapo").one()
            self.assertNotEqual(catupiry.id, 999)
            self.assertGreater(catupiry.id, 0)
            self.assertEqual(catupiry.unit, "KG")
            self.assertEqual(catupiry.repeat, "daily")
            self.assertEqual(catupiry.category, "Queijos")
            self.assertEqual(guardanapo.unit, "UN")
            self.assertEqual(guardanapo.repeat, "daily")
            self.assertIsNone(guardanapo.category)

        invalid = (
            "Nome,Unidade,Frequencia\n"
            "Novo Valido,KG,daily\n"
            "Mussarela,UN,weekly\n"
        ).encode("utf-8")
        rejected = self.import_file("invalidos.csv", invalid)
        self.assertEqual(rejected.status_code, 400)
        body = rejected.get_json()
        self.assertFalse(body["ok"])
        self.assertTrue(any("Mussarela" in item for item in body["errors"]))
        with self.app.app_context():
            self.assertIsNone(Product.query.filter_by(name="Novo Valido").first())

        bad_unit = b"Nome;Unidade\nTeste;LT\n"
        self.assertEqual(self.import_file("unidade.csv", bad_unit).status_code, 400)
        self.assertEqual(self.import_file("produtos.pdf", b"%PDF").status_code, 400)
        self.assertEqual(self.import_file("vazio.csv", b"").status_code, 400)

    def test_product_import_xlsx_creates_products(self):
        worksheet = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData>'
            '<row r="1">'
            '<c r="A1" t="inlineStr"><is><t>Nome</t></is></c>'
            '<c r="B1" t="inlineStr"><is><t>Unidade</t></is></c>'
            '<c r="C1" t="inlineStr"><is><t>Frequencia</t></is></c>'
            '</row>'
            '<row r="2">'
            '<c r="A2" t="inlineStr"><is><t>Bacon</t></is></c>'
            '<c r="B2" t="inlineStr"><is><t>KG</t></is></c>'
            '<c r="C2" t="inlineStr"><is><t>weekly</t></is></c>'
            '</row>'
            '<row r="3">'
            '<c r="A3" t="inlineStr"><is><t>Refrigerante</t></is></c>'
            '<c r="B3" t="inlineStr"><is><t>UN</t></is></c>'
            '</row>'
            '</sheetData></worksheet>'
        )
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("xl/worksheets/sheet1.xml", worksheet)

        response = self.import_file(
            "produtos.xlsx",
            buffer.getvalue(),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        self.assertEqual(response.status_code, 201, response.get_json())
        self.assertEqual(response.get_json()["created_count"], 2)
        with self.app.app_context():
            bacon = Product.query.filter_by(name="Bacon").one()
            soda = Product.query.filter_by(name="Refrigerante").one()
            self.assertEqual(bacon.unit, "KG")
            self.assertEqual(bacon.repeat, "weekly")
            self.assertEqual(soda.unit, "UN")
            self.assertEqual(soda.repeat, "daily")

    def test_bulk_stock_entries_partial_and_atomic_validation(self):
        self.ensure_cycle()
        mussarela = self.product_id("Mussarela")
        caixa = self.product_id("Caixa")
        presunto = self.product_id("Presunto")

        response = self.client.post(
            "/stock/entries/bulk",
            json={
                "note": "NF 1234",
                "items": [
                    {"product_id": mussarela, "quantity": 135},
                    {"product_id": presunto, "quantity": ""},
                    {"product_id": caixa, "quantity": 24},
                ],
            },
        )
        self.assertEqual(response.status_code, 201, response.get_json())
        data = response.get_json()
        self.assertEqual(data["created_count"], 2)
        self.assertEqual(len(data["entries"]), 2)
        with self.app.app_context():
            from models.stock import StockEntry
            self.assertEqual(StockEntry.query.count(), 2)
            entry = StockEntry.query.filter_by(product_id=mussarela).one()
            self.assertAlmostEqual(entry.quantity, 135.0, places=3)
            self.assertEqual(entry.unit, "KG")
            self.assertEqual(entry.entered_unit, "KG")
            self.assertEqual(entry.note, "NF 1234")

        # Nenhuma linha preenchida.
        empty = self.client.post(
            "/stock/entries/bulk",
            json={"items": [{"product_id": mussarela, "quantity": ""}]},
        )
        self.assertEqual(empty.status_code, 402)

        # Lote com erro nao grava parcialmente.
        invalid = self.client.post(
            "/stock/entries/bulk",
            json={
                "items": [
                    {"product_id": caixa, "quantity": 10},
                    {"product_id": presunto, "quantity": 0},
                ],
            },
        )
        self.assertEqual(invalid.status_code, 402)
        self.assertIn("Linha 2", invalid.get_json()["msg"])
        with self.app.app_context():
            from models.stock import StockEntry
            self.assertEqual(StockEntry.query.count(), 2)

        # Unidade incompativel tambem nao grava parcialmente.
        incompatible = self.client.post(
            "/stock/entries/bulk",
            json={
                "items": [
                    {"product_id": caixa, "quantity": 10},
                    {"product_id": mussarela, "quantity": 5, "unit": "UN"},
                ],
            },
        )
        self.assertEqual(incompatible.status_code, 402)
        with self.app.app_context():
            from models.stock import StockEntry
            self.assertEqual(StockEntry.query.count(), 2)

    def test_pages_remove_waste_surplus_ui_and_expose_spreadsheet_flows(self):
        products = self.client.get("/produtos").get_data(as_text=True)
        self.assertIn('id="import-products"', products)
        self.assertIn('id="importModal"', products)
        self.assertIn("/products/import/template", products)
        self.assertIn("Importar planilha", products)
        self.assertNotIn("Consumo por pedido", products)

        stock = self.client.get("/entradas").get_data(as_text=True)
        self.assertIn('id="bulk-entry-form"', stock)
        self.assertIn('id="bulk-products-body"', stock)
        self.assertIn("Lancamento de entradas", stock)
        self.assertNotIn("analise de consumo", stock)

        home = self.client.get("/").get_data(as_text=True)
        self.assertNotIn("Alertas", home)
        self.assertNotIn("Desperdicio", home)
        self.assertNotIn("Sobra", home)
        settings = self.client.get("/configuracoes").get_data(as_text=True)
        self.assertNotIn("Tolerancia", settings)

        history = self.client.get("/historico").get_data(as_text=True)
        self.assertNotIn("Desperdicio", history)
        self.assertNotIn("Sobra", history)
        self.assertNotIn("acima do esperado", history)
        self.assertNotIn("abaixo do esperado", history)

        scripts = [
            "/static/js/count.js",
            "/static/js/history.js",
            "/static/js/reports.js",
            "/static/js/dashboard.js",
            "/static/js/settings.js",
            "/static/js/common.js",
        ]
        for path in scripts:
            body = self.client.get(path).get_data(as_text=True)
            for word in (
                "Desperdicio", "desperdicio", "Sobra", "sobra", "waste", "surplus",
                "above_expected", "below_expected", "acima do esperado", "abaixo do esperado",
            ):
                self.assertNotIn(word, body, f"{path} contem {word}")

        css = self.client.get("/static/css/app.css").get_data(as_text=True)
        for token in ("row-waste", "row-surplus", "metric-waste", "metric-surplus", "bar-waste", "bar-surplus"):
            self.assertNotIn(token, css, f"CSS contem {token}")

        count_js = self.client.get("/static/js/count.js").get_data(as_text=True)
        self.assertIn('id="count-hint"', home)
        self.assertIn("Anterior", count_js + home)
        self.assertIn("Atual contado", count_js + home)

        products_js = self.client.get("/static/js/products.js").get_data(as_text=True)
        self.assertIn("FormData", products_js)
        self.assertIn("/products/import", products_js)
        stock_js = self.client.get("/static/js/stock.js").get_data(as_text=True)
        self.assertIn("/stock/entries/bulk", stock_js)
        self.assertIn("data-product-id", stock_js)

    # ---------- paginas / PWA ----------

    def test_pages_render(self):
        for path in [
            "/",
            "/calculadora",
            "/historico",
            "/relatorios",
            "/produtos",
            "/configuracoes",
            "/offline",
        ]:
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)

        home = self.client.get("/").get_data(as_text=True)
        self.assertIn("/manifest.json", home)
        self.assertIn("<title>Contagem Dominos</title>", home)
        self.assertIn("mobile-dock", home)
        self.assertIn("data-theme", home)
        self.assertIn("products-cards", home)
        self.assertIn("Finalizar\n", home)
        self.assertNotIn("theme-toggle", home)
        self.assertNotIn("live-status", home)
        self.assertNotIn("Sincronizado", home)
        self.assertIn("static/vendor/socket.io.min.js", home)

        settings = self.client.get("/configuracoes").get_data(as_text=True)
        self.assertIn('id="theme-options"', settings)
        for theme in ["blue", "red", "gradient", "dark"]:
            self.assertIn(f'data-theme-value="{theme}"', settings)

    def test_pwa_manifest_service_worker_and_icons(self):
        manifest = self.client.get("/manifest.json")
        self.assertEqual(manifest.status_code, 200)
        data = manifest.get_json()
        self.assertEqual(data["name"], "Domino's Contagem")
        self.assertEqual(data["short_name"], "Domino's")
        self.assertEqual(data["start_url"], "/")
        self.assertEqual(data["display"], "standalone")
        self.assertEqual(data["theme_color"], "#006491")
        self.assertGreaterEqual(len(data["icons"]), 3)

        service_worker = self.client.get("/sw.js").get_data(as_text=True)
        self.assertIn("CACHE_NAME", service_worker)
        self.assertIn("dominos-static-v9", service_worker)
        self.assertIn("request.mode === 'navigate'", service_worker)
        self.assertNotIn("'/count'", service_worker)
        self.assertEqual(
            self.client.get("/sw.js").headers["Service-Worker-Allowed"], "/"
        )

        for icon in [
            "/static/img/favicon.ico",
            "/static/img/favicon-32.png",
            "/static/img/icon-192.png",
            "/static/img/icon-512.png",
            "/static/img/icon-maskable-512.png",
            "/static/img/apple-touch-icon.png",
        ]:
            self.assertEqual(self.client.get(icon).status_code, 200, icon)


class MigrationTestCase(unittest.TestCase):
    """Garante que bancos existentes recebem o modelo de ciclos sem perder dados."""

    LEGACY_SCHEMA = """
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

    CREATE TABLE closing (
        id INTEGER NOT NULL PRIMARY KEY,
        count_date DATE NOT NULL UNIQUE,
        closed_at DATETIME NOT NULL,
        status VARCHAR(20) NOT NULL,
        tolerance_json TEXT NOT NULL,
        products_count INTEGER NOT NULL,
        waste_count INTEGER NOT NULL,
        surplus_count INTEGER NOT NULL
    );
    INSERT INTO closing VALUES
        (1, '2026-12-13', '2026-12-13 12:00:00.000000', 'closed',
         '{}', 1, 1, 0);

    CREATE TABLE closing_item (
        id INTEGER NOT NULL PRIMARY KEY,
        closing_id INTEGER NOT NULL,
        product_id INTEGER,
        product_name VARCHAR(120) NOT NULL,
        unit VARCHAR(2) NOT NULL,
        repeat VARCHAR(10) NOT NULL,
        od_quantity FLOAT,
        quantity FLOAT NOT NULL,
        difference FLOAT,
        difference_pct FLOAT,
        classification VARCHAR(10) NOT NULL,
        FOREIGN KEY(closing_id) REFERENCES closing (id)
    );
    INSERT INTO closing_item VALUES
        (1, 1, 1, 'Mussarela', 'KG', 'daily', 10.0, 8.0,
         -2.0, 20.0, 'waste');
    """

    def test_legacy_database_is_migrated_without_data_loss(self):
        tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(tempdir.cleanup)
        db_path = os.path.join(tempdir.name, "legacy.db")

        connection = sqlite3.connect(db_path)
        connection.executescript(self.LEGACY_SCHEMA)
        connection.commit()
        connection.close()

        config = {
            "TESTING": True,
            "CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///" + db_path,
        }
        app = create_app(config)
        client = app.test_client()
        with app.app_context():
            from services.users import UserService

            UserService.provision_admin(
                "guilherme.breve", "SenhaSegura#2026", temporary=False
            )
        response = client.post(
            "/auth/login",
            data={"username": "guilherme.breve", "password": "SenhaSegura#2026"},
        )
        self.assertEqual(response.status_code, 302)

        with app.app_context():
            product_columns = {
                row[1]
                for row in db.session.execute(text("PRAGMA table_info(product)"))
            }
            item_columns = {
                row[1]
                for row in db.session.execute(
                    text("PRAGMA table_info(closing_item)")
                )
            }
            closing_columns = {
                row[1]
                for row in db.session.execute(
                    text("PRAGMA table_info(closing)")
                )
            }
            self.assertIn("grams", product_columns)
            self.assertIn("consumption_per_order", product_columns)
            self.assertIn("grams", item_columns)
            self.assertIn("consolidated", item_columns)
            self.assertIn("entries_quantity", item_columns)
            self.assertIn("available_quantity", item_columns)
            self.assertIn("expected_consumption", item_columns)
            self.assertIn("real_consumption", item_columns)
            self.assertIn("waste_pct", item_columns)
            self.assertIn("surplus_pct", item_columns)
            self.assertIn("expected_final_balance", item_columns)
            self.assertIn("type", closing_columns)
            self.assertIn("operational_date", closing_columns)
            self.assertIn("started_at", closing_columns)
            self.assertIn("finished_at", closing_columns)

            product = db.session.get(Product, 1)
            self.assertEqual(product.name, "Mussarela")
            self.assertEqual(product.od_quantity, 10.0)
            self.assertIsNone(product.grams)

            legacy = db.session.get(Closing, 1)
            self.assertEqual(legacy.type, "daily")
            self.assertEqual(legacy.operational_date.isoformat(), "2026-12-13")
            self.assertEqual(legacy.status, "closed")
            self.assertIsNotNone(legacy.finished_at)

            item = db.session.get(ClosingItem, 1)
            self.assertEqual(item.quantity, 8.0)
            self.assertIsNone(item.grams)
            self.assertIsNone(item.consolidated)
            serialized = serialize_item(item)
            self.assertEqual(serialized["consolidated"], 8.0)
            self.assertIsNone(serialized["grams"])
            self.assertFalse(serialized["analysis_available"])
            self.assertEqual(serialized["classification"], "legacy")
            self.assertEqual(serialized["variation"]["status"], "legacy")
            self.assertIsNone(serialized["variation"]["diff"])
            self.assertIsNone(serialized["expected_consumption"])
            self.assertIsNone(serialized["real_consumption"])
            self.assertIsNone(serialized["waste_quantity"])
            self.assertIsNone(serialized["surplus_quantity"])
            self.assertEqual(serialized["difference"], -2.0)

        detail = client.get("/history/1").get_json()
        legacy_item = detail["items"][0]
        self.assertEqual(legacy_item["consolidated"], 8.0)
        self.assertEqual(legacy_item["quantity"], 8.0)
        self.assertEqual(legacy_item["classification"], "legacy")
        self.assertFalse(legacy_item["analysis_available"])
        self.assertIsNone(legacy_item["expected_consumption"])
        self.assertEqual(detail["type"], "daily")
        self.assertEqual(detail["operational_date"], "2026-12-13")

        report = client.get("/reports/1").get_json()
        self.assertEqual(report["rows"][0]["classification"], "legacy")
        self.assertIsNone(report["rows"][0]["expected_consumption"])
        pulse = client.get("/reports/1/pulse.csv").get_data(as_text=True)
        self.assertIn("Mussarela;10;8;KG", pulse)

        # Executar novamente nao recria nem falha (migracao idempotente)
        repeated = create_app(config)
        with app.app_context():
            db.session.remove()
            db.engine.dispose()
        with repeated.app_context():
            db.session.remove()
            db.engine.dispose()


if __name__ == "__main__":
    unittest.main()