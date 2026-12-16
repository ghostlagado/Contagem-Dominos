from routes import (
    auth,
    calc,
    count,
    dashboard,
    history,
    products,
    reports,
    settings,
    stock,
    users,
)

bps = {
    auth.auth_bp: "/auth",
    users.users_bp: "/users",
    products.products_bp: "/products",
    calc.calc_bp: "/calc",
    count.count_bp: "/count",
    history.history_bp: "/history",
    reports.reports_bp: "/reports",
    settings.settings_bp: "/settings",
    stock.stock_bp: "/stock",
    dashboard.dashboard_bp: "/dashboard",
}
