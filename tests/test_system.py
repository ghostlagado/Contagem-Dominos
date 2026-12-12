import os
import sqlite3
import tempfile
import unittest

from sqlalchemy import text

from app import create_app
from models import Closing, ClosingItem, Correction, Product
from utils.counting import serialize_item
from utils.db import db

MONDAY = "2026-12-14"
SUNDAY = "2026-12-13"


class SystemTestCase(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        db_path = os.path.join(self.tempdir.name, "test.db")
        self.app = create_app({
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///" + db_path,
        })
        self.client = self.app.test_client()
        os.environ["COUNT_DATE"] = MONDAY

        with self.app.app_context():
            db.session.add_all([
                Product(name="Mussarela", unit="KG", repeat="daily", od_quantity=10.0),
                Product(name="Farinha", unit="KG", repeat="weekly", od_quantity=20.0),
                Product(name="Caixa", unit="UN", repeat="daily", od_quantity=25.0),
            ])
            db.session.commit()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
        self.tempdir.cleanup()
        os.environ.pop("COUNT_DATE", None)

    # ---------- helpers ----------

    def set_day(self, day):
        os.environ["COUNT_DATE"] = day

    def product_id(self, name):
        with self.app.app_context():
            return Product.query.filter_by(name=name).one().id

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
        self.assertEqual(self.patch_quantity("Mussarela", 8).status_code, 200)
        self.assertEqual(self.patch_quantity("Caixa", 30).status_code, 200)

    def close_day(self, confirm=True):
        return self.client.post("/count/close", json={"confirm": confirm})

    # ---------- frequencia ----------

    def test_daily_products_show_every_day_and_weekly_only_on_sunday(self):
        data = self.count_data()
        names = [item["name"] for item in data["products"]]
        self.assertEqual(sorted(names), ["Caixa", "Mussarela"])
        self.assertEqual(data["stats"]["weekly"], 0)
        self.assertEqual(data["hidden_weekly"], 1)
        self.assertFalse(data["is_sunday"])

        weekly_id = self.product_id("Farinha")
        blocked = self.client.patch(
            f"/count/item/{weekly_id}", json={"quantity": 10}
        )
        self.assertEqual(blocked.status_code, 402)

        self.set_day(SUNDAY)
        data = self.count_data()
        names = [item["name"] for item in data["products"]]
        self.assertIn("Farinha", names)
        self.assertEqual(data["stats"]["weekly"], 1)
        self.assertTrue(data["is_sunday"])

    # ---------- classificacao ----------

    def test_tolerance_classification_respects_unit(self):
        waste = self.patch_quantity("Mussarela", 5).get_json()["product"]
        self.assertEqual(waste["variation"]["status"], "waste")
        self.assertEqual(waste["variation"]["diff"], -5.0)
        self.assertEqual(waste["variation"]["pct"], 50.0)

        near = self.patch_quantity("Mussarela", 9.8).get_json()["product"]
        self.assertEqual(near["variation"]["status"], "normal")

        mild = self.patch_quantity("Mussarela", 8.8).get_json()["product"]
        self.assertEqual(mild["variation"]["status"], "normal")

        surplus = self.patch_quantity("Mussarela", 13).get_json()["product"]
        self.assertEqual(surplus["variation"]["status"], "surplus")

        unit_waste = self.patch_quantity("Caixa", 10).get_json()["product"]
        self.assertEqual(unit_waste["variation"]["status"], "waste")

        unit_surplus = self.patch_quantity("Caixa", 28).get_json()["product"]
        self.assertEqual(unit_surplus["variation"]["status"], "surplus")

        unit_mild = self.patch_quantity("Caixa", 24).get_json()["product"]
        self.assertEqual(unit_mild["variation"]["status"], "normal")

    def test_clearing_quantity_returns_pending(self):
        self.patch_quantity("Mussarela", 9)
        cleared = self.patch_quantity("Mussarela", "").get_json()["product"]
        self.assertIsNone(cleared["quantity"])
        self.assertEqual(cleared["variation"]["status"], "pending")

        negative = self.patch_quantity("Mussarela", -1)
        self.assertEqual(negative.status_code, 402)

    # ---------- fechamento ----------

    def test_close_requires_confirmation_and_all_quantities(self):
        self.assertEqual(self.close_day(confirm=False).status_code, 402)

        self.patch_quantity("Mussarela", 8)
        pending = self.close_day()
        self.assertEqual(pending.status_code, 402)
        self.assertIn("Caixa", pending.get_json()["msg"])

        self.patch_quantity("Caixa", 30)
        response = self.close_day()
        self.assertEqual(response.status_code, 201)

        with self.app.app_context():
            closing = Closing.query.one()
            self.assertEqual(closing.products_count, 2)
            self.assertEqual(ClosingItem.query.count(), 2)
            # Produtos semanais nao interferem no fechamento diario
            farinha = Product.query.filter_by(name="Farinha").one()
            self.assertEqual(farinha.od_quantity, 20.0)
            self.assertIsNone(farinha.quantity)
            # Proximo ciclo preparado
            mussarela = Product.query.filter_by(name="Mussarela").one()
            self.assertEqual(mussarela.od_quantity, 8.0)
            self.assertIsNone(mussarela.quantity)

        data = self.count_data()
        self.assertTrue(data["closed"])
        self.assertEqual(data["closing_id"], 1)

    def test_cannot_close_twice_or_edit_finalized_count(self):
        self.fill_daily()
        self.assertEqual(self.close_day().status_code, 201)

        self.assertEqual(self.close_day().status_code, 409)
        self.assertEqual(self.patch_quantity("Mussarela", 4).status_code, 409)

        with self.app.app_context():
            self.assertEqual(Closing.query.count(), 1)
            self.assertEqual(ClosingItem.query.count(), 2)

    def test_sunday_close_includes_weekly_products(self):
        self.set_day(SUNDAY)
        self.fill_daily()
        self.assertEqual(self.patch_quantity("Farinha", 18).status_code, 200)
        self.assertEqual(self.close_day().status_code, 201)

        with self.app.app_context():
            closing = Closing.query.one()
            self.assertEqual(closing.products_count, 3)
            names = [item.product_name for item in closing.items]
            self.assertIn("Farinha", names)
            farinha = Product.query.filter_by(name="Farinha").one()
            self.assertEqual(farinha.od_quantity, 18.0)
            self.assertIsNone(farinha.quantity)

        self.set_day("2026-12-14")
        data = self.count_data()
        self.assertFalse(data["closed"])
        names = [item["name"] for item in data["products"]]
        self.assertNotIn("Farinha", names)
        mussarela = next(item for item in data["products"] if item["name"] == "Mussarela")
        self.assertEqual(mussarela["od_quantity"], 8.0)
        self.assertIsNone(mussarela["quantity"])

    # ---------- historico / imutabilidade ----------

    def test_history_is_immutable_and_corrections_are_new_events(self):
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
        self.assertEqual(detail["products_count"], 2)
        self.assertEqual(len(detail["items"]), 2)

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

    # ---------- relatorios ----------

    def test_report_uses_closing_snapshot(self):
        self.fill_daily()
        self.assertEqual(self.close_day().status_code, 201)

        # Alterar o cadastro depois do fechamento nao muda o relatorio
        mussarela_id = self.product_id("Mussarela")
        self.assertEqual(
            self.client.patch(
                f"/products?id={mussarela_id}",
                json={"name": "Mussarela Premium"},
            ).status_code,
            200,
        )

        report = self.client.get("/reports/1").get_json()
        self.assertEqual(len(report["rows"]), 2)
        row = next(item for item in report["rows"] if item["product"] == "Mussarela")
        self.assertEqual(row["od_quantity"], 10.0)
        self.assertEqual(row["quantity"], 8.0)
        self.assertEqual(row["grams"], None)
        self.assertEqual(row["consolidated"], 8.0)
        self.assertEqual(row["unit"], "KG")

        csv_response = self.client.get("/reports/1/csv")
        self.assertEqual(csv_response.status_code, 200)
        self.assertIn("text/csv", csv_response.headers["Content-Type"])
        self.assertIn("pulse_2026-12-14.csv", csv_response.headers["Content-Disposition"])
        body = csv_response.get_data(as_text=True)
        self.assertIn(
            "Produto;Quantidade anterior;Quantidade principal;"
            "Gramagem (GR);Total consolidado;Unidade",
            body,
        )
        self.assertIn("Mussarela;10;8;;8;KG", body)
        self.assertIn("Caixa;25;30;;30;UN", body)

    # ---------- gramagem ----------

    def test_grams_are_consolidated_in_kg_and_preserved(self):
        self.assertEqual(self.patch_quantity("Mussarela", 2).status_code, 200)
        self.assertEqual(self.patch_grams("Mussarela", 350).status_code, 200)

        mussarela = next(
            item for item in self.count_data()["products"]
            if item["name"] == "Mussarela"
        )
        self.assertEqual(mussarela["quantity"], 2.0)
        self.assertEqual(mussarela["grams"], 350.0)
        self.assertEqual(mussarela["consolidated"], 2.35)

        # Atualizar a quantidade principal nao apaga a gramagem
        self.assertEqual(self.patch_quantity("Mussarela", 2.5).status_code, 200)
        mussarela = next(
            item for item in self.count_data()["products"]
            if item["name"] == "Mussarela"
        )
        self.assertEqual(mussarela["grams"], 350.0)
        self.assertEqual(mussarela["consolidated"], 2.85)

        self.assertEqual(self.patch_quantity("Caixa", 30).status_code, 200)
        self.assertEqual(self.close_day().status_code, 201)

        with self.app.app_context():
            item = ClosingItem.query.filter_by(product_name="Mussarela").one()
            self.assertEqual(item.quantity, 2.5)
            self.assertEqual(item.grams, 350.0)
            self.assertEqual(item.consolidated, 2.85)
            self.assertEqual(item.difference, -7.15)

            product = Product.query.filter_by(name="Mussarela").one()
            self.assertEqual(product.od_quantity, 2.85)
            self.assertIsNone(product.quantity)
            self.assertIsNone(product.grams)

        report = self.client.get("/reports/1").get_json()
        row = next(item for item in report["rows"] if item["product"] == "Mussarela")
        self.assertEqual(row["quantity"], 2.5)
        self.assertEqual(row["grams"], 350.0)
        self.assertEqual(row["consolidated"], 2.85)

        body = self.client.get("/reports/1/csv").get_data(as_text=True)
        self.assertIn("Mussarela;10;2,5;350;2,85;KG", body)

    def test_grams_validation_and_un_keeps_units(self):
        self.assertEqual(self.patch_grams("Mussarela", 1000).status_code, 402)
        self.assertEqual(self.patch_grams("Mussarela", -5).status_code, 402)
        self.assertEqual(self.patch_grams("Mussarela", "abc").status_code, 402)

        self.assertEqual(self.patch_quantity("Mussarela", 8).status_code, 200)
        self.assertEqual(self.patch_quantity("Caixa", 5).status_code, 200)
        self.assertEqual(self.patch_grams("Caixa", 200).status_code, 200)

        caixa = next(
            item for item in self.count_data()["products"]
            if item["name"] == "Caixa"
        )
        # UN: gramagem e informativa, sem conversao dimensional
        self.assertEqual(caixa["quantity"], 5.0)
        self.assertEqual(caixa["grams"], 200.0)
        self.assertEqual(caixa["consolidated"], 5.0)

        self.assertEqual(self.close_day().status_code, 201)

        with self.app.app_context():
            item = ClosingItem.query.filter_by(product_name="Caixa").one()
            self.assertEqual(item.quantity, 5.0)
            self.assertEqual(item.grams, 200.0)
            self.assertEqual(item.consolidated, 5.0)
            product = Product.query.filter_by(name="Caixa").one()
            self.assertEqual(product.od_quantity, 5.0)
            self.assertIsNone(product.grams)

        body = self.client.get("/reports/1/csv").get_data(as_text=True)
        self.assertIn("Caixa;25;5;200;5;UN", body)

    def test_partial_updates_do_not_clear_the_other_field(self):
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
        # O valor aplicado pela calculadora passa pela mesma rota da contagem
        self.patch_quantity("Mussarela", 8)
        self.fill_daily()
        self.assertEqual(self.close_day().status_code, 201)

        blocked = self.client.patch(
            f"/count/item/{self.product_id('Mussarela')}",
            json={"quantity": 3.8},
        )
        self.assertEqual(blocked.status_code, 409)

    # ---------- configuracoes ----------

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

        waste = self.patch_quantity("Mussarela", 8).get_json()["product"]
        self.assertEqual(waste["variation"]["status"], "waste")

        unit_waste = self.patch_quantity("Caixa", 24).get_json()["product"]
        self.assertEqual(unit_waste["variation"]["status"], "waste")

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

        self.fill_daily()
        self.assertEqual(self.close_day().status_code, 201)
        protected = self.client.delete(f"/products?id={self.product_id('Mussarela')}")
        self.assertEqual(protected.status_code, 409)

        removable_id = created.get_json()["product"]["id"]
        removed = self.client.delete(f"/products?id={removable_id}")
        self.assertEqual(removed.status_code, 200)

    # ---------- paginas ----------

    def test_pages_render(self):
        for path in ["/", "/calculadora", "/historico", "/relatorios", "/produtos", "/configuracoes"]:
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)


class MigrationTestCase(unittest.TestCase):
    """Garante que bancos existentes recebem as colunas novas sem perder dados."""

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
            "SQLALCHEMY_DATABASE_URI": "sqlite:///" + db_path,
        }
        app = create_app(config)
        client = app.test_client()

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
            self.assertIn("grams", product_columns)
            self.assertIn("grams", item_columns)
            self.assertIn("consolidated", item_columns)

            product = db.session.get(Product, 1)
            self.assertEqual(product.name, "Mussarela")
            self.assertEqual(product.od_quantity, 10.0)
            self.assertIsNone(product.grams)

            item = db.session.get(ClosingItem, 1)
            self.assertEqual(item.quantity, 8.0)
            self.assertIsNone(item.grams)
            self.assertIsNone(item.consolidated)
            legacy = serialize_item(item)
            self.assertEqual(legacy["consolidated"], 8.0)
            self.assertIsNone(legacy["grams"])

        detail = client.get("/history/1").get_json()
        self.assertEqual(detail["items"][0]["consolidated"], 8.0)
        self.assertEqual(detail["items"][0]["quantity"], 8.0)

        # Executar novamente nao recria nem falha (migracao idempotente)
        create_app(config)


if __name__ == "__main__":
    unittest.main()
