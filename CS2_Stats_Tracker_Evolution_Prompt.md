# Prompt de evolução — CS2 Stats Tracker

> **Status de implementação (atualizado):** As fases 1 a 4 foram implementadas no backend com testes automatizados (`21/21` passando via `pytest`). Consulte a seção **Status Atual** no final deste documento para o mapeamento exato de módulos e endpoints.

## Objetivo

Analise o repositório existente do **CS2 Stats Tracker** e proponha/implemente melhorias que ampliem sua capacidade de analisar o desempenho individual no Counter-Strike 2.

O objetivo principal é transformar o projeto de um tracker de estatísticas em uma ferramenta de inteligência de desempenho: identificar padrões, explicar pontos fortes e fracos e sugerir melhorias com base nos dados reais das demos.

## Instruções obrigatórias

1. Antes de alterar qualquer código, inspecione a arquitetura, os módulos, o banco de dados, a interface e as funcionalidades já implementadas.
2. Reutilize a infraestrutura existente sempre que possível. Evite duplicar métricas, cálculos ou componentes.
3. Não presuma que uma métrica pode ser calculada: verifique quais eventos e dados estão disponíveis nas demos e documente limitações.
4. Preserve a compatibilidade com o histórico existente e evite mudanças destrutivas no banco de dados.
5. Implemente em etapas pequenas, com testes e validações.
6. Não apresente dados estimados como se fossem dados reais. Identifique claramente métricas aproximadas ou indisponíveis.
7. Antes de implementar uma funcionalidade, descreva os módulos que serão afetados e o fluxo dos dados.

## Sugestões de funcionalidades

### 1. Relatório pós-partida (Match Review)

Após processar uma demo, gerar um resumo automático com:
- Principais pontos fortes e fracos da partida.
- Desempenho separado entre Terroristas (T) e Contra-Terroristas (CT).
- Rounds de maior impacto.
- Estatísticas que ficaram acima ou abaixo do padrão histórico do jogador.
- Recomendações práticas de melhoria.

### 2. Evolução e consistência

Criar uma área de evolução do jogador com filtros para as últimas 5, 10, 20 e 50 partidas:
- Evolução de rating, ADR, KAST e K/D.
- Médias, medianas e variação entre partidas.
- Comparação entre desempenho recente e histórico.
- Indicador de consistência e identificação de partidas fora do padrão.

### 3. Identificação de pontos fracos

Detectar padrões recorrentes no histórico, por exemplo:
- Mortes nos primeiros segundos dos rounds.
- Diferenças relevantes entre desempenho de T e CT.
- Baixa participação em trades.
- Baixo impacto em rounds vencidos.
- Dificuldade em situações de vantagem numérica.
- Mortes frequentes em determinadas regiões ou posições.

As conclusões devem considerar uma quantidade mínima de partidas e apresentar a amostra utilizada.

### 4. Estatísticas avançadas

Avaliar a implementação das seguintes métricas, desde que os dados necessários estejam disponíveis:
- Clutch win rate em situações 1vX.
- Entry success rate e desempenho em opening duels.
- Multi-kill impact.
- Flash assists e eficiência das flashbangs.
- Dano de HE e molotov.
- Trade efficiency.
- First death rate.
- Save rate.
- Desempenho em pistol rounds.
- Desempenho em rounds econômicos.

Definir precisamente a fórmula e os critérios de cada métrica. Evitar métricas ambíguas ou contagens que não representem o impacto real.

### 5. Desempenho por mapa e heatmaps

Criar análises específicas por mapa:
- Rating, ADR e K/D por mapa.
- Desempenho separado entre T e CT.
- Estatísticas por bombsite e região.
- Heatmaps de mortes e eliminações.
- Identificação de regiões em que o jogador morre ou consegue eliminações com frequência.

Reutilizar coordenadas e dados espaciais já extraídos das demos, quando disponíveis.

### 6. Revisão de rounds (Round Review)

Evoluir a revisão de replay para permitir:
- Selecionar rounds relevantes a partir de alertas ou estatísticas.
- Abrir o replay diretamente no timestamp do evento.
- Relacionar mortes, eliminações, utilitários e posições dos jogadores.
- Apresentar contexto do round, como vantagem numérica, posição dos aliados e situação econômica, quando esses dados existirem.

Exemplos de situações para revisão:
- Morte isolada ou primeira morte do round.
- Morte com vantagem numérica.
- Flash sem impacto.
- HE sem dano.
- Morte enquanto segurava um utilitário.
- Clutch perdido.

### 7. Análise de utilitários

Criar uma seção de desempenho de granadas com:
- Flashbangs lançadas, inimigos cegados e duração das cegueiras.
- Aliados cegados acidentalmente.
- Dano causado por HE e molotov.
- Eficiência por tipo de utilitário.
- Utilitários utilizados antes da primeira eliminação.
- Rounds sem uso de utilitários.

Sempre distinguir quantidade utilizada de impacto efetivo.

### 8. Análise de jogadores

Usar os dados dos jogadores presentes nas demos para:
- Comparar o desempenho do usuário contra adversários recorrentes.
- Identificar adversários que frequentemente o eliminam.
- Analisar contribuições de companheiros para trades e eliminações.
- Comparar resultados em diferentes composições de equipe.

Evitar conclusões definitivas com amostras pequenas e não classificar jogadores apenas por K/D.

### 9. Metas pessoais (Goals)

Permitir definir metas e acompanhar o progresso automaticamente, como:
- Aumentar ADR médio.
- Manter KAST acima de determinado valor.
- Melhorar o sucesso em opening duels.
- Reduzir mortes nos primeiros segundos.
- Melhorar a eficiência de utilitários.

Também avaliar sugestões automáticas de metas com base nos pontos fracos identificados.

### 10. Player Intelligence / AI Coach

Criar uma camada de análise que consolide o histórico do jogador e produza diagnósticos fundamentados nos dados:
- Perfil de pontos fortes e fracos.
- Tendências por mapa e lado (T/CT).
- Mudanças recentes de desempenho.
- Recomendações de treino e revisão de rounds.
- Explicações que apontem quais partidas, rounds e métricas sustentam cada conclusão.

A IA não deve inventar eventos nem afirmar causalidade sem evidências. Quando não houver dados suficientes, deve informar isso claramente.

### 11. Benchmark competitivo

Avaliar a possibilidade de comparar as métricas do jogador com referências externas confiáveis:
- Comparações por nível de habilidade, mapa e função, quando houver dados comparáveis.
- Exibir a origem dos dados e a metodologia.
- Não misturar diretamente estatísticas de Premier, Competitivo e cenário profissional sem contextualização.

### 12. Análise por sessão

Agrupar partidas em sessões de jogo e:
- Comparar início e fim da sessão.
- Identificar tendências de queda ou melhora.
- Exibir evolução de rating, ADR, KAST e outras métricas relevantes.
- Permitir comparar sessões diferentes.

## Melhorias técnicas e de qualidade

Avaliar e implementar, conforme a arquitetura atual:
- Cache de demos já processadas.
- Importação em lote.
- Detecção confiável de partidas duplicadas.
- Backup e restauração do banco de dados.
- Exportação de dados em CSV e JSON.
- Testes unitários e de integração para parser, cálculos e importação.
- Logs estruturados e tratamento de erros.
- Indicadores de qualidade, completude e disponibilidade dos dados.
- Monitoramento da pasta local de replays para detectar novas demos e iniciar ou oferecer sua importação.

## Diretrizes para integração e importação

Manter os fluxos existentes de importação manual e sincronização de Share Codes. Avaliar o monitoramento da pasta local de replays como alternativa prática para automatizar a entrada de demos.

Não presumir que a API oficial da Steam disponibiliza diretamente arquivos de demo. Qualquer integração adicional deve respeitar as limitações técnicas e os termos aplicáveis.

## Priorização sugerida

Implemente em fases, sem tentar desenvolver tudo simultaneamente:

**Fase 1 — Inteligência de desempenho**
1. Match Review.
2. Evolução e consistência.
3. Identificação de pontos fracos.
4. Metas pessoais.

**Fase 2 — Análise tática**
1. Heatmaps por mapa.
2. Round Review com navegação por timestamp.
3. Estatísticas avançadas.
4. Análise de utilitários.

**Fase 3 — Inteligência competitiva**
1. Player Intelligence / AI Coach.
2. Benchmark competitivo.
3. Análise de adversários e companheiros.
4. Análise por sessão.

**Fase 4 — Automação e robustez**
1. Monitoramento da pasta de replays.
2. Importação em lote.
3. Cache e deduplicação.
4. Backup, exportação, logs e testes.

## Entregáveis esperados da IA

Ao trabalhar neste repositório:

1. Faça um diagnóstico do que já existe e associe cada sugestão às funcionalidades e módulos atuais.
2. Identifique funcionalidades já implementadas, parcialmente implementadas ou ausentes.
3. Para cada melhoria, informe valor, dependências, dados necessários, complexidade e possíveis limitações.
4. Proponha um plano de implementação incremental, priorizado por impacto e esforço.
5. Implemente somente a próxima etapa aprovada ou solicitada; não faça uma reescrita ampla sem necessidade.
6. Ao concluir cada etapa, apresente arquivos alterados, decisões técnicas, testes executados e limitações conhecidas.

**Critério central de sucesso:** cada nova funcionalidade deve transformar dados reais das partidas em informação útil para entender o desempenho e ajudar o jogador a melhorar, sem duplicar o que o projeto já oferece.

---

## Status Atual da Implementação

| Fase / Item | Módulo(s) | Endpoints / Status |
|---|---|---|
| Match Review pós-partida | `review.py` | `GET /api/review/{match_id}` — Implementado |
| Evolução e consistência (5/10/20/50, mediana, desvio, outliers) | `coach.py`, `static/evolution.js` | `GET /api/evolution/stats` — Implementado |
| Identificação de pontos fracos | `review.py` | `GET /api/insights` — Implementado |
| Metas pessoais + sugestões automáticas | `goals.py`, `db.py` | `GET/POST/DELETE /api/goals`, `GET /api/goals/suggestions` — Implementado |
| Desempenho por mapa e heatmaps | `patterns.py` | `GET /api/patterns/meta`, `GET /api/patterns` — Implementado |
| Revisão de rounds e alertas | `alerts.py`, `replay.py` | `GET /api/alerts`, `GET /api/replay/{replay_id}/{index}` — Implementado |
| Player Intelligence / AI Coach | `coach.py` | `GET /api/coach` — Implementado |
| Benchmark competitivo contextualizado | `coach.py` | `GET /api/benchmark` — Implementado |
| Análise de jogadores recorrentes | `review.py` | `GET /api/players/relations` — Implementado |
| Análise por sessão | `review.py` | `GET /api/sessions` — Implementado |
| Batch, cache, deduplicação, exportação, backup/restore e scan de replays | `app.py`, `history.py`, `db.py` | `/api/replays/analyze-batch`, `/api/replays/scan`, `/api/export/csv`, `/api/export/json`, `/api/backup`, `/api/backup/restore` — Implementado |
| Testes automatizados | `test_engine.py`, `test_history.py`, `test_review.py`, `test_coach.py` | 21 testes passando via `pytest` |
