"""Configuracao da navegacao principal compartilhada entre desktop e mobile."""

from services.authorization import has_permission


class NavigationService:
    """Monta as quatro opcoes principais e o menu secundario conforme permissao."""

    PRIMARY = (
        {"key": "count", "label": "Contagem", "href": "/", "icon": "bi-list-check", "permission": "count.view"},
        {"key": "calc", "label": "Calculadora", "href": "/calculadora", "icon": "bi-calculator", "permission": "calc.use"},
        {"key": "history", "label": "Histórico", "href": "/historico", "icon": "bi-clock-history", "permission": "history.view"},
        {"key": "stock", "label": "Entradas", "href": "/entradas", "icon": "bi-box-arrow-in-down", "permission": "stock.view"},
    )

    SECONDARY = (
        {"key": "dashboard", "label": "Dashboard", "href": "/dashboard", "icon": "bi-bar-chart-line", "permission": "dashboard.view"},
        {"key": "reports", "label": "Relatórios", "href": "/relatorios", "icon": "bi-file-earmark-text", "permission": "reports.view"},
        {"key": "products", "label": "Produtos", "href": "/produtos", "icon": "bi-box-seam", "permission": "products.manage"},
        {"key": "settings", "label": "Configurações", "href": "/configuracoes", "icon": "bi-sliders", "permission": "settings.manage"},
        {"key": "users", "label": "Gestão de usuários", "href": "/configuracoes#usuarios", "icon": "bi-people", "permission": "users.manage"},
        {"key": "account", "label": "Alterar senha", "href": "/auth/change-password", "icon": "bi-key", "permission": None},
    )

    @staticmethod
    def _items(source, user, active):
        items = []
        for item in source:
            permission = item["permission"]
            if permission and not has_permission(user, permission):
                continue
            data = dict(item)
            data["active"] = item["key"] == active
            items.append(data)
        return items

    @staticmethod
    def for_user(user, active=None):
        if user is None:
            return {"primary": [], "secondary": []}
        return {
            "primary": NavigationService._items(
                NavigationService.PRIMARY, user, active
            ),
            "secondary": NavigationService._items(
                NavigationService.SECONDARY, user, active
            ),
        }
