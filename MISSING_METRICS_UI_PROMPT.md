# Prompt para Implementação: Expor Métricas e Endpoints Ocultos no Frontend

## Contexto e Objetivo

Você está trabalhando no projeto **CS2 Stats Tracker** (backend FastAPI + Python, frontend Vue 3 + Apache ECharts + Tailwind em `static/`).

Uma revisão completa do código identificou diversas métricas, diagnósticos e endpoints que **já são calculados ou salvos no backend**, mas **ainda não são exibidos na interface** ou estão **escondidos**.

Sua tarefa é implementar a exibição desses dados no frontend, mantendo o design atual (dark mode, paleta gold `#d4af37`, classes `bg-surface`, `bg-panel`, `border-border`, `text-pos`, `text-neg`, `tabular-nums`, tooltips com `METRICS_META` em `static/metrics_meta.js`) e **sem quebrar funcionalidades existentes**.

---

## Diretrizes Gerais

- Não remova ou altere contratos de API existentes sem necessidade.
- Reutilize estilos e padrões já presentes em `static/index.html`, `static/app.js` e `static/evolution.js`.
- Trate valores `null` / `undefined` com `N/D` (não exibir `NaN` ou `undefined`).
- Adicione novos textos em português (pt-BR), alinhados ao restante da UI.
- Após as alterações, valide a sintaxe JS/Python e execute os testes existentes (`pytest`).

---

## Tarefas de Implementação

### 1. Aba **Evolução** (`static/evolution.js`)

1. **Renderizar Coach (`/api/coach`)**
   - `this.coach` já é buscado em `mounted()` (`loadCoach()`), mas não é renderizado.
   - Criar uma seção/card exibindo:
     - `strengths` (título + evidência)
     - `weaknesses` (título, métrica, amostra e recomendação)
     - `recommendations`
     - `map_trends` (tabela/cards por mapa com contagem de partidas e métricas agregadas de `all`, `T` e `CT`)
     - `disclaimer` discreto no rodapé do card.

2. **Renderizar Benchmark (`/api/benchmark`)**
   - `this.benchmark` já é buscado em `mounted()` (`loadBenchmark()`), mas não é renderizado.
   - Criar uma seção/card com seletor de perfil (`available_profiles`: `premier_avg`, `premier_high`, `pro_reference`) que chama `loadBenchmark(profile)`.
   - Exibir tabela comparando `current`, `reference` e `delta` (colorido com `text-pos`/`text-neg`) para `rating_est`, `adr`, `kast`, `kd`, `hs` e `open_death_rate`.
   - Exibir `context`, `source` e `methodology` como nota explicativa.

3. **Integrar `/api/evolution/stats`**
   - Consumir `/api/evolution/stats?window=<5|10|20|50>` na aba Evolução.
   - Exibir `consistency_score`, `recent_5_vs_all` e lista de `outliers` (partidas com z-score ≥ 1.5, com link/botão para abrir o Match Review daquela partida).

4. **Completar dados já carregados de Sessões, Relações, Insights e Match Review**
   - **Sessões (`/api/sessions`)**: além de `rating_est` e `trend_rating`, exibir `adr`, `kast`, `first_rating` e `last_rating`.
   - **Jogadores recorrentes (`/api/players/relations`)**: além de `my_avg_rating`, exibir `my_avg_adr`.
   - **Utilitários em `/api/insights`**: além das contagens brutas, exibir `empty_flash_pct`, `zero_dmg_he_pct` e `grenade_deaths`.
   - **Match Review (`/api/review/{match_id}`)**: no bloco T vs CT (`review.sides`), exibir também `kd`, `kast`, `hs`, `open_k` e `open_d` (além de `rating_est` e `adr`).

---

### 2. Aba **Análise** (`static/index.html` e `static/app.js`)

1. **Conectar o gráfico `renderRoundsChart`**
   - `renderRoundsChart()` já existe em `static/app.js` (com tooltip de `econ_ct`, `econ_t` e `bomb_planted`), mas não há `<div ref="roundsChartEl">` no HTML.
   - Adicionar o container `<div ref="roundsChartEl" class="w-full h-56"></div>` na seção **Linha do tempo por round** em `static/index.html`.
   - Garantir que o gráfico redimensione corretamente ao trocar de aba ou layout (menu topo/lateral).

2. **Completar cards de resumo do jogador (`summaryCards`)**
   - Hoje `kpr`, `dpr`, `trade_kills`, `deaths_traded_pct`, `clutches`, `rounds` e `rounds_won` são calculados em `engine.py` (`summary`), mas não aparecem nos cards principais.
   - Incluir `KPR`, `DPR`, `Trade kills`, `Mortes trocadas %` e `Clutches` (usando `METRICS_META` para tooltip).

3. **Exibir `data_availability` e `data_quality`**
   - Os objetos já vêm no payload da partida (`parser.py` / `app.py`).
   - Adicionar um indicador discreto (badges) no cabeçalho da partida mostrando se a demo contém dados de `kills`, `damages`, `shots`, `bomb`, `economy` e `loadouts`, alertando quando algum estiver indisponível (`false`).

4. **Tornar as 7 categorias avançadas mais visíveis**
   - Hoje todas as 7 categorias (`Firepower`, `Entrying`, `Trading`, `Opening`, `Closing`, `Sniping`, `Utility`) ficam dentro de um `<details>` fechado e cada categoria inicia recolhida (`expandedCats = {}`).
   - Adicionar um botão visível de "Expandir todas / Recolher todas" (já existe `expandAllCategories()` em `app.js`, mas não está conectado no HTML) e/ou remover o `<details>` externo para que os títulos e notas (0–100) das 7 categorias fiquem imediatamente visíveis.

---

### 3. Aba **Revisar / Alertas** (`static/index.html` e `static/app.js`)

1. **Exibir `utility_summary` completo**
   - `/api/alerts` já retorna `utility_summary` (`flashes_thrown`, `flashes_empty`, `enemy_blinds`, `team_blinds`, `blind_duration_s`, `hes_thrown`, `hes_zero_dmg`, `he_enemy_dmg`, `grenade_deaths`).
   - Adicionar um painel compacto ao lado/abaixo de `clutch_summary` exibindo esses indicadores (incluindo tempo total de cegueira, aliados cegados e dano total de HE).

---

### 4. Aba **Partidas** e **Configurações** (`static/index.html` e `static/app.js`)

1. **Integrar `/api/replays/scan` e `/api/replays/analyze-batch`**
   - Na seção **Replays locais do CS2** (aba Partidas):
     - Chamar `/api/replays/scan` para destacar quantas demos novas (ainda não importadas no histórico) existem na pasta.
     - Adicionar botão **"Analisar novas em lote"** que envia os arquivos para `/api/replays/analyze-batch` e exibe o resumo (`succeeded`/`total`).

2. **Integrar `/api/backup/restore`**
   - Na aba **Configurações** (ou junto ao botão de Backup DB na aba Evolução), adicionar upload de arquivo `.db` para restaurar backup via `POST /api/backup/restore`, com confirmação do usuário antes de sobrescrever o banco atual.

---

### 5. Backend (`engine.py`, `parser.py` e `app.py`)

1. **Expor `compute_round_context_metrics`**
   - Em `engine.py`, `compute_round_context_metrics(rounds, steamid)` já calcula `pistol_rounds`, `pistol_win_rate`, `save_rate`, `eco_rounds` e `eco_win_rate`, mas não é chamada em lugar nenhum.
   - Integrá-la no pipeline (ex.: em `parser.py` / `build_profile` ou em um campo `context` do perfil do jogador) e exibir na aba **Análise**.

2. **Enriquecer exportação CSV (`/api/export/csv`)**
   - Incluir no CSV as colunas já salvas em `history_players`: `kast`, `hs`, `open_k`, `open_d`, `trade_k`, `clutches`, `swing_est`.

---

## Tabela Resumo (Referência Rápida)

| Origem | Dados / Endpoint | Destino na UI |
|---|---|---|
| `coach.py` | `GET /api/coach` | Aba Evolução (card Diagnóstico / Coach) |
| `coach.py` | `GET /api/benchmark` | Aba Evolução (card Benchmark com seletor de perfil) |
| `coach.py` | `GET /api/evolution/stats` | Aba Evolução (consistência, outliers, janela) |
| `engine.py` | `compute_round_context_metrics` | Aba Análise (pistol, eco, save rate) |
| `engine.py` | `kpr`, `dpr`, `trade_kills`, `deaths_traded_pct`, `clutches` | Aba Análise (`summaryCards`) |
| `alerts.py` | `utility_summary` | Aba Revisar (painel de resumo de utilitários) |
| `review.py` | `my_avg_adr` (`/api/players/relations`) | Aba Evolução (Jogadores recorrentes) |
| `review.py` | `adr`, `kast`, `first_rating`, `last_rating` (`/api/sessions`) | Aba Evolução (Sessões recentes) |
| `review.py` | `empty_flash_pct`, `zero_dmg_he_pct`, `grenade_deaths` (`/api/insights`) | Aba Evolução (Pontos fracos / utilitários) |
| `review.py` | `kd`, `kast`, `hs`, `open_k`, `open_d` (`/api/review/{id}`) | Aba Evolução (Match Review T vs CT) |
| `app.js` | `renderRoundsChart` (`roundsChartEl`) | Aba Análise (Linha do tempo por round) |
| `parser.py` / `app.py` | `data_availability` e `data_quality` | Aba Análise (badges no cabeçalho da partida) |
| `index.html` / `app.js` | 7 categorias + `expandAllCategories()` | Aba Análise (visível sem `<details>` fechado) |
| `app.py` | `GET /api/replays/scan` + `POST /api/replays/analyze-batch` | Aba Partidas (Replays locais) |
| `app.py` | `POST /api/backup/restore` | Aba Configurações / Evolução |
| `app.py` | `GET /api/export/csv` | Exportação com mais colunas |
