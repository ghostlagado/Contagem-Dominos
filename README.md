# Contagem Dominos

Aplicação web para contagem diária e semanal de estoque, controle de entradas, análise de consumo, fechamento auditável e geração de relatórios para lançamento manual no Pulse.

Desenvolvida para a operação de uma loja Domino's, com foco em velocidade de lançamento, integridade dos dados e leitura clara de desperdícios e sobras.

![Tela de contagem diária](docs/screenshots/contagem-diaria.png)

## Sumário

1. [Apresentação](#1-apresentação)
2. [Objetivo](#2-objetivo)
3. [Funcionalidades](#3-funcionalidades)
4. [Tecnologias](#4-tecnologias)
5. [Arquitetura](#5-arquitetura)
6. [Estrutura de diretórios](#6-estrutura-de-diretórios)
7. [Requisitos e instalação](#7-requisitos-e-instalação)
8. [Configuração de ambiente](#8-configuração-de-ambiente)
9. [Banco de dados](#9-banco-de-dados)
10. [Execução](#10-execução)
11. [WebSocket e tempo real](#11-websocket-e-tempo-real)
12. [PWA e uso offline](#12-pwa-e-uso-offline)
13. [Regras de contagem](#13-regras-de-contagem)
14. [Fechamento diário e semanal](#14-fechamento-diário-e-semanal)
15. [Movimentações de estoque](#15-movimentações-de-estoque)
16. [Análise de consumo e configurações](#16-análise-de-consumo-e-configurações)
17. [Segurança e integridade](#17-segurança-e-integridade)
18. [Testes e screenshots](#18-testes-e-screenshots)
19. [Manutenção e evolução](#19-manutenção-e-evolução)

## 1. Apresentação

O **Contagem Dominos** substitui planilhas operacionais por um fluxo guiado de contagem de estoque. A loja abre o ciclo do dia, lança as quantidades contadas, registra entradas de mercadoria, acompanha divergências contra o dia anterior, informa o volume de pedidos e finaliza o dia gerando um histórico imutável.

O sistema preserva o histórico de todos os fechamentos e permite gerar relatórios em CSV para conferência e lançamento manual no Pulse. Não existe integração automática com o Pulse.

## 2. Objetivo

- Reduzir o tempo de contagem e a chance de erros de digitação.
- Separar claramente a quantidade anterior (`OD`), a quantidade atual e as entradas do dia.
- Sinalizar desperdício excessivo e sobra excessiva com base em tolerâncias configuráveis.
- Garantir que um fechamento concluído nunca seja sobrescrito ou editado.
- Oferecer indicadores diários e semanais para decisão operacional.
- Manter o sistema simples de operar em desktop e celular, inclusive em modo PWA.

## 3. Funcionalidades

- **Contagem diária:** produtos `daily` todos os dias; produtos `weekly` somente aos domingos.
- **Indicadores de divergência:** alerta vermelho para desperdício excessivo, laranja para sobra excessiva e neutro/verde para variação normal.
- **Disponibilidade real:** quantidade anterior + entradas do ciclo − quantidade atual.
- **Entradas de estoque:** registro individual com produto, quantidade, unidade (`KG`, `GR` ou `UN`), data/hora, responsável padrão local e observação; histórico filtrável e paginado.
- **Volume de pedidos:** pedidos por data operacional, com percentual sistêmico padrão de 20% quando não informados.
- **Análise de consumo:** consumo real, consumo esperado, desvio absoluto/percentual, sobra e desperdício estimados, com referência opcional de consumo por pedido cadastrada por produto.
- **Fechamento transacional:** snapshot completo do dia, bloqueio de alterações e preparação automática do próximo ciclo.
- **Histórico imutável:** consulta de fechamentos, itens, entradas consideradas e correções append-only.
- **Relatórios para o Pulse:** CSV resumido (`Produto;OLD;Atual;Unidade`) e CSV detalhado, sempre gerados a partir do histórico fechado.
- **Dashboard gerencial:** visão diária e semanal com indicadores, gráficos SVG nativos, filtros por período, fechamento, tipo, produto e categoria, além de paginação.
- **Calculadora:** uso livre e vínculo opcional a produtos da contagem aberta, com busca, modos definir/adicionar/subtrair e aplicação validada pelo backend.
- **Temas:** azul, vermelho, gradiente, natal e escuro, persistidos em `localStorage`, com partículas sazonais discretas que respeitam `prefers-reduced-motion`.
- **PWA:** manifest, ícones, service worker com cache de assets estáticos e página offline.

## 4. Tecnologias

| Camada | Tecnologia |
| --- | --- |
| Backend | Python 3.12 + Flask 3 |
| Banco de dados | SQLite 3 via Flask-SQLAlchemy / SQLAlchemy 2 |
| Tempo real | Flask-SocketIO + Simple WebSocket |
| Frontend | Jinja2 + Bootstrap 5.3 + Bootstrap Icons |
| Gráficos | SVG nativo gerado em JavaScript (sem dependência externa) |
| PWA | Web App Manifest + Service Worker |
| Testes | `unittest` nativo do Python |

## 5. Arquitetura

A aplicação segue uma separação leve em camadas, mantendo Flask, SQLite e Bootstrap:

- **Rotas (`routes/`):** apenas validação de entrada HTTP, chamada de serviço, mapeamento de erros e emissão de eventos.
- **Serviços (`services/`):** regras de negócio OOP: `InventoryService`, `StockEntryService`, `OrderVolumeService`, `CountingService`, `ClosingService`, `ConsumptionAnalysisService`, `DashboardService` e `ReportService`.
- **Repositórios (`repositories/`):** consultas reutilizáveis de produtos, estoque e inventário.
- **Models (`models/`):** `Product`, `Closing`, `ClosingItem`, `Correction`, `Setting`, `StockEntry` e `OrderVolume`.
- **Utilitários (`utils/`):** ciclos, cálculo de tolerância, serialização, banco, respostas HTTP, Socket.IO e registro de blueprints.
- **Frontend (`templates/` e `static/`):** templates Jinja2, JavaScript modular por tela, CSS centralizado com variáveis por tema e service worker.

Os ciclos são a unidade central: cada abertura cria um `Closing` aberto (`daily` ou `weekly`), vinculado a uma `operational_date`. Fechamento e itens do fechamento guardam snapshots independentes dos campos voláteis dos produtos.

## 6. Estrutura de diretórios

```text
Contagem-Dominos/
├── app.py                  # Fábrica Flask, migrações aditivas e triggers SQLite
├── requirements.txt
├── models/
│   ├── product.py          # Produto, unidade, frequência, categoria e referência
│   ├── counting.py         # Closing, ClosingItem e Correction
│   ├── stock.py            # StockEntry e OrderVolume
│   └── setting.py
├── repositories/
│   ├── products.py
│   ├── inventory.py
│   └── stock.py
├── services/
│   ├── inventory.py
│   ├── stock.py
│   ├── counting.py
│   ├── closing.py
│   ├── consumption.py
│   ├── dashboard.py
│   └── reports.py
├── routes/
│   ├── count.py            # Contagem, pedidos, abertura e fechamento
│   ├── stock.py            # Entradas de estoque e pedidos
│   ├── dashboard.py        # Dados agregados do dashboard
│   ├── history.py
│   ├── reports.py
│   ├── products.py
│   ├── calc.py
│   └── settings.py
├── utils/
│   ├── counting.py         # Ciclos, tolerância, consolidação e serialização
│   ├── blueprints.py
│   ├── db.py
│   ├── http.py
│   ├── infos.py
│   ├── realtime.py
│   └── socket.py
├── templates/              # base, contagem, calculadora, entradas, dashboard, etc.
├── static/
│   ├── css/app.css         # Temas centralizados por variáveis CSS
│   ├── js/                 # common, count, calc, stock, dashboard, history, reports...
│   ├── img/                # Logo e ícones PWA
│   ├── vendor/socket.io.min.js
│   ├── manifest.json
│   └── sw.js
├── tests/
│   ├── test_system.py      # Regras históricas e regressões
│   └── test_evolution.py   # Entradas, consumo, dashboard, temas, segurança
├── docs/screenshots/       # Capturas reais da aplicação
└── instance/contagem.db    # Banco SQLite local (criado automaticamente)
```

## 7. Requisitos e instalação

Requisitos:

- Python 3.10 ou superior (recomendado 3.12)
- Navegador moderno com suporte a JavaScript, WebSocket e PWA

Instalação em ambiente virtual:

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Alternativamente, use diretamente o interpretador do ambiente:

```bash
venv/bin/python -m pip install -r requirements.txt
```

## 8. Configuração de ambiente

As variáveis podem ser definidas no ambiente do processo ou em um arquivo `.env` na raiz do projeto (carregado via `python-dotenv`).

| Variável | Padrão | Descrição |
| --- | --- | --- |
| `DEBUG` | `false` | Ativa modo debug do Flask quando `true`, `yes` ou `1`. |
| `HOST` | `0.0.0.0` | Endereço de escuta do servidor. |
| `PORT` | `5000` | Porta HTTP. |
| `DB_URI` | `sqlite:///instance/contagem.db` | URI SQLAlchemy do banco. |
| `COUNT_DATE` | data atual | Sobrescreve a data operacional; útil em testes e simulações. |

Exemplo de `.env`:

```env
DEBUG=false
HOST=0.0.0.0
PORT=5000
DB_URI=sqlite:///instance/contagem.db
```

> **Privacidade e segredos:** o projeto não exige chaves de API nem credenciais. Não versione arquivos `.env` reais com dados sensíveis.

## 9. Banco de dados

- Banco padrão: SQLite em `instance/contagem.db`.
- Ao iniciar, `create_app()` executa `db.create_all()`, migrações **aditivas** (`_migrate_schema`) e instala triggers de imutabilidade.
- As migrações preservam bancos existentes, adicionando colunas como `grams`, `consolidated`, campos de pedidos/entradas e snapshots de consumo em `closing_item`.
- **Nunca apague ou reinicialize o banco de produção.** Para experimentos, use `DB_URI` apontando para um arquivo temporário.
- Triggers SQLite impedem `UPDATE`/`DELETE` em fechamentos e itens já fechados e bloqueiam exclusão/edição de movimentações de estoque, permitindo apenas o vínculo inicial da entrada com o ciclo.
- Datas operacionais seguem `current_count_date()`, com virada configurável em Configurações (`Horário de virada`). Sem virada, vale a data corrente.

Exemplo de uso com banco isolado:

```bash
DB_URI=sqlite:////tmp/dominos-teste.db PORT=5055 python app.py
```

## 10. Execução

```bash
source venv/bin/activate
python app.py
```

Acesse `http://localhost:5000`.

Para executar com o interpretador explícito:

```bash
HOST=127.0.0.1 PORT=5055 venv/bin/python app.py
```

Fluxo operacional recomendado:

1. Abra a contagem em **Contagem**.
2. Registre as **Entradas** de estoque recebidas.
3. Informe os **pedidos** do dia (opcional; sem pedidos, aplica-se o percentual padrão).
4. Lance as quantidades contadas; acompanhe os alertas.
5. Clique em **Finalizar** e confirme o fechamento.
6. Consulte **Dashboard**, **Histórico** e **Relatórios**.

## 11. WebSocket e tempo real

- Flask-SocketIO é inicializado em `utils/socket.py`; eventos são emitidos por `utils/realtime.emit_state`.
- Após cada mutação persistida (abertura/encerramento de ciclo, atualização de contagem, entrada de estoque, pedidos), o backend emite `state:changed` com escopos (`count`, `calc`, `history`, `reports`, `stock`, `dashboard`).
- As telas escutam apenas os escopos relevantes e recarregam os dados via API; não há sobrescrita silenciosa de campos em edição.
- Em queda de conexão, o cliente sinaliza estado offline e bloqueia ações críticas; ao reconectar, os escopos são atualizados.
- Eventos só são emitidos após commit bem-sucedido; nenhuma mutação inválida dispara atualização.

## 12. PWA e uso offline

- `static/manifest.json` define nome, tema, ícones e modo `standalone`.
- `static/sw.js` (`dominos-static-v3`) faz cache de assets estáticos e da página offline; respostas de API e dados de contagem nunca são servidos do cache.
- O service worker é servido em `/sw.js` com escopo raiz.
- A página `/offline` é exibida quando a navegação falha sem rede.
- Ícones e favicon estão em `static/img/` com a identidade oficial Domino's.

## 13. Regras de contagem

- **Unidades:** `KG` e `UN`.
- **Frequências:** `daily` aparece todos os dias; `weekly` aparece exclusivamente aos domingos e não interfere no fechamento diário dos demais dias. No fechamento semanal de domingo, produtos diários e semanais são contabilizados juntos.
- **Campos do produto:** `name`, `quantity` (volátil), `od_quantity` (dia anterior), `unit`, `repeat`, `category` (opcional) e `consumption_per_order` (opcional, na unidade do produto).
- **Gramagem:** campo `grams` sem limite fixo; em `KG`, a consolidação soma `grams / 1000` com `Decimal` e `ROUND_HALF_UP`. Em `UN`, gramagem não altera a quantidade consolidada.
- **Tolerância por unidade:** `waste_pct`, `surplus_pct` e `min_diff`. O padrão é KG: desperdício > 20%, sobra > 15%, diferença mínima 0,5; UN: desperdício > 20%, sobra > 10%, diferença mínima 1. Todos configuráveis em **Configurações**.
- **Classificação:** comparação entre a quantidade consolidada e a disponibilidade do ciclo (anterior + entradas), respeitando unidade e tolerância. `waste` = vermelho, `surplus` = laranja, `normal`/`first`/`pending` = neutro.
- **Validação:** toda regra é reaplicada no backend; o frontend apenas antecipa o feedback.

## 14. Fechamento diário e semanal

- O botão **Finalizar** exige modal de confirmação informando que a contagem será encerrada, registrada no histórico e não poderá mais ser editada.
- É obrigatório preencher todos os produtos elegíveis do ciclo.
- O fechamento ocorre em transação SQLite com lock de transição `open -> closed`; tentativas concorrentes resultam em apenas um sucesso e os demais recebem `409`.
- É criado um snapshot completo em `closing` e `closing_item` (nome, unidade, repetição, anterior, atual, gramagem, consolidado, diferença/percentual, classificação, entradas, disponibilidade, pedidos, referência de consumo, esperado, real, fonte, desvios, sobra/desperdício estimados).
- Fechamentos finalizados são imutáveis: triggers bloqueiam alterações e exclusões; correções posteriores são registradas como novo evento (`Correction`), sem modificar o snapshot original.
- Não é possível finalizar o mesmo ciclo duas vezes nem reabrir um fechamento encerrado.
- Após o fechamento, o `od_quantity` de cada produto recebe o consolidado do ciclo e `quantity`/`grams` são limpos, preparando o próximo ciclo.
- Existe no máximo um ciclo aberto e, no máximo, um fechamento semanal por domingo.

## 15. Movimentações de estoque

- Cada entrada é um registro individual com `id`, produto, nome do produto, quantidade na unidade base, unidade base, quantidade e unidade digitadas (`KG`, `GR` ou `UN`), observação, ator (`operacao-local` como placeholder, sem autenticação fictícia), data/hora de ocorrência, data operacional e vínculo com o ciclo aberto.
- Produtos em `KG` aceitam entradas em `KG` ou `GR`; `GR` é convertido para `KG` dividindo por 1000 e arredondando em 3 casas. Produtos em `UN` aceitam apenas `UN`.
- Múltiplas entradas por produto/dia são permitidas e somadas na disponibilidade do ciclo (`anterior + entradas`).
- Entradas nunca alteram a quantidade contada atual nem reescrevem fechamentos anteriores.
- Movimentações são imutáveis: não há edição nem exclusão; triggers SQLite bloqueiam alterações e removem o vínculo quando o ciclo é fechado.
- A tela **Entradas** possui filtros por produto e data operacional, histórico paginado e resumo do filtro.

## 16. Análise de consumo e configurações

- **Disponibilidade:** `od_quantity + entradas do ciclo`.
- **Consumo real estimado:** `disponibilidade - quantidade atual consolidada`.
- **Sem pedidos informados:** consumo esperado = `disponibilidade × percentual padrão / 100`. O percentual inicial é **20%** e pode ser alterado em **Configurações** (limite 0 a 1000).
- **Com pedidos informados e referência do produto:** consumo esperado = `pedidos × consumption_per_order`. Nenhum coeficiente é inventado: sem referência cadastrada, a fonte fica `missing_reference` e o esperado permanece vazio.
- **Desvio absoluto:** `real - esperado`; **desvio percentual:** módulo do desvio sobre o esperado.
- **Sobra estimada:** esperado acima do real; **desperdício estimado:** real acima do esperado, ambos com destaque visual coerente.
- Pedidos são armazenados por data operacional (`OrderVolume`) e congelados no fechamento (`closing.orders_quantity`), junto com o percentual padrão vigente (`closing.default_pct`).
- Configurações disponíveis em `/configuracoes`: tolerâncias por unidade, horário de virada, percentual padrão de consumo e tema visual.

## 17. Segurança e integridade

- Todas as entradas são validadas no backend: tipos, faixas, unidades, produtos visíveis no ciclo, quantidades, pedidos inteiros não negativos, referências, observações e datas.
- Consultas usam ORM SQLAlchemy com parâmetros; não há concatenação SQL com entrada do usuário.
- O frontend escapa nomes exibidos com `escapeHtml` antes de inserir HTML dinâmico.
- Não existe autenticação fictícia; o campo `actor` é um marcador local. A aplicação foi desenhada para operação local da loja, sem exposição pública de credenciais.
- Fechamentos e movimentações contam com triggers SQLite e validações de estado no serviço; qualquer tentativa de alterar registro fechado retorna conflito (`409`).
- Concorrência: fechamento e edição usam transações com lock condicional; o teste de fechamento simultâneo garante um único sucesso.
- Respostas de erro são padronizadas em JSON, sem expor stack traces ou detalhes internos em produção.
- Exceções de banco em operações críticas fazem rollback e retornam mensagem amigável.

## 18. Testes e screenshots

### Testes automatizados

```bash
venv/bin/python -m unittest discover -s tests -q
```

Cobertura atual: **36 testes**, incluindo:

- Regras históricas de ciclos, domingo/semanal, tolerância, gramagem, histórico imutável, relatórios, calculadora, PWA e migração de banco legado.
- Entradas de estoque: 135 KG de mussarela na disponibilidade sem sobra falsa, múltiplas entradas, conversão GR, validações, imutabilidade e emissão WebSocket.
- Consumo: 115 pedidos com referência do produto, ausência de pedidos usando 20% configurável, esperado x real, desvios e snapshot congelado.
- Dashboard: totais diários, consolidação semanal, filtros, fechamentos separados e paginação.
- Temas: tema natal persistido, partículas e redução de movimento, assets e páginas.
- Segurança: alteração de fechamento encerrado, valores inválidos, integridade de movimentações e fechamento simultâneo.

### Screenshots reais

As imagens em `docs/screenshots/` foram capturadas da aplicação executando sobre um banco SQLite isolado de demonstração, com dados reais inseridos via API/interface.

| Tela | Arquivo |
| --- | --- |
| Contagem diária | `docs/screenshots/contagem-diaria.png` |
| Calculadora com produto vinculado | `docs/screenshots/calculadora.png` |
| Entradas de estoque | `docs/screenshots/entradas-estoque.png` |
| Dashboard diário | `docs/screenshots/dashboard-diaria.png` |
| Dashboard semanal | `docs/screenshots/dashboard-semanal.png` |
| Histórico | `docs/screenshots/historico.png` |
| Relatórios Pulse | `docs/screenshots/relatorios.png` |
| Configurações e tolerâncias | `docs/screenshots/configuracoes.png` |
| Tema natal | `docs/screenshots/tema-natal.png` |
| Visualização mobile | `docs/screenshots/mobile-contagem.png` |

## 19. Manutenção e evolução

- **Novas regras de negócio:** implementar em serviços (`services/`) e manter rotas finas.
- **Novas tabelas/colunas:** adicionar models e entradas em `MIGRATIONS` usando `ALTER TABLE ... ADD COLUMN`; nunca recriar ou apagar dados existentes.
- **Novos temas sazonais:** registrar o tema em `THEMES` (`static/js/common.js`), adicionar variáveis em `html[data-theme="..."]` no `app.css`, incluir a opção em `templates/settings.html` e, se houver partículas, usar a infraestrutura existente respeitando `prefers-reduced-motion`.
- **Novos escopos em tempo real:** emitir via `emit_state` com escopo próprio e adicionar o listener em `App.live.onScopes`.
- **Novos relatórios:** usar `ReportService` a partir do fechamento, nunca dos campos voláteis do produto.
- **PWA:** ao adicionar assets estáticos relevantes, incluir no `PRECACHE` de `static/sw.js` e atualizar a versão do cache.
- **Testes:** executar a suíte completa antes de qualquer entrega e adicionar casos para novas regras.
- **Banco de produção:** faça backup do arquivo `instance/contagem.db` antes de atualizações; as migrações foram desenhadas para preservar dados existentes.
