# Metodologia, Fórmulas e Limitações

Este documento detalha como o **CS2 Stats Tracker** calcula seus indicadores, deixando explícito o que é **direto**, **calculado** ou **estimado**.

> **Importante:** O *Rating estimado* e o *Round Swing estimado* são **modelos próprios**, inspirados conceitualmente nos indicadores da HLTV. Eles **não** reproduzem a fórmula proprietária oficial da HLTV.

---

## 1. Regras Gerais de Eventos

- **Identificador de jogador:** `steamid` (evita conflitos quando jogadores trocam de nickname).
- **Rounds válidos:** Rounds de faca (`is_knife_round`) e rounds sem lado vencedor são ignorados.
- **Eliminações válidas:** Eliminações entre aliados (`attacker_side == victim_side`) e suicídios (`attacker_steamid == victim_steamid`) são desconsideradas nos contadores de kills, ADR e opening duels.
- **Janela de trade (`trade_s`):** Configurável na interface (padrão: `5.0 s`). Uma eliminação é *trade kill* quando o jogador elimina alguém que matou um aliado dentro dos últimos `trade_s * tickrate` ticks.
- **Dano válido (ADR):** Dano de vida em inimigos, limitado à vida restante do alvo (`min(dmg_health, health_pre)`).
- **Dados ausentes:** Nunca são substituídos por zero. Quando a demo não disponibiliza os eventos necessários (ex.: `shots` ou inventário inicial), o backend retorna `null` e a interface exibe `N/D`.

---

## 2. Rating Estimado

Normalizado para que uma atuação média competitiva fique próxima de **1.00**:

```
c_kill   = KPR / 0.68
c_surv   = (1 - clamp(DPR, 0, 1.35)) / 0.32
c_kast   = (KAST% / 100) / 0.70
c_adr    = ADR / 72
c_impact = 0.55 * (MultiKill% / 17)
         + 0.25 * (APR / 0.18)
         + 0.20 * clamp(1 + OpeningDiff/R * 4.5 + Clutches/R * 6.0, 0.2, 2.5)

Rating_est = 0.44 * c_kill
           + 0.20 * c_surv
           + 0.16 * c_kast
           + 0.14 * c_adr
           + 0.06 * c_impact
           + 0.015 * RoundSwing_est
```

Resultado limitado ao intervalo `[0.05, 3.00]`.

---

## 3. Round Swing Estimado (Heurística de Probabilidade de Vitória)

Antes e depois de cada eliminação válida entre adversários, estimamos a probabilidade de vitória do round usando uma função logística (`sigmoid`):

```
logit = 1.08 * (vivos_mesmo_lado - vivos_oponente)
      + 0.95 * ((vivos_mesmo_lado / total_vivos) - 0.5)
      + viés_lado_mapa (quando a bomba NÃO está plantada)
      + bônus_plant_e_urgência (quando a bomba ESTÁ plantada)
      + ajuste_econômico (quando round_economy está disponível)
      + pressão_de_tempo_CT (quando sem plant)

P(vitória) = sigmoid(logit)   // limitada a [0.01, 0.99]
```

A variação `delta = (P_depois - P_antes) * 100` (em pontos percentuais) é atribuída:
- **+100% do delta** ao autor da eliminação (ou **+80%** autor e **+20%** assistente quando há assistência válida).
- **-100% do delta** à vítima.

O valor exibido é a média por round jogado.

---

## 4. Notas das 7 Categorias (0 a 100)

Cada métrica dentro da categoria recebe uma nota linear de 0 a 100 conforme faixas de referência competitivas (`score_linear`), e a nota da categoria é a média ponderada das métricas disponíveis (valores `N/D` são ignorados no peso total):

1. **Firepower:** Kills per Round Win (20%), RWS (20%), Perfect Kills/R (10%), Trade Denials/R (10%), Rounds w/ Kill (15%), Multi-Kill (10%), Net Kills/24R (7.5%), Net Damage/R (7.5%).
2. **Entrying:** Tradeable Deaths/R (20%), Deaths Traded % (35%), Bait Assists/R (15%), Opening Deaths Traded % (30%).
3. **Trading:** Trade Opportunities/R (15%), Trade Kills % (45%), Bait Kills % (20%), Assisted Kills % (20%).
4. **Opening:** Opening Attempts (35%), First Duel Rank (30%, invertido), First Duel Time (20%, invertido), Weapon Attacks/R (15%).
5. **Closing:** Time Alive/R (20%), Alive Post-Plant % (25%), Last Alive % (15%), Clutches/24R (40%).
6. **Sniping:** Rounds w/ Sniper (30%), Sniper Kills % (25%), Rounds w/ AWP (25%), AWP Kills % (20%).
7. **Utility:** Smokes/R (30%), Flashes/R (30%), Molotovs/R (25%), HE/R (15%).

---

## 5. Limitações Conhecidas

- A Steam Web API (`ICSGOPlayers_730/GetNextMatchSharingCode/v1`) **não fornece** a URL direta do arquivo `.dem.bz2`. O download automático exige acesso ao Game Coordinator (GC) via ferramentas não oficiais.
- Em demos onde `shots` ou `snapshots` de inventário não estiverem presentes, as métricas dependentes aparecem como `N/D`.
- O modelo de Round Swing não usa coordenadas 3D/ângulos de mira ou histórico completo de utilitários/flashes cegas em cada tick; ele é uma heurística leve e rápida para execução local.
