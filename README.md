# CS2 Stats Tracker

Aplicação web local para análise avançada de partidas de **Counter-Strike 2**, inspirada na organização visual da HLTV (tema escuro, resumo do jogador e 7 categorias expansíveis com notas de 0 a 100).

## Funcionalidades

- **Importação manual:** Upload drag-and-drop de `.dem` e `.dem.bz2` (com extração segura e limite de tamanho).
- **Replays locais do CS2:** Leitura direta da pasta `Counter-Strike Global Offensive/game/csgo/replays/` (configurável), com varredura de demos novas (`GET /api/replays/scan`) e importação em lote (`POST /api/replays/analyze-batch`).
- **Integração com a Steam (isolada):**
  - Tela de configurações para `SteamID64`, `Steam Web API Key`, `Game Authentication Code` e `Share code`.
  - Sincronização de share codes via `ICSGOPlayers_730/GetNextMatchSharingCode/v1`.
  - Decodificação local de share codes (`match_id`, `outcome_id`, `token`).
  - Busca opcional de avatares dos jogadores via `ISteamUser/GetPlayerSummaries/v2`.
- **Motor de estatísticas puro (`engine.py`):**
  - Resumo completo: Rating estimado (Geral, T e CT), Round Swing estimado, K/D, KPR, DPR, ADR, KAST%, Multi-kill%, HS%, K/D/A, Opening K/D, Trade kills, Mortes trocadas %, Clutches e métricas contextuais (`pistol_win_rate`, `eco_win_rate`, `save_rate`).
  - 7 categorias visíveis com botão **Expandir todas / Recolher todas**: **Firepower, Entrying, Trading, Opening, Closing, Sniping e Utility**.
  - Indicadores (`data_availability`) no cabeçalho da análise mostrando quais dados (`kills`, `damages`, `shots`, `bomb`, `economy`, `loadouts`) estão presentes na demo.
  - Tooltips informativos em português diferenciando medidas **Diretas**, **Calculadas** e **Estimadas**.
  - Valores ausentes sempre exibidos como `N/D` (nunca zero).
- **Visualizações com Apache ECharts:**
  - Gráfico radar de perfil do jogador.
  - Linha do tempo por round (vencedor, kills, plant, economia).
  - Comparação lado a lado entre dois jogadores.
- **Armazenamento local:** SQLite (`cs2stats.db`) para configurações, cache temporário opcional (com botão de limpar cache), histórico permanente de partidas e metas pessoais. Segredos nunca são expostos no frontend ou nos logs.
- **Inteligência de Desempenho (Fases 1–4):**
  - **Match Review & Insights (`review.py`):** relatório pós-partida, separação T/CT, detecção de pontos fracos, análise por sessão e relações com outros jogadores recorrentes.
  - **Metas Pessoais (`goals.py`):** CRUD de metas persistidas no SQLite + sugestões automáticas (`GET /api/goals/suggestions`).
  - **Padrões & Heatmaps (`patterns.py`):** agregação espacial por mapa a partir dos replays salvos.
  - **Alertas & Replay 2D (`alerts.py`, `replay.py`):** pontos para revisar (morte isolada, 1ª morte, morte em vantagem numérica, flash vazia, HE sem dano, morte com granada na mão) com painel de resumo de utilitários (`utility_summary`: flashes vazias, inimigos/aliados cegados, duração total de cegueira, dano de HE e mortes por granada) e busca por timestamp.
  - **Player Intelligence / Coach (`coach.py`):** aba Evolução com card de diagnóstico explicável (`GET /api/coach`: pontos fortes/fracos, recomendações e tendências por mapa T/CT), estatísticas de evolução com mediana/desvio/consistência/outliers (`GET /api/evolution/stats?window=5|10|20|50`) e benchmark competitivo com seletor de perfil (`GET /api/benchmark`: `premier_avg`, `premier_high`, `pro_reference`).
  - **Operação & Qualidade (`app.py`):** importação em lote (`/api/replays/analyze-batch`), varredura de novos replays (`/api/replays/scan`), exportação JSON (`/api/export/json`) e CSV enriquecido (`/api/export/csv` com `kast`, `hs`, `open_k`, `open_d`, `trade_k`, `clutches`, `swing_est`), backup e restauração do SQLite (`/api/backup`, `/api/backup/restore`).

## Requisitos (Windows 10/11)

- Python 3.12+ (ambiente virtual `.venv`).
- **Não** requer Docker nem Node.js (o frontend Vue 3 + Tailwind CSS + ECharts é servido diretamente pelo FastAPI).

## Instalação e Execução

No PowerShell, dentro da pasta do projeto:

```powershell
# 1. Criar ambiente virtual (caso ainda não exista)
py -3.12 -m venv .venv

# 2. Instalar dependências
.venv\Scripts\pip install -r requirements.txt

# 3. Iniciar o servidor local
.venv\Scripts\python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Abra **http://localhost:8000** no navegador.

## Testes Automatizados

```powershell
.venv\Scripts\python -m pytest -v
```

## Estrutura de Pastas

```text
cs2-stats/
├── app.py                 # Servidor FastAPI e rotas da API
├── config.py              # Configurações, .env e detecção de replays
├── db.py                  # SQLite local (configurações seguras, cache e metas)
├── history.py             # Histórico permanente de partidas (sem duplicação)
├── engine.py              # Motor puro de estatísticas e categorias
├── parser.py              # Única camada que usa Awpy + extração .bz2
├── rating.py              # Rating estimado e Round Swing estimado
├── replay.py              # Replay 2D e extração de posições/eventos
├── alerts.py              # Alertas e pontos para revisar por round
├── patterns.py            # Padrões e heatmaps por mapa
├── review.py              # Match Review, insights, sessões e relações
├── goals.py               # Metas pessoais e sugestões automáticas
├── coach.py               # Player Intelligence, evolução e benchmarks
├── steam_integration.py   # Steam Web API + decodificador de share code
├── static/
│   ├── index.html         # Interface Vue 3 + Tailwind + ECharts
│   ├── app.js             # Lógica do frontend e gráficos
│   ├── evolution.js       # Aba de evolução e histórico
│   └── metrics_meta.js    # Explicações (tooltips) em português
├── test_engine.py         # Testes do motor, parser, steam e API
├── test_history.py        # Testes de deduplicação do histórico
├── test_review.py         # Testes de agregação, insights, metas e sessões
├── test_coach.py          # Testes de evolução, outliers, coach e benchmark
├── FORMULAS.md            # Documentação das fórmulas e limitações
├── requirements.txt       # Dependências Python
├── .env.example           # Exemplo de variáveis de ambiente
└── .gitignore             # Protege credenciais, banco e demos
```

## Configuração da Steam

1. Gere sua Web API Key em: https://steamcommunity.com/dev/apikey
2. Obtenha seu Game Authentication Code em: https://help.steampowered.com/en/wizard/HelpWithGameIssue/?appid=730&issueid=128
3. Copie um share code recente dentro do CS2 (*Assistir → Suas Partidas → Copiar link*).
4. Preencha na aba **Configurações** do app (sua senha da Steam **nunca** é solicitada).

> **Limitação da Steam:** O endpoint oficial `GetNextMatchSharingCode/v1` retorna apenas os próximos *share codes*, sem estatísticas nem URL de download da demo. Para baixar o arquivo `.dem.bz2` automaticamente da Valve seria necessário o Game Coordinator (não oficial). Por isso, para analisar uma partida, baixe o replay pelo CS2 e selecione-o na aba **Replays locais** ou faça upload.

Veja [FORMULAS.md](FORMULAS.md) para detalhes de todos os cálculos e pesos.

## Estilos (Tailwind)

As bibliotecas ficam em `static/vendor/`. Ao usar uma classe Tailwind nova, recompile o CSS (requer Node.js):

```powershell
npx tailwindcss@3.4.19 -c tailwind.config.js -i tailwind.input.css -o static/vendor/tailwind.css --minify
```
