// Aba Evolução: médias das partidas salvas em /api/history.
window.EvolutionView = {
  data: () => ({ matches: [], steamid: '', loading: true, error: '', map: '', side: 'all', selected: {}, from: '', to: '', metric: 'rating' }),
  async mounted() {
    try {
      const res = await fetch('/api/history');
      if (!res.ok) throw new Error(res.status);
      const data = await res.json();
      this.steamid = data.steamid;
      this.matches = data.matches;
      this.selectLast(0);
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
    draw() {
      const el = this.$refs.chart;
      if (!el) return;
      this.chart ||= echarts.init(el);
      const values = this.points.map(p => Number(p.value.toFixed(2)));
      const avg = values.reduce((a, b) => a + b, 0) / (values.length || 1);
      this.chart.setOption({
        grid: { left: 50, right: 70, top: 20, bottom: 40 },
        tooltip: { trigger: 'axis' },
        xAxis: { type: 'category', data: this.points.map(p => p.label), axisLabel: { color: '#a19d94' } },
        yAxis: { type: 'value', scale: true, axisLabel: { color: '#a19d94' }, splitLine: { lineStyle: { color: '#34302a' } } },
        series: [{
          type: 'line', data: values, symbolSize: 8, color: '#d4af37',
          markLine: values.length > 1 ? { symbol: 'none', lineStyle: { color: '#a19d94', type: 'dashed' },
            label: { color: '#a19d94', formatter: 'média\n' + avg.toFixed(2) }, data: [{ yAxis: avg }] } : undefined,
        }],
      }, true);
      this.chart.resize();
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
        <button v-for="n in [0, 5, 10, 20]" :key="n" @click="selectLast(n)" class="bg-panel border border-border rounded-lg px-3 py-1.5">
          {{ n ? 'Últimas ' + n : 'Todas' }}
        </button>
        <span class="text-muted ml-auto">{{ chosen.length }} partida(s) na média</span>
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
        <div ref="chart" style="height: 320px; width: 100%"></div>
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
            <thead class="text-muted text-xs"><tr><th></th><th>Data</th><th>Mapa</th><th>K / D / A</th><th>ADR</th><th>Rating</th><th>Arquivo</th></tr></thead>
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
                <td class="text-muted truncate max-w-[220px]" :title="m.source">{{ m.source }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>
  </div>`,
};
