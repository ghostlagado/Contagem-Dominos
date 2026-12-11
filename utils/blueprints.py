from routes import (
    calc,
    count,
    history,
    products,
    reports,
    settings,
)

bps = {
    products.products_bp: "/products",
    calc.calc_bp: "/calc",
    count.count_bp: "/count",
    history.history_bp: "/history",
    reports.reports_bp: "/reports",
    settings.settings_bp: "/settings",
}
