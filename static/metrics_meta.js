/* Metadados e explicações em português para tooltips de métricas */
window.METRICS_META = {
  // Resumo principal
  rating_est: {
    title: "Rating estimado",
    kind: "Estimada",
    what: "Nota geral estimada de impacto do jogador na partida (média esperada ~1.00).",
    calc: "Combinação ponderada de KPR (44%), sobrevivência (20%), KAST (16%), ADR (14%), impacto (6%) e ajuste de Round Swing.",
    interp: "Acima de 1.15 indica ótimo desempenho; abaixo de 0.90 indica impacto reduzido. Não é a fórmula oficial da HLTV."
  },
  rating_t: {
    title: "Rating T (estimado)",
    kind: "Estimada",
    what: "Desempenho estimado atuando no lado Terrorista.",
    calc: "Mesma fórmula do Rating estimado, aplicada apenas aos rounds como T.",
    interp: "Útil para identificar se o jogador rende mais atacando."
  },
  rating_ct: {
    title: "Rating CT (estimado)",
    kind: "Estimada",
    what: "Desempenho estimado atuando no lado Contra-Terrorista.",
    calc: "Mesma fórmula do Rating estimado, aplicada apenas aos rounds como CT.",
    interp: "Útil para identificar se o jogador rende mais defendendo."
  },
  round_swing_est: {
    title: "Round Swing estimado",
    kind: "Estimada",
    what: "Média de contribuição do jogador para a mudança na probabilidade de vitória do round (em pontos percentuais).",
    calc: "Heurística baseada em vivos T/CT, lado, mapa, estado da bomba, tempo restante e economia antes e depois das eliminações.",
    interp: "Valores positivos indicam ações que aumentaram a chance de vitória; negativos indicam perdas de vantagem."
  },
  dpr: {
    title: "DPR (Deaths per Round)",
    kind: "Direta",
    what: "Média de mortes sofridas por round.",
    calc: "Total de mortes ÷ total de rounds jogados.",
    interp: "Quanto menor, melhor. Valores abaixo de 0.65 indicam boa sobrevivência."
  },
  kast_pct: {
    title: "KAST %",
    kind: "Calculada",
    what: "Percentual de rounds com contribuição básica (Kill, Assist, Survived ou Traded).",
    calc: "(Rounds com kill, assistência, sobrevivência ou morte trocada ÷ rounds) × 100.",
    interp: "Acima de 72% indica ótima consistência round a round."
  },
  multi_kill_pct: {
    title: "Multi-kill %",
    kind: "Direta",
    what: "Percentual de rounds em que o jogador eliminou 2 ou mais inimigos.",
    calc: "(Rounds com ≥2 kills ÷ total de rounds) × 100.",
    interp: "Acima de 20% demonstra alta capacidade de abrir ou fechar rounds."
  },
  adr: {
    title: "ADR (Average Damage per Round)",
    kind: "Direta",
    what: "Dano médio causado em inimigos por round (limitado à vida restante do alvo).",
    calc: "Dano total válido ÷ total de rounds jogados.",
    interp: "75–85 é bom; acima de 90 é excelente."
  },
  kpr: {
    title: "KPR (Kills per Round)",
    kind: "Direta",
    what: "Média de eliminações por round.",
    calc: "Total de kills ÷ total de rounds jogados.",
    interp: "Acima de 0.75 indica bom volume de eliminações."
  },
  hs_pct: {
    title: "Headshot %",
    kind: "Direta",
    what: "Percentual de eliminações finalizadas com tiro na cabeça.",
    calc: "(Kills por headshot ÷ total de kills) × 100.",
    interp: "Depende do estilo e arma (AWP costuma ter HS% menor)."
  },
  kd: {
    title: "K/D",
    kind: "Direta",
    what: "Razão entre eliminações e mortes.",
    calc: "Total de kills ÷ total de mortes.",
    interp: "Acima de 1.00 significa mais eliminações do que mortes."
  },

  // Firepower
  kills_per_win: {
    title: "Kills per Round Win",
    kind: "Calculada",
    what: "Média de eliminações nos rounds vencidos pela equipe.",
    calc: "Kills em rounds vencidos ÷ rounds vencidos.",
    interp: "Mostra o quanto você participa efetivamente das vitórias."
  },
  rws: {
    title: "Round Win Shares (RWS)",
    kind: "Estimada",
    what: "Parcela estimada de crédito do jogador nas vitórias da equipe (0–100 por vitória).",
    calc: "Em vitórias: proporção do dano da equipe (ou 70% dano + 30% plant/defuse quando aplicável); 0 em derrotas.",
    interp: "Acima de 12 indica grande impacto nas vitórias."
  },
  perfect_kpr: {
    title: "Perfect Kills per Round",
    kind: "Calculada",
    what: "Eliminações por round em que o inimigo morto não causou dano em você naquele round.",
    calc: "Perfect kills ÷ total de rounds.",
    interp: "Indica vantagem limpa em duelos, posicionamento ou boas flashes/trocas."
  },
  trade_denials_pr: {
    title: "Trade Denials per Round",
    kind: "Calculada",
    what: "Rounds em que o jogador eliminou um inimigo logo após matar um aliado dele, negando a troca.",
    calc: "Trade denials ÷ total de rounds.",
    interp: "Reflete capacidade de segurar avanços e punir tentativas de trade."
  },
  rounds_with_kill_pct: {
    title: "Rounds with a Kill",
    kind: "Direta",
    what: "Percentual de rounds em que o jogador conseguiu pelo menos 1 eliminação.",
    calc: "(Rounds com ≥1 kill ÷ rounds) × 100.",
    interp: "Acima de 50% é um bom índice de presença."
  },
  rounds_with_multi_pct: {
    title: "Rounds with a Multi-Kill",
    kind: "Direta",
    what: "Percentual de rounds em que o jogador conseguiu 2 ou mais eliminações.",
    calc: "(Rounds com ≥2 kills ÷ rounds) × 100.",
    interp: "Mede picos de impacto em rounds."
  },
  net_kills_24: {
    title: "Net Kills per 24 Rounds",
    kind: "Calculada",
    what: "Saldo de eliminações (K - D) projetado para uma partida padrão de 24 rounds.",
    calc: "((Kills - Mortes) ÷ rounds) × 24.",
    interp: "Positivo indica contribuição positiva no saldo de abates."
  },
  net_dmg_pr: {
    title: "Net Damage per Round",
    kind: "Calculada",
    what: "Diferença entre o dano médio causado e o dano médio sofrido por round.",
    calc: "(Dano causado - Dano recebido) ÷ rounds.",
    interp: "Positivo significa que você entrega mais dano do que recebe."
  },

  // Entrying
  tradeable_d_pr: {
    title: "Tradeable Deaths per Round",
    kind: "Calculada",
    what: "Mortes por round em que havia pelo menos um aliado vivo capaz de buscar a troca.",
    calc: "Mortes com aliados vivos ÷ rounds.",
    interp: "Contexto para avaliar se você joga junto ao time."
  },
  deaths_traded_pct: {
    title: "Deaths Traded %",
    kind: "Calculada",
    what: "Percentual de mortes suas que foram vingadas por um aliado dentro da janela de trade.",
    calc: "(Mortes trocadas ÷ total de mortes) × 100.",
    interp: "Acima de 25% indica boa sincronia de entrada com a equipe."
  },
  bait_assists_pr: {
    title: "Bait Assists per Round",
    kind: "Estimada",
    what: "Assistências por round em que você também morreu no mesmo round.",
    calc: "Assistências em rounds com morte ÷ rounds.",
    interp: "Indica dano útil entregue antes de cair para o time finalizar."
  },
  open_d_traded_pct: {
    title: "Opening Deaths Traded %",
    kind: "Calculada",
    what: "Percentual das suas primeiras mortes (opening deaths) que foram trocadas por um aliado.",
    calc: "(Opening deaths trocadas ÷ opening deaths) × 100.",
    interp: "Mostra se o seu sacrifício na entrada virou espaço para o time."
  },

  // Trading
  trade_opps_pr: {
    title: "Trade Opportunities per Round",
    kind: "Calculada",
    what: "Rounds em que você estava vivo após a morte de um aliado e tinha janela para trocar.",
    calc: "Oportunidades de trade ÷ rounds.",
    interp: "Mede sua proximidade das disputas da equipe."
  },
  trade_kills_pct: {
    title: "Trade Kills %",
    kind: "Calculada",
    what: "Percentual das suas eliminações que vingaram um aliado dentro da janela de tempo.",
    calc: "(Trade kills ÷ total de kills) × 100.",
    interp: "Indica o quanto você garante que mortes aliadas sejam punidas."
  },
  bait_kills_pct: {
    title: "Bait Kills %",
    kind: "Estimada",
    what: "Percentual das suas kills sobre inimigos que já haviam eliminado/atingido um aliado antes.",
    calc: "(Bait kills ÷ total de kills) × 100.",
    interp: "Equilibre com Entry/Opening para saber se está apenas esperando."
  },
  assisted_kills_pct: {
    title: "Assisted Kills %",
    kind: "Direta",
    what: "Percentual das suas eliminações que contaram com assistência de um aliado.",
    calc: "(Kills com assistência ÷ total de kills) × 100.",
    interp: "Reflete jogo em equipe (dano combinado ou flashes)."
  },

  // Opening
  open_attempts_pct: {
    title: "Opening Attempts",
    kind: "Calculada",
    what: "Percentual de rounds em que o jogador participou do primeiro duelo (matando ou morrendo).",
    calc: "((Opening kills + Opening deaths) ÷ rounds) × 100.",
    interp: "Acima de 25% caracteriza um jogador agressivo / entry."
  },
  first_duel_rank: {
    title: "First Duel Rank in Team",
    kind: "Calculada",
    what: "Ordem média (1 a 5) em que o jogador entra no seu primeiro duelo dentro da equipe.",
    calc: "Média do ranking temporal do primeiro duelo por round.",
    interp: "Mais próximo de 1 = mais agressivo; mais próximo de 5 = mais recuado/lurker."
  },
  first_duel_time: {
    title: "First Duel Time",
    kind: "Calculada",
    what: "Tempo médio (em segundos após o freeze time) até seu primeiro duelo com eliminação.",
    calc: "Média de tempo até o primeiro kill/morte do jogador.",
    interp: "Valores baixos indicam contato rápido; altos indicam estilo paciente."
  },
  weapon_attacks_pr: {
    title: "Weapon Attacks per Round",
    kind: "Direta",
    what: "Média de disparos de arma registrados por round (excluindo granadas e faca).",
    calc: "Total de disparos ÷ rounds.",
    interp: "Dá noção de atividade de spam, prefires e trocas de tiro."
  },

  // Closing
  time_alive_pr: {
    title: "Time Alive per Round",
    kind: "Calculada",
    what: "Tempo médio que o jogador permanece vivo em cada round.",
    calc: "Soma dos segundos vivos ÷ rounds.",
    interp: "Mais alto em jogadores de suporte, AWP ou âncoras de bomb."
  },
  alive_post_plant_pct: {
    title: "Alive for Post-Plant %",
    kind: "Calculada",
    what: "Percentual de rounds com bomba plantada em que o jogador estava vivo no momento do plant.",
    calc: "(Vivos no plant ÷ rounds com plant) × 100.",
    interp: "Mede presença nas fases decisivas do round."
  },
  last_alive_pct: {
    title: "Last Alive %",
    kind: "Calculada",
    what: "Percentual de rounds em que o jogador ficou como último vivo do time (situação de clutch).",
    calc: "(Rounds como último vivo ÷ rounds) × 100.",
    interp: "Valores muito altos sem vitórias podem indicar excesso de passividade."
  },
  clutches_24: {
    title: "Clutches per 24 Rounds",
    kind: "Calculada",
    what: "Número de clutches (1vX vencidos) projetado para uma partida de 24 rounds.",
    calc: "(Clutches vencidos ÷ rounds) × 24.",
    interp: "Qualquer valor acima de 0.8 indica boa frieza no fechamento."
  },

  // Sniping
  rounds_with_sniper_pct: {
    title: "Rounds with a Sniper",
    kind: "Direta",
    what: "Percentual de rounds em que o jogador iniciou o round (fim do freeze) com uma sniper (AWP, SSG08, SCAR-20, G3SG1).",
    calc: "(Rounds com sniper ÷ rounds) × 100.",
    interp: "N/D quando a demo não fornece snapshots de inventário."
  },
  sniper_kills_pct: {
    title: "Sniper Kills %",
    kind: "Direta",
    what: "Percentual das eliminações realizadas com rifles sniper.",
    calc: "(Kills de sniper ÷ total de kills) × 100.",
    interp: "Identifica o perfil AWPer/Scout do jogador."
  },
  rounds_with_awp_pct: {
    title: "Rounds with an AWP",
    kind: "Direta",
    what: "Percentual de rounds iniciados com AWP equipada.",
    calc: "(Rounds com AWP ÷ rounds) × 100.",
    interp: "N/D quando a demo não fornece inventário inicial."
  },
  awp_kills_pct: {
    title: "AWP Kills %",
    kind: "Direta",
    what: "Percentual das eliminações feitas com AWP.",
    calc: "(Kills de AWP ÷ total de kills) × 100.",
    interp: "Mede a parcela do impacto vinda da AWP."
  },

  // Utility
  smokes_pr: {
    title: "Smokes Thrown per Round",
    kind: "Direta",
    what: "Média de smokes arremessadas por round.",
    calc: "Total de smokes ÷ rounds.",
    interp: "0.5–0.8 por round é uma boa frequência de uso."
  },
  flashes_pr: {
    title: "Flashbangs Thrown per Round",
    kind: "Direta",
    what: "Média de flashbangs arremessadas por round.",
    calc: "Total de flashes ÷ rounds.",
    interp: "0.8–1.4 indica bom suporte de utilitário."
  },
  molotovs_pr: {
    title: "Molotovs Thrown per Round",
    kind: "Direta",
    what: "Média de molotovs ou incendiárias arremessadas por round.",
    calc: "Total de molotovs/incendiárias ÷ rounds.",
    interp: "0.4–0.8 ajuda a negar posições e tempo."
  },
  he_pr: {
    title: "HE Grenades Thrown per Round",
    kind: "Direta",
    what: "Média de granadas HE arremessadas por round.",
    calc: "Total de HE ÷ rounds.",
    interp: "0.3–0.6 é uma boa média competitiva."
  }
};
