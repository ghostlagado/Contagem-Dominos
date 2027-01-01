# Contagem Dominos

**Sistema web de controle de estoque e fechamento de contagem para operação de pizzaria.**

O Contagem Dominos organiza a contagem diária e semanal dos ingredientes, registra movimentações e compara o consumo esperado com o estoque contado para ajudar a identificar desperdícios e sobras.

<!-- ![Tela de contagem diária](docs/screenshots/contagem-diaria.png) -->
<img width="1358" height="768" alt="image" src="https://github.com/user-attachments/assets/4f347fce-5468-4c1e-a22b-72bc2d986183" />

## Destaques

- Contagem de produtos em KG e UN.
- Registro de entradas e movimentações de estoque.
- Cálculo de consumo esperado com base nos pedidos.
- Análise de desperdício e sobra.
- Fechamentos diários e semanais com histórico.
- Relatórios para lançamento manual no Pulse.
- Atualização em tempo real e instalação como PWA.

## Tecnologias

![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-000000?logo=flask&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?logo=sqlite&logoColor=white)
![Flask-SocketIO](https://img.shields.io/badge/Realtime-Socket.IO-25A162)
![PWA](https://img.shields.io/badge/PWA-5A0FC8)

## Status

Aplicação web com autenticação, histórico auditável e interface responsiva para uso em dispositivos móveis e desktops.

## Configuração de segurança

| Variável | Padrão | Descrição |
|---|---|---|
| `SESSION_COOKIE_SECURE` | `true` se `PRODUCTION=true` ou `FLASK_ENV=production` | Envia o cookie de sessão apenas over HTTPS; habilita HSTS |
| `PRODUCTION` | `false` | Marca o ambiente de produção |
| `TRUST_PROXY` | `false` | Habilita `ProxyFix` para usar `X-Forwarded-For`/`X-Forwarded-Proto` **somente** atrás de proxy confiável |
| `PROXY_FIX_HOPS` | `1` | Número de proxies confiáveis |
| `DEBUG` | `false` | Habilita debug somente em `HOST=127.0.0.1` (ou com `ALLOW_REMOTE_DEBUG=1`) |
| `LOGIN_MAX_ATTEMPTS` | `5` | Falhas por usuário dentro da janela |
| `LOGIN_WINDOW_MINUTES` | `10` | Janela do limite de tentativas |
| `LOGIN_NETWORK_MAX_ATTEMPTS` | `20` | Falhas por identificador de rede (IP + User-Agent, por padrão) |
| `LOGIN_RATE_LIMIT_MODE` | `ip_user_agent` | `ip_user_agent` (IP + User-Agent), `ip` ou `user_agent` |
| `CONTENT_SECURITY_POLICY` | Política rígida do app | Sobrescreve o header CSP |
| `INITIAL_ADMIN_USERNAME` / `INITIAL_ADMIN_PASSWORD` | — | Provisiona o administrador inicial em banco vazio |

O limite de login usa uma tabela própria (`login_attempt`) com **falha fechada** e não depende da gravação do log de auditoria. Os identificadores de rede são armazenados apenas como hash (sem IP ou User-Agent em claro).

- `ip_user_agent`: bloqueia a combinação IP + User-Agent (padrão); alterar o User-Agent cria um bucket novo.
- `ip`: bloqueia por IP, independente do User-Agent (mais rígido contra rotação de User-Agent, mas pode afetar usuários atrás do mesmo NAT).
- `user_agent`: bloqueia por User-Agent, independente do IP (útil contra IPs rotativos com o mesmo cliente).

Em produção atrás de reverse proxy, configure `TRUST_PROXY=true` para que o IP considerado seja o do cliente (`X-Forwarded-For`); **não** habilite isso se o proxy não sobrescrever esses headers.
