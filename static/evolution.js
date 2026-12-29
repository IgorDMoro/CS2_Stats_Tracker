// Aba Evolução: médias das partidas salvas em /api/history.
window.EvolutionView = {
  data: () => ({
    matches: [], steamid: '', loading: true, error: '', map: '', side: 'all',
    selected: {}, from: '', to: '', metric: 'rating',
    insights: null, goals: [], goalMetrics: {},
    newGoal: { metric: 'adr', label: '', target: 75, op: '>=', window: 10 },
    sessions: [], relations: [], review: null, reviewLoading: false,
    coach: null, benchmark: null, goalSuggestions: [],
  }),
  async mounted() {
    try {
      const res = await fetch('/api/history');
      if (!res.ok) throw new Error(res.status);
      const data = await res.json();
      this.steamid = data.steamid;
      this.matches = data.matches;
      this.selectLast(0);
      await Promise.all([
        this.loadInsights(), this.loadGoals(), this.loadSessions(),
        this.loadRelations(), this.loadCoach(), this.loadBenchmark(),
      ]);
    } catch (e) {
      this.error = 'Não foi possível carregar o histórico.';
    }
    this.loading = false;
  },
  computed: {
    points() {
      const metrics = {
        rating: s => s.summary.rating_est,
        adr: s => s.summary.adr,
        kast: s => s.totals && 100 * s.totals.kast / s.totals.rounds,
        hs: s => s.totals && (s.totals.kills ? 100 * s.totals.hs / s.totals.kills : 0),
        kd: s => s.summary.kd,
      };
      // gráfico na ordem cronológica (a lista vem da mais nova para a mais antiga)
      return [...this.chosen].reverse()
        .map(m => ({ label: `${this.date(m).slice(5).split('-').reverse().join('/')} ${m.map.replace('de_', '')}`, value: metrics[this.metric](m.stats[this.side]) }))
        .filter(p => Number.isFinite(p.value));
    },
    maps() { return [...new Set(this.matches.map(m => m.map))].sort(); },
    visible() {
      return this.matches.filter(m => {
        const day = this.date(m);
        return (!this.map || m.map === this.map) && (!this.from || day >= this.from) && (!this.to || day <= this.to);
      });
    },
    chosen() { return this.visible.filter(m => this.selected[m.id] && m.stats[this.side]); },
    // soma os totais antes de dividir, para partidas longas pesarem mais
    cards() {
      const list = this.chosen.map(m => m.stats[this.side]).filter(s => s.totals);
      const sum = k => list.reduce((a, s) => a + (s.totals[k] || 0), 0);
      const rounds = sum('rounds'), kills = sum('kills'), deaths = sum('deaths');
      if (!rounds) return [];
      const div = (a, b, mult = 1, digits = 2) => b ? (a * mult / b).toFixed(digits) : '–';
      const rating = list.reduce((a, s) => a + (s.summary.rating_est || 0) * s.totals.rounds, 0);
      return [
        ['Rating (est.)', div(rating, rounds)],
        ['K / D / A', `${kills} / ${deaths} / ${sum('assists')}`],
        ['K/D', div(kills, deaths)],
        ['ADR', div(sum('damage'), rounds, 1, 1)],
        ['KAST', div(sum('kast'), rounds, 100, 1) + '%'],
        ['HS', div(sum('hs'), kills, 100, 1) + '%'],
        ['Swing (est.)', div(sum('swing_sum'), rounds)],
        ['Aberturas (V / D)', `${sum('open_k')} / ${sum('open_d')}`],
        ['Trade kills', sum('trade_k')],
        ['Clutches', `${sum('clutches')} de ${sum('clutch_attempts')}`],
        ['Rounds', rounds],
      ];
    },
    consistency() {
      const vals = this.points.map(p => p.value);
      if (vals.length < 2) return null;
      const mean = vals.reduce((a, b) => a + b, 0) / vals.length;
      const sorted = [...vals].sort((a, b) => a - b);
      const mid = Math.floor(sorted.length / 2);
      const median = sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
      const variance = vals.reduce((a, b) => a + (b - mean) ** 2, 0) / vals.length;
      const std = Math.sqrt(variance);
      const cv = mean ? (std / Math.abs(mean)) * 100 : 0;
      const label = cv < 15 ? 'Alta' : (cv < 28 ? 'Média' : 'Baixa');
      const recent = vals.slice(-Math.min(5, vals.length));
      const recentAvg = recent.reduce((a, b) => a + b, 0) / recent.length;
      return {
        mean,
        median,
        std,
        min: sorted[0],
        max: sorted[sorted.length - 1],
        label,
        recentAvg,
        recentDelta: recentAvg - mean,
      };
    },
    categories() {
      const acc = {};
      for (const m of this.chosen) {
        const s = m.stats[this.side];
        for (const c of s.categories || []) {
          if (typeof c.score !== 'number') continue;
          const a = acc[c.id] ||= { title: c.title, sum: 0, weight: 0 };
          a.sum += c.score * s.summary.rounds;
          a.weight += s.summary.rounds;
        }
      }
      return Object.values(acc).map(a => ({ title: a.title, score: Math.round(a.sum / a.weight) }));
    },
  },
  watch: {
    points() { this.$nextTick(this.draw); },
  },
  created() { this.resize = () => this.chart?.resize(); window.addEventListener('resize', this.resize); },
  beforeUnmount() { window.removeEventListener('resize', this.resize); this.chart?.dispose(); },
  methods: {
    async loadCoach() {
      try {
        const res = await fetch('/api/coach');
        if (res.ok) this.coach = await res.json();
      } catch (e) { /* silencioso */ }
    },
    async loadBenchmark(profile = 'premier_avg') {
      try {
        const res = await fetch(`/api/benchmark?profile=${encodeURIComponent(profile)}`);
        if (res.ok) this.benchmark = await res.json();
      } catch (e) { /* silencioso */ }
    },
    draw() {
      const el = this.$refs.chart;
      if (!el) return;
      this.chart ||= echarts.init(el);
      const values = this.points.map(p => Number(p.value.toFixed(2)));
      const avg = values.reduce((a, b) => a + b, 0) / (values.length || 1);
      const std = values.length > 1
        ? Math.sqrt(values.reduce((a, b) => a + (b - avg) ** 2, 0) / values.length)
        : 0;
      const styled = values.map(v => {
        if (std > 0 && v >= avg + 1.2 * std) return { value: v, itemStyle: { color: '#34d399' } };
        if (std > 0 && v <= avg - 1.2 * std) return { value: v, itemStyle: { color: '#f87171' } };
        return v;
      });
      this.chart.setOption({
        grid: { left: 50, right: 70, top: 20, bottom: 40 },
        tooltip: { trigger: 'axis' },
        xAxis: { type: 'category', data: this.points.map(p => p.label), axisLabel: { color: '#a19d94' } },
        yAxis: { type: 'value', scale: true, axisLabel: { color: '#a19d94' }, splitLine: { lineStyle: { color: '#34302a' } } },
        series: [{
          type: 'line', data: styled, symbolSize: 8, color: '#d4af37',
          markLine: values.length > 1 ? { symbol: 'none', lineStyle: { color: '#a19d94', type: 'dashed' },
            label: { color: '#a19d94', formatter: 'média\n' + avg.toFixed(2) }, data: [{ yAxis: avg }] } : undefined,
        }],
      }, true);
      this.chart.resize();
    },
    async loadInsights() {
      try {
        const res = await fetch('/api/insights');
        if (res.ok) this.insights = await res.json();
      } catch (_) {}
    },
    async loadGoals() {
      try {
        const res = await fetch('/api/goals');
        if (res.ok) {
          const d = await res.json();
          this.goals = d.goals || [];
          this.goalMetrics = d.metrics || {};
        }
      } catch (_) {}
    },
    async addGoal(preset) {
      const body = preset || { ...this.newGoal, label: this.newGoal.label || this.goalMetrics[this.newGoal.metric] || this.newGoal.metric };
      const res = await fetch('/api/goals', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
      });
      if (res.ok) {
        if (!preset) this.newGoal.label = '';
        await this.loadGoals();
      }
    },
    async removeGoal(id) {
      const res = await fetch(`/api/goals/${id}`, { method: 'DELETE' });
      if (res.ok) await this.loadGoals();
    },
    async loadSessions() {
      try {
        const res = await fetch('/api/sessions');
        if (res.ok) this.sessions = (await res.json()).sessions || [];
      } catch (_) {}
    },
    async loadRelations() {
      try {
        const res = await fetch('/api/players/relations');
        if (res.ok) this.relations = (await res.json()).players || [];
      } catch (_) {}
    },
    async openReview(matchId) {
      this.reviewLoading = true;
      this.review = null;
      try {
        const res = await fetch(`/api/review/${matchId}`);
        if (res.ok) this.review = await res.json();
      } catch (_) {}
      this.reviewLoading = false;
    },
    // n = 0 marca todas as partidas do mapa filtrado
    selectLast(n) {
      const list = n ? this.visible.slice(0, n) : this.visible;
      this.selected = Object.fromEntries(list.map(m => [m.id, true]));
    },
    date(m) { return new Date((m.played_at || m.imported_at) * 1000).toISOString().slice(0, 10); },
    async setDate(m, value) {
      if (!value) return;
      const played_at = new Date(value + 'T12:00:00').getTime() / 1000;
      const res = await fetch(`/api/history/${m.id}`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ played_at }),
      });
      if (!res.ok) { this.error = 'Não foi possível salvar a data.'; return; }
      m.played_at = played_at;
      this.matches.sort((a, b) => (b.played_at || b.imported_at) - (a.played_at || a.imported_at));
    },
  },
  template: `
  <div class="space-y-4">
    <p v-if="loading" class="text-muted">Carregando…</p>
    <p v-if="error" class="text-neg">{{ error }}</p>
    <p v-if="!loading && !matches.length" class="bg-surface border border-border rounded-xl p-6 text-muted">
      {{ steamid ? 'Nenhuma partida salva para o seu SteamID64. Importe uma demo.' : 'Informe seu SteamID64 em Configurações.' }}
    </p>
    <template v-if="matches.length">
      <div class="flex flex-wrap items-center gap-2 text-sm">
        <select v-model="map" @change="selectLast(0)" class="bg-panel border border-border rounded-lg px-3 py-1.5">
          <option value="">Todos os mapas</option>
          <option v-for="m in maps" :key="m" :value="m">{{ m }}</option>
        </select>
        <select v-model="side" class="bg-panel border border-border rounded-lg px-3 py-1.5">
          <option value="all">Os dois lados</option><option value="T">TR</option><option value="CT">CT</option>
        </select>
        <label class="text-muted">De <input type="date" v-model="from" @change="selectLast(0)" class="bg-panel border border-border rounded-lg px-2 py-1"></label>
        <label class="text-muted">Até <input type="date" v-model="to" @change="selectLast(0)" class="bg-panel border border-border rounded-lg px-2 py-1"></label>
        <button v-if="from || to" @click="from = to = ''; selectLast(0)" class="text-primary underline">Limpar período</button>
        <button v-for="n in [0, 5, 10, 20, 50]" :key="n" @click="selectLast(n)" class="bg-panel border border-border rounded-lg px-3 py-1.5">
          {{ n ? 'Últimas ' + n : 'Todas' }}
        </button>
        <span class="text-muted ml-auto">{{ chosen.length }} partida(s) na média</span>
        <a href="/api/export/csv" class="bg-panel border border-border rounded-lg px-2.5 py-1.5 text-xs hover:border-primary">Exportar CSV</a>
        <a href="/api/export/json" class="bg-panel border border-border rounded-lg px-2.5 py-1.5 text-xs hover:border-primary">JSON</a>
        <a href="/api/backup" class="bg-panel border border-border rounded-lg px-2.5 py-1.5 text-xs hover:border-primary">Backup DB</a>
      </div>
      <div class="grid grid-cols-2 md:grid-cols-4 2xl:grid-cols-6 gap-3">
        <div v-for="[label, value] in cards" :key="label" class="bg-surface border border-border rounded-xl p-4">
          <div class="text-xs text-muted">{{ label }}</div><div class="text-2xl font-bold tabular-nums">{{ value }}</div>
        </div>
      </div>
      <div class="bg-surface border border-border rounded-xl p-4">
        <div class="flex justify-between items-center gap-2">
          <h3 class="font-semibold">Evolução por partida</h3>
          <select v-model="metric" class="bg-panel border border-border rounded-lg px-3 py-1.5 text-sm" aria-label="Métrica do gráfico">
            <option value="rating">Rating (est.)</option><option value="adr">ADR</option><option value="kast">KAST %</option>
            <option value="hs">HS %</option><option value="kd">K/D</option>
          </select>
        </div>
        <p v-if="!points.length" class="text-muted text-sm">Marque ao menos uma partida.</p>
        <div v-if="consistency" class="flex flex-wrap gap-4 text-xs text-muted mt-2 mb-1 tabular-nums">
          <span>Mediana: <strong class="text-text">{{ consistency.median.toFixed(2) }}</strong></span>
          <span>Desvio-padrão (σ): <strong class="text-text">{{ consistency.std.toFixed(2) }}</strong></span>
          <span>Faixa: <strong class="text-text">{{ consistency.min.toFixed(2) }} – {{ consistency.max.toFixed(2) }}</strong></span>
          <span>Consistência: <strong class="text-text">{{ consistency.label }}</strong></span>
          <span>Últimas 5 vs média: <strong :class="consistency.recentDelta >= 0 ? 'text-pos' : 'text-neg'">{{ consistency.recentDelta >= 0 ? '+' : '' }}{{ consistency.recentDelta.toFixed(2) }}</strong></span>
          <span>Pontos <span class="text-pos">verdes</span>/<span class="text-neg">vermelhos</span> = fora do padrão (±1,2σ)</span>
        </div>
        <div ref="chart" style="height: 320px; width: 100%"></div>
      </div>
      <div class="grid xl:grid-cols-2 gap-4 items-start">
        <div class="bg-surface border border-border rounded-xl p-4 space-y-3">
          <div class="flex items-center justify-between gap-2">
            <h3 class="font-semibold">Pontos fracos históricos</h3>
            <span v-if="insights" class="text-xs text-muted">{{ insights.matches_analyzed }} partida(s) analisada(s)</span>
          </div>
          <p v-if="insights && !insights.has_enough_data" class="text-sm text-muted">
            Importe ao menos {{ insights.min_matches }} partidas para detectar padrões recorrentes com segurança.
          </p>
          <p v-else-if="insights && !insights.weaknesses.length" class="text-sm text-muted">
            Nenhum ponto fraco recorrente detectado na amostra atual.
          </p>
          <div v-for="w in (insights?.weaknesses || [])" :key="w.id" class="bg-panel border border-border rounded-lg p-3 text-sm space-y-1">
            <div class="flex justify-between gap-2">
              <strong>{{ w.title }}</strong>
              <span class="text-xs text-muted uppercase">{{ w.severity }}</span>
            </div>
            <div class="text-xs text-primary tabular-nums">{{ w.metric }} · amostra: {{ w.sample }}</div>
            <div class="text-xs text-muted">{{ w.recommendation }}</div>
          </div>
          <div v-if="insights?.utility?.replays_scanned" class="pt-2 border-t border-border text-xs text-muted grid grid-cols-2 gap-2 tabular-nums">
            <span>Flashes sem cegar: <strong class="text-text">{{ insights.utility.flashes_empty }}/{{ insights.utility.flashes_thrown }}</strong></span>
            <span>Inimigos / aliados cegados: <strong class="text-text">{{ insights.utility.enemy_blinds }} / {{ insights.utility.team_blinds }}</strong></span>
            <span>HEs sem dano: <strong class="text-text">{{ insights.utility.hes_zero_dmg }}/{{ insights.utility.hes_thrown }}</strong></span>
            <span>Dano médio HE: <strong class="text-text">{{ insights.utility.avg_he_dmg ?? 'N/D' }}</strong></span>
          </div>
        </div>
        <div class="bg-surface border border-border rounded-xl p-4 space-y-3">
          <h3 class="font-semibold">Metas pessoais</h3>
          <form @submit.prevent="addGoal()" class="flex flex-wrap gap-2 text-xs">
            <select v-model="newGoal.metric" class="bg-panel border border-border rounded px-2 py-1">
              <option v-for="(name, key) in goalMetrics" :key="key" :value="key">{{ name }}</option>
            </select>
            <select v-model="newGoal.op" class="bg-panel border border-border rounded px-2 py-1">
              <option value=">=">&ge;</option><option value="<=">&le;</option>
            </select>
            <input type="number" step="0.1" v-model.number="newGoal.target" class="bg-panel border border-border rounded px-2 py-1 w-20" placeholder="Alvo">
            <input type="number" min="1" max="100" v-model.number="newGoal.window" class="bg-panel border border-border rounded px-2 py-1 w-16" title="Últimas N partidas">
            <input type="text" v-model="newGoal.label" class="bg-panel border border-border rounded px-2 py-1 flex-1 min-w-[120px]" placeholder="Descrição (opcional)">
            <button type="submit" class="bg-primary text-black font-semibold rounded px-3 py-1">Adicionar</button>
          </form>
          <div v-if="insights?.suggested_goals?.length" class="flex flex-wrap gap-2 text-xs">
            <span class="text-muted">Sugestões:</span>
            <button v-for="sg in insights.suggested_goals" :key="sg.metric" type="button" @click="addGoal(sg)"
              class="bg-panel border border-border rounded px-2 py-0.5 hover:border-primary">
              + {{ sg.label }} ({{ sg.op }} {{ sg.target }})
            </button>
          </div>
          <p v-if="!goals.length" class="text-sm text-muted">Nenhuma meta cadastrada ainda.</p>
          <div v-for="g in goals" :key="g.id" class="bg-panel border border-border rounded-lg p-3 text-sm space-y-1">
            <div class="flex justify-between items-center gap-2">
              <span><strong>{{ g.label }}</strong> <span class="text-xs text-muted">({{ g.metric_name }} {{ g.op }} {{ g.target }} · últimas {{ g.window }})</span></span>
              <button @click="removeGoal(g.id)" class="text-xs text-neg underline">Remover</button>
            </div>
            <div class="flex justify-between text-xs tabular-nums">
              <span>Atual: <strong>{{ g.current ?? 'N/D' }}</strong> ({{ g.sample_matches }} partida(s))</span>
              <span :class="g.achieved ? 'text-pos' : 'text-muted'">{{ g.achieved ? 'Atingida' : ((g.progress_pct ?? 0) + '%') }}</span>
            </div>
            <div class="h-1.5 bg-surface rounded overflow-hidden">
              <div class="h-1.5 rounded" :class="g.achieved ? 'bg-pos' : 'bg-primary'" :style="{ width: (g.progress_pct || 0) + '%' }"></div>
            </div>
          </div>
        </div>
      </div>
      <div class="grid xl:grid-cols-[1fr_2fr] gap-4 items-start">
        <div class="bg-surface border border-border rounded-xl p-4 space-y-3">
          <h3 class="font-semibold">Categorias (0 a 100)</h3>
          <div v-for="c in categories" :key="c.title">
            <div class="flex justify-between text-sm"><span>{{ c.title }}</span><strong>{{ c.score }}</strong></div>
            <div class="h-2 bg-panel rounded"><div class="h-2 bg-primary rounded" :style="{ width: c.score + '%' }"></div></div>
          </div>
        </div>
        <div class="bg-surface border border-border rounded-xl p-4 overflow-x-auto">
          <table class="w-full text-sm tabular-nums text-left">
            <thead class="text-muted text-xs"><tr><th></th><th>Data</th><th>Mapa</th><th>K / D / A</th><th>ADR</th><th>Rating</th><th>Review</th><th>Arquivo</th></tr></thead>
            <tbody>
              <tr v-for="m in visible" :key="m.id" class="border-t border-border">
                <td class="py-2"><input type="checkbox" v-model="selected[m.id]" :aria-label="'Incluir ' + m.source"></td>
                <td><input type="date" :value="date(m)" @change="setDate(m, $event.target.value)" class="bg-panel rounded px-1"></td>
                <td>{{ m.map }}</td>
                <template v-if="m.stats[side]">
                  <td>{{ m.stats[side].summary.kills }} / {{ m.stats[side].summary.deaths }} / {{ m.stats[side].summary.assists }}</td>
                  <td>{{ Number(m.stats[side].summary.adr).toFixed(1) }}</td>
                  <td>{{ Number(m.stats[side].summary.rating_est).toFixed(2) }}</td>
                </template>
                <td v-else colspan="3" class="text-muted">sem rounds neste lado</td>
                <td><button @click="openReview(m.id)" class="text-xs text-primary underline">Ver</button></td>
                <td class="text-muted truncate max-w-[220px]" :title="m.source">{{ m.source }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
      <div v-if="reviewLoading || review" class="bg-surface border border-primary/50 rounded-xl p-4 space-y-3">
        <div class="flex justify-between items-center">
          <h3 class="font-semibold">Match Review {{ review ? '— ' + review.map : '' }}</h3>
          <button @click="review = null" class="text-xs text-muted underline">Fechar</button>
        </div>
        <p v-if="reviewLoading" class="text-sm text-muted">Gerando análise…</p>
        <template v-else-if="review">
          <div class="grid md:grid-cols-2 gap-3 text-sm tabular-nums">
            <div class="bg-panel border border-border rounded-lg p-3">
              <div class="text-xs text-muted mb-1">T vs CT na partida</div>
              <div class="flex justify-between"><span>TR</span><strong>{{ review.sides.T ? (Number(review.sides.T.rating_est).toFixed(2) + ' rating · ' + Number(review.sides.T.adr).toFixed(1) + ' ADR') : 'N/D' }}</strong></div>
              <div class="flex justify-between"><span>CT</span><strong>{{ review.sides.CT ? (Number(review.sides.CT.rating_est).toFixed(2) + ' rating · ' + Number(review.sides.CT.adr).toFixed(1) + ' ADR') : 'N/D' }}</strong></div>
            </div>
            <div class="bg-panel border border-border rounded-lg p-3">
              <div class="text-xs text-muted mb-1">Vs média histórica ({{ review.baseline_matches }} partida(s))</div>
              <div v-for="d in review.deltas" :key="d.key" class="flex justify-between text-xs">
                <span>{{ d.label }}</span>
                <span :class="d.good ? 'text-pos' : 'text-neg'">{{ d.current }}{{ d.suffix }} ({{ d.delta >= 0 ? '+' : '' }}{{ d.delta }}{{ d.suffix }})</span>
              </div>
            </div>
          </div>
          <div class="grid md:grid-cols-2 gap-3 text-xs">
            <div v-if="review.strengths.length" class="space-y-1">
              <div class="text-pos font-semibold">Pontos fortes</div>
              <div v-for="(s, i) in review.strengths" :key="i">• {{ s }}</div>
            </div>
            <div v-if="review.weaknesses.length" class="space-y-1">
              <div class="text-neg font-semibold">Pontos a revisar</div>
              <div v-for="(w, i) in review.weaknesses" :key="i">• {{ w }}</div>
            </div>
          </div>
        </template>
      </div>
      <div class="grid xl:grid-cols-2 gap-4 items-start">
        <div class="bg-surface border border-border rounded-xl p-4 space-y-2">
          <h3 class="font-semibold">Sessões recentes (intervalo &le; 2h)</h3>
          <p v-if="!sessions.length" class="text-sm text-muted">Nenhuma sessão encontrada.</p>
          <div v-for="(s, i) in sessions.slice(0, 6)" :key="i" class="bg-panel border border-border rounded-lg p-2.5 text-xs flex justify-between items-center tabular-nums">
            <div>
              <strong>{{ s.matches_count }} partida(s)</strong>
              <span class="text-muted"> · {{ s.maps.map(m => m.replace('de_', '')).join(', ') }}</span>
            </div>
            <div class="text-right">
              <span>Rating <strong>{{ s.rating_est ?? 'N/D' }}</strong></span>
              <span v-if="s.trend_rating !== null" :class="s.trend_rating >= 0 ? 'text-pos' : 'text-neg'">
                ({{ s.trend_rating >= 0 ? '+' : '' }}{{ s.trend_rating.toFixed(2) }})
              </span>
            </div>
          </div>
        </div>
        <div class="bg-surface border border-border rounded-xl p-4 space-y-2">
          <h3 class="font-semibold">Jogadores recorrentes</h3>
          <p v-if="!relations.length" class="text-sm text-muted">Nenhum jogador apareceu em 2+ partidas ainda.</p>
          <div v-for="p in relations.slice(0, 8)" :key="p.steamid" class="bg-panel border border-border rounded-lg p-2.5 text-xs flex justify-between items-center tabular-nums">
            <span><strong>{{ p.name }}</strong> <span class="text-muted">({{ p.matches }} partida(s))</span></span>
            <span>Seu rating médio: <strong>{{ p.my_avg_rating ?? 'N/D' }}</strong></span>
          </div>
        </div>
      </div>
    </template>
  </div>`,
};
