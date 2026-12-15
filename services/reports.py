"""Geracao e exportacao de relatorios a partir de fechamentos imutaveis."""

import csv
import io

from models.counting import Closing
from utils.counting import closing_summary


def number(value):
    if value is None:
        return ""
    text = f"{float(value):.3f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")


class ReportService:
    """Relatorio Pulse manual: sempre derivado do fechamento persistido."""

    @staticmethod
    def get_closing(closing_id):
        return Closing.query.get(closing_id)

    @staticmethod
    def rows(closing):
        rows = []
        for item in closing.items:
            rows.append({
                "product": item.product_name,
                "product_id": item.product_id,
                "od_quantity": item.od_quantity,
                "quantity": item.quantity,
                "grams": item.grams,
                "consolidated": (
                    item.consolidated
                    if item.consolidated is not None
                    else item.quantity
                ),
                "unit": item.unit,
                "classification": item.classification,
                "difference": item.difference,
                "difference_pct": item.difference_pct,
                "entries_quantity": item.entries_quantity,
                "available_quantity": item.available_quantity,
                "expected_consumption": item.expected_consumption,
                "real_consumption": item.real_consumption,
                "deviation_abs": item.deviation_abs,
                "deviation_pct": item.deviation_pct,
                "surplus_estimated": item.surplus_estimated,
                "waste_estimated": item.waste_estimated,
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
                item.product_name,
                number(item.od_quantity),
                number(item.quantity),
                number(item.grams),
                number(consolidated),
                item.unit,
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
                item.product_name,
                number(item.od_quantity),
                number(consolidated),
                item.unit,
            ])
        return "\ufeff" + buffer.getvalue()
