from routes import (
    calc,
    count,
    dashboard,
    history,
    products,
    reports,
    settings,
    stock,
)

bps = {
    products.products_bp: "/products",
    calc.calc_bp: "/calc",
    count.count_bp: "/count",
    history.history_bp: "/history",
    reports.reports_bp: "/reports",
    settings.settings_bp: "/settings",
    stock.stock_bp: "/stock",
    dashboard.dashboard_bp: "/dashboard",
}
