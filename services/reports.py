"""Geracao e exportacao de relatorios a partir de fechamentos imutaveis."""

import csv
import io

from models.counting import Closing
from utils.counting import closing_summary, cycle_tolerance, serialize_item


FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def number(value):
    if value is None:
        return ""
    text = f"{float(value):.3f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")


def csv_text(value):
    """Neutraliza formula injection em celulas de texto exportadas para Excel."""
    text = "" if value is None else str(value)
    if text.startswith(FORMULA_PREFIXES):
        return "'" + text
    return text


class ReportService:
    """Relatorio Pulse manual: sempre derivado do fechamento persistido."""

    @staticmethod
    def get_closing(closing_id):
        return Closing.query.get(closing_id)

    @staticmethod
    def rows(closing):
        tolerance = cycle_tolerance(closing)
        rows = []
        for item in closing.items:
            data = serialize_item(item, tolerance)
            rows.append({
                "product": data["product_name"],
                "product_id": data["product_id"],
                "od_quantity": data["od_quantity"],
                "quantity": data["quantity"],
                "grams": data["grams"],
                "consolidated": data["consolidated"],
                "physical_balance": data["physical_balance"],
                "unit": data["unit"],
                "classification": data["classification"],
                "difference": data["difference"],
                "difference_pct": data["difference_pct"],
                "variation": data["variation"],
                "entries_quantity": data["entries_quantity"],
                "available_quantity": data["available_quantity"],
                "orders_quantity": data["orders_quantity"],
                "consumption_reference": data["consumption_reference"],
                "consumption_source": data["consumption_source"],
                "expected_consumption": data["expected_consumption"],
                "real_consumption": data["real_consumption"],
                "expected_final_balance": data["expected_final_balance"],
                "variation_quantity": data["variation_quantity"],
                "variation_pct": data["variation_pct"],
                "waste_quantity": data["waste_quantity"],
                "waste_pct": data["waste_pct"],
                "surplus_quantity": data["surplus_quantity"],
                "surplus_pct": data["surplus_pct"],
                "deviation_abs": data["deviation_abs"],
                "deviation_pct": data["deviation_pct"],
                "surplus_estimated": data["surplus_estimated"],
                "waste_estimated": data["waste_estimated"],
                "analysis_available": data["analysis_available"],
            })
        return rows

    @staticmethod
    def payload(closing):
        return {"closing": closing_summary(closing), "rows": ReportService.rows(closing)}

    @staticmethod
    def detail_csv(closing):
        buffer = io.StringIO()
        writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
        writer.writerow([
            "Produto",
            "Quantidade anterior",
            "Quantidade principal",
            "Gramagem (GR)",
            "Total consolidado",
            "Unidade",
        ])
        for item in closing.items:
            consolidated = (
                item.consolidated
                if item.consolidated is not None
                else item.quantity
            )
            writer.writerow([
                csv_text(item.product_name),
                number(item.od_quantity),
                number(item.quantity),
                number(item.grams),
                number(consolidated),
                csv_text(item.unit),
            ])
        return "\ufeff" + buffer.getvalue()

    @staticmethod
    def pulse_csv(closing):
        """CSV enxuto para lancamento manual no Pulse: Produto;OLD;Atual;Unidade."""
        buffer = io.StringIO()
        writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
        writer.writerow(["Produto", "OLD", "Atual", "Unidade"])
        for item in closing.items:
            consolidated = (
                item.consolidated
                if item.consolidated is not None
                else item.quantity
            )
            writer.writerow([
                csv_text(item.product_name),
                number(item.od_quantity),
                number(consolidated),
                csv_text(item.unit),
            ])
        return "\ufeff" + buffer.getvalue()
