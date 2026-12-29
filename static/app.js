/* Frontend Vue 3 + Apache ECharts para o CS2 Stats Tracker */
const { createApp } = Vue;

function readSidebarPref() {
  try { return localStorage.getItem('layout') === 'side'; } catch { return false; }
}

createApp({
  components: { 'evolution-view': window.EvolutionView },
  data() {
    return {
      tabs: [
        { id: 'import', label: 'Partidas', needsMatch: false },
        { id: 'analysis', label: 'Análise', needsMatch: true },
        { id: 'compare', label: 'Comparar', needsMatch: true },
        { id: 'evolution', label: 'Evolução', needsMatch: false },
        { id: 'replay', label: 'Replay', needsMatch: false },
        { id: 'patterns', label: 'Padrões', needsMatch: false },
        { id: 'alerts', label: 'Revisar', needsMatch: false },
        { id: 'settings', label: 'Configurações', needsMatch: false },
      ],
      activeTab: 'import',
      sidebar: readSidebarPref(),
      loading: false,
      loadingMessage: '',
      errorMsg: '',
      errorHint: '',
      lastRetryAction: null,
      dragActive: false,

      tradeWindow: 5.0,
      match: null,
      library: [],
      topAlerts: [],
      roundFilter: { result: '', side: '', buy: '', site: '' },
      selectedPlayerIdx: 0,
      sideFilter: 'all',
      sideOptions: [
        { id: 'all', label: 'Ambos' },
        { id: 'T', label: 'T' },
        { id: 'CT', label: 'CT' },
      ],
      categoryFilter: 'all',
      expandedCats: {},
      killsFilterMode: 'player',
      replayTarget: { round: null, t: null, seq: 0 },

      compareIdxA: 0,
      compareIdxB: 1,

      replays: { directory: '', exists: false, files: [] },
      replaysScan: null,
      batchAnalyzing: false,
      batchResult: null,
      restoreStatus: '',
      shareCodeInput: '',
      decodedShare: null,
      steamSyncResult: null,

      settings: {
        steam_id64: '',
        has_steam_api_key: false,
        has_steam_auth_code: false,
        known_share_code: '',
        replays_dir: '',
        trade_window_s: 5.0,
        cache_enabled: true,
        cache_entries: 0,
      },
      settingsForm: {
        steam_id64: '',
        steam_api_key: '',
        steam_auth_code: '',
        known_share_code: '',
        replays_dir: '',
        trade_window_s: 5.0,
        cache_enabled: true,
      },
      settingsFeedback: '',
      settingsFeedbackOk: true,

      activeTooltip: null,
      charts: { radar: null, rounds: null, compare: null },

      // Padrões entre partidas (Fase 3)
      patternsMeta: { total_replays: 0, recommended_player_id: '', maps: [], players: [] },
      patternsFilter: { map: '', side: 'terrorist', player_id: '' },
      patternsLayer: 'heatmap',
      patternsOutcome: 'all',
      patternsFloor: 'all',
      patternsData: null,
      patternsLoading: false,
      patternsError: '',
      patternsRadarInfo: null,
      patternsRadarUpper: null,
      patternsRadarLower: null,

      // Pontos para revisar / Alertas (Fase 4)
      alertsData: null,
      alertsLoading: false,
      alertsError: '',
      alertsPlayerId: '',
      alertsTypeFilter: 'all',
      alertsIsoDist: 750,
    };
  },

  computed: {
    settingsReady() {
      return Boolean(
        this.settings.steam_id64 &&
        this.settings.has_steam_api_key &&
        this.settings.has_steam_auth_code &&
        this.settings.known_share_code
      );
    },
    replayUrl() {
      const id = this.match?.replay_id || 'latest';
      const params = new URLSearchParams({ id });
      if (this.replayTarget?.round) params.set('round', String(this.replayTarget.round));
      if (this.replayTarget?.t !== null && this.replayTarget?.t !== undefined) {
        params.set('t', String(this.replayTarget.t.toFixed(1)));
      }
      if (this.replayTarget?.seq) params.set('_j', String(this.replayTarget.seq));
      return `/replay?${params.toString()}`;
    },
    filteredRoundDeaths() {
      if (!this.match?.rounds?.length) return [];
      const sid = this.selectedPlayer?.steamid;
      const rows = [];
      for (const r of this.match.rounds) {
        for (const k of (r.kills || [])) {
          if (this.killsFilterMode === 'player' && sid && k.victim !== sid && k.attacker !== sid) continue;
          if (this.killsFilterMode === 'deaths' && sid && k.victim !== sid) continue;
          rows.push({
            round_num: r.round_num,
            winner_side: r.winner_side,
            ...k,
            is_player_death: Boolean(sid && k.victim === sid),
          });
        }
      }
      return rows;
    },
    filteredAlertItems() {
      const items = this.alertsData?.items || [];
      if (this.alertsTypeFilter === 'all') return items;
      return items.filter(it => it.type === this.alertsTypeFilter);
    },
    groups() {
      return [
        { label: 'Partidas', tabs: ['import'] },
        { label: 'Partida', tabs: ['analysis', 'compare', 'replay', 'alerts'], needsMatch: true },
        { label: 'Meu desempenho', tabs: ['evolution', 'patterns'] },
        { label: '⚙', tabs: ['settings'] },
      ];
    },
    activeGroup() { return this.groups.find(g => g.tabs.includes(this.activeTab)); },
    subLabels() { return { analysis: 'Resumo', compare: 'Duelos', replay: 'Replay', alerts: 'Revisar', evolution: 'Evolução', patterns: 'Padrões' }; },
    highlights() {
      const list = this.currentCategories.filter(c => c.score !== null).sort((a, b) => b.score - a.score);
      const n = Math.min(3, Math.floor(list.length / 2));
      return [
        { title: 'Pontos fortes', color: 'text-pos', items: list.slice(0, n) },
        { title: 'Pontos a melhorar', color: 'text-neg', items: list.slice(list.length - n).reverse() },
      ];
    },
    buyTypes() {
      return [...new Set((this.match?.rounds || []).map(r => this.roundInfo(r).buy).filter(Boolean))];
    },
    duelCounts() {
      const out = {};
      for (const r of this.match?.rounds || []) {
        for (const k of r.kills || []) {
          const key = `${k.attacker}>${k.victim}`;
          out[key] = (out[key] || 0) + 1;
        }
      }
      return out;
    },
    teams() {
      const list = (this.match?.players || []).map((p, idx) => ({ p, idx }));
      const mine = list.find(x => String(x.p.steamid) === String(this.settings.steam_id64 || '').trim())?.p.team;
      return (mine === 'B' ? ['B', 'A'] : ['A', 'B']).map(id => ({
        id,
        label: mine ? (id === mine ? 'Seu time' : 'Adversário') : `Time ${id}`,
        players: list.filter(x => x.p.team === id),
      }));
    },
    selectedPlayer() {
      if (!this.match || !this.match.players.length) return null;
      return this.match.players[this.selectedPlayerIdx] || this.match.players[0];
    },
    allProfile() {
      return this.selectedPlayer?.profiles?.all || { summary: {}, categories: [] };
    },
    currentProfile() {
      const p = this.selectedPlayer;
      if (!p) return { summary: {}, categories: [] };
      return p.profiles?.[this.sideFilter] || p.profiles?.all || { summary: {}, categories: [] };
    },
    currentSummary() {
      return this.currentProfile.summary || {};
    },
    currentCategories() {
      return this.currentProfile.categories || [];
    },
    filteredCategories() {
      if (this.categoryFilter === 'all') return this.currentCategories;
      return this.currentCategories.filter(c => c.id === this.categoryFilter);
    },
    allCategoriesExpanded() {
      return this.currentCategories.length > 0 && this.currentCategories.every(c => this.expandedCats[c.id]);
    },
    currentSideLabel() {
      return this.sideFilter === 'all' ? 'Ambos os lados' : `Lado ${this.sideFilter}`;
    },
    summaryCards() {
      const s = this.currentSummary;
      const lin = (val, lo, hi, inv = false) => {
        if (val === null || val === undefined) return null;
        let r = (val - lo) / (hi - lo);
        if (inv) r = 1 - r;
        return Math.round(Math.max(0, Math.min(1, r)) * 100);
      };
      return [
        { key: 'kast', metaKey: 'kast_pct', label: 'KAST', display: this.fmt(s.kast_pct, '%'), bar: lin(s.kast_pct, 45, 88) },
        { key: 'mk', metaKey: 'multi_kill_pct', label: 'Multi-kill', display: this.fmt(s.multi_kill_pct, '%'), bar: lin(s.multi_kill_pct, 5, 35) },
        { key: 'adr', metaKey: 'adr', label: 'ADR', display: this.fmt(s.adr), bar: lin(s.adr, 40, 110) },
        { key: 'kda', metaKey: null, label: 'K / D / A', display: `${s.kills ?? 'N/D'} / ${s.deaths ?? 'N/D'} / ${s.assists ?? 'N/D'}`, bar: lin(s.kd, 0.5, 1.6) },
        { key: 'hs', metaKey: 'hs_pct', label: 'Headshot %', display: this.fmt(s.hs_pct, '%'), bar: lin(s.hs_pct, 15, 70) },
        { key: 'kpr', metaKey: 'kpr', label: 'KPR', display: this.fmt(s.kpr), bar: lin(s.kpr, 0.35, 1.1) },
        { key: 'dpr', metaKey: 'dpr', label: 'DPR', display: this.fmt(s.dpr), bar: lin(s.dpr, 0.4, 1.0, true) },
        { key: 'trade_k', metaKey: 'trade_kills_pct', label: 'Trade kills', display: s.trade_kills ?? 'N/D', bar: null },
        { key: 'd_traded', metaKey: 'deaths_traded_pct', label: 'Mortes trocadas %', display: this.fmt(s.deaths_traded_pct, '%'), bar: lin(s.deaths_traded_pct, 0, 50) },
        { key: 'clutches', metaKey: 'clutches_24', label: 'Clutches', display: s.clutches ?? 'N/D', bar: null },
      ];
    },
    playerA() {
      return this.match?.players[this.compareIdxA] || { name: '—', profiles: { all: { summary: {}, categories: [] } } };
    },
    playerB() {
      return this.match?.players[this.compareIdxB] || { name: '—', profiles: { all: { summary: {}, categories: [] } } };
    },
    comparisonRows() {
      const a = this.playerA.profiles.all.summary || {};
      const b = this.playerB.profiles.all.summary || {};
      return [
        { label: 'Rating est.*', a: this.fmt(a.rating_est), b: this.fmt(b.rating_est) },
        { label: 'Round Swing est.*', a: this.fmtSigned(a.round_swing_est, '%'), b: this.fmtSigned(b.round_swing_est, '%') },
        { label: 'K / D / A', a: `${a.kills ?? 'N/D'}/${a.deaths ?? 'N/D'}/${a.assists ?? 'N/D'}`, b: `${b.kills ?? 'N/D'}/${b.deaths ?? 'N/D'}/${b.assists ?? 'N/D'}` },
        { label: 'K/D', a: this.fmt(a.kd), b: this.fmt(b.kd) },
        { label: 'ADR', a: this.fmt(a.adr), b: this.fmt(b.adr) },
        { label: 'KAST %', a: this.fmt(a.kast_pct, '%'), b: this.fmt(b.kast_pct, '%') },
        { label: 'KPR', a: this.fmt(a.kpr), b: this.fmt(b.kpr) },
        { label: 'DPR', a: this.fmt(a.dpr), b: this.fmt(b.dpr) },
        { label: 'Multi-kill %', a: this.fmt(a.multi_kill_pct, '%'), b: this.fmt(b.multi_kill_pct, '%') },
        { label: 'HS %', a: this.fmt(a.hs_pct, '%'), b: this.fmt(b.hs_pct, '%') },
        { label: 'Opening K / D', a: `${a.opening_kills ?? 0} / ${a.opening_deaths ?? 0}`, b: `${b.opening_kills ?? 0} / ${b.opening_deaths ?? 0}` },
        { label: 'Clutches', a: this.fmt(a.clutches), b: this.fmt(b.clutches) },
      ];
    },
  },

  watch: {
    // #app é o contêiner do Vue e não aceita :class no HTML
    sidebar: {
      immediate: true,
      handler(on) { document.getElementById('app').classList.toggle('layout-side', on); },
    },
    selectedPlayer() { this.loadTopAlerts(); },
    activeTab(val) {
      this.$nextTick(() => {
        if (val === 'analysis') {
          this.renderRadar();
          this.renderRoundsChart();
        } else if (val === 'compare') {
          this.renderCompareChart();
        } else if (val === 'patterns') {
          this.loadPatternsMeta();
        } else if (val === 'alerts') {
          this.loadAlerts();
        }
        // Cobre troca de layout feita enquanto o gráfico estava oculto
        this.$nextTick(() => Object.values(this.charts).forEach(c => c && c.resize()));
      });
    },
    selectedPlayerIdx() {
      if (!this.selectedPlayerHasSide(this.sideFilter)) this.sideFilter = 'all';
      this.$nextTick(() => this.renderRadar());
    },
    sideFilter() {
      this.$nextTick(() => this.renderRadar());
    },
    compareIdxA() { this.$nextTick(() => this.renderCompareChart()); },
    compareIdxB() { this.$nextTick(() => this.renderCompareChart()); },
  },

  mounted() {
    this.loadLibrary();
    this.loadSettings();
    this.loadReplays();
    window.addEventListener('resize', () => {
      Object.values(this.charts).forEach(c => c && c.resize());
    });
  },

  methods: {
    toggleSidebar() {
      const apply = async () => {
        this.sidebar = !this.sidebar;
        try { localStorage.setItem('layout', this.sidebar ? 'side' : 'top'); } catch {}
        await this.$nextTick();
        // Os gráficos precisam recalcular a largura disponível
        window.dispatchEvent(new Event('resize'));
      };
      // Navegadores sem View Transitions trocam direto
      if (!document.startViewTransition || matchMedia('(prefers-reduced-motion: reduce)').matches) return apply();
      const root = document.documentElement;
      root.classList.add('moving-menu');
      document.startViewTransition(apply).finished.finally(() => root.classList.remove('moving-menu'));
    },
    fmt(val, suffix = '') {
      if (val === null || val === undefined || Number.isNaN(val)) return 'N/D';
      return `${val}${suffix}`;
    },
    fmtSigned(val, suffix = '') {
      if (val === null || val === undefined || Number.isNaN(val)) return 'N/D';
      return `${val > 0 ? '+' : ''}${val}${suffix}`;
    },
    ratingClass(r) {
      if (r === null || r === undefined) return 'text-muted';
      if (r >= 1.15) return 'text-pos';
      if (r < 0.90) return 'text-neg';
      return 'text-white';
    },
    swingClass(s) {
      if (s === null || s === undefined) return 'text-muted';
      if (s > 0.5) return 'text-pos';
      if (s < -0.5) return 'text-neg';
      return 'text-slate-200';
    },
    barColor(score) {
      if (score === null || score === undefined) return 'bg-slate-600';
      if (score >= 65) return 'bg-pos';
      if (score < 35) return 'bg-neg';
      return 'bg-primary';
    },
    scoreTextClass(score) {
      if (score === null || score === undefined) return 'text-muted';
      if (score >= 65) return 'text-pos';
      if (score < 35) return 'text-neg';
      return 'text-primary';
    },
    getProfile(player) {
      return player?.profiles?.[this.sideFilter] || player?.profiles?.all || { summary: {}, categories: [] };
    },
    selectedPlayerHasSide(side) {
      if (side === 'all') return true;
      return Boolean(this.selectedPlayer?.profiles?.[side]);
    },
    selectPlayer(idx) {
      this.selectedPlayerIdx = idx;
    },
    openReplayAt(roundNum, timeS) {
      const seek = Math.max(0, Number(timeS || 0) - 2);
      this.replayTarget = {
        round: roundNum,
        t: seek,
        seq: (this.replayTarget?.seq || 0) + 1,
      };
      this.activeTab = 'replay';
    },
    async loadAlerts() {
      this.alertsLoading = true;
      this.alertsError = '';
      try {
        const rid = this.match?.replay_id || 'latest';
        const qs = new URLSearchParams({
          replay_id: rid,
          player_id: this.alertsPlayerId || '',
          iso_dist: String(this.alertsIsoDist || 750),
        });
        const res = await fetch(`/api/alerts?${qs.toString()}`);
        if (!res.ok) {
          let msg = 'Falha ao carregar pontos para revisar.';
          try { msg = (await res.json()).detail || msg; } catch (_) {}
          throw new Error(msg);
        }
        const data = await res.json();
        this.alertsData = data;
        if (!this.alertsPlayerId && data.selected_player_id) {
          this.alertsPlayerId = data.selected_player_id;
        }
      } catch (e) {
        this.alertsError = e.message || 'Erro ao carregar pontos para revisar.';
      } finally {
        this.alertsLoading = false;
      }
    },
    alertBadgeClass(type) {
      if (type === 'isolated_death') return 'bg-amber-500/15 text-amber-300 border-amber-500/30';
      if (type === 'grenade_death') return 'bg-neg/15 text-neg border-neg/30';
      if (type === 'empty_flash') return 'bg-yellow-500/15 text-yellow-200 border-yellow-500/30';
      if (type === 'zero_dmg_he') return 'bg-orange-500/15 text-orange-300 border-orange-500/30';
      return 'bg-panel text-slate-300 border-border';
    },
    async loadPatternsMeta() {
      this.patternsError = '';
      try {
        const res = await fetch('/api/patterns/meta');
        if (!res.ok) throw new Error('Falha ao ler metadados de replays.');
        const meta = await res.json();
        this.patternsMeta = meta;
        if (!meta.players.some(p => p.id === this.patternsFilter.player_id)) {
          this.patternsFilter.player_id = meta.recommended_player_id || '';
        }
        this.fixPatternsMap();
        if (this.patternsFilter.map && this.patternsFilter.player_id) {
          await this.loadPatternsData();
        }
      } catch (e) {
        this.patternsError = e.message || 'Erro ao carregar metadados.';
      }
    },
    fixPatternsMap() {
      const maps = Object.keys(this.patternsMeta.players.find(p => p.id === this.patternsFilter.player_id)?.maps || {});
      if (!maps.includes(this.patternsFilter.map)) this.patternsFilter.map = maps[0] || '';
    },
    async loadPatternsData() {
      const { map, side, player_id } = this.patternsFilter;
      if (!map || !player_id) return;
      this.patternsLoading = true;
      this.patternsError = '';
      try {
        const qs = new URLSearchParams({ map, side, player_id }).toString();
        const res = await fetch(`/api/patterns?${qs}`);
        if (!res.ok) {
          let msg = 'Falha ao carregar padrões.';
          try { msg = (await res.json()).detail || msg; } catch (_) {}
          throw new Error(msg);
        }
        this.patternsData = await res.json();
        await this.ensurePatternsRadar(map);
        this.$nextTick(() => this.drawPatternsCanvas());
      } catch (e) {
        this.patternsError = e.message || 'Erro ao carregar padrões.';
      } finally {
        this.patternsLoading = false;
      }
    },
    async ensurePatternsRadar(mapName) {
      if (this.patternsRadarInfo?._map === mapName && this.patternsRadarUpper) return;
      const infoRes = await fetch(`/api/radar/${encodeURIComponent(mapName)}.json`);
      if (!infoRes.ok) {
        this.patternsRadarInfo = null;
        return;
      }
      const info = await infoRes.json();
      info._map = mapName;
      const upper = new Image();
      upper.src = `/api/radar/${encodeURIComponent(mapName)}.png`;
      await upper.decode();
      let lower = null;
      if (info.has_lower) {
        const li = new Image();
        li.src = `/api/radar/${encodeURIComponent(mapName)}_lower.png`;
        try {
          await li.decode();
          lower = li;
        } catch (_) {
          info.has_lower = false;
        }
      }
      this.patternsRadarInfo = info;
      this.patternsRadarUpper = upper;
      this.patternsRadarLower = lower;
      this.patternsFloor = 'all';
    },
    drawPatternsCanvas() {
      const canvas = this.$refs.patternsCanvasEl;
      const info = this.patternsRadarInfo;
      const data = this.patternsData;
      if (!canvas || !info || !data || !this.patternsRadarUpper) return;

      const ctx = canvas.getContext('2d');
      const W = 1024;
      const img = (this.patternsFloor === 'lower' && info.has_lower && this.patternsRadarLower)
        ? this.patternsRadarLower
        : this.patternsRadarUpper;
      ctx.clearRect(0, 0, W, W);
      ctx.drawImage(img, 0, 0, W, W);

      const toPx = (x, y) => [(x - info.pos_x) / info.scale, (info.pos_y - y) / info.scale];
      const floorOk = z => {
        if (this.patternsFloor === 'all' || !info.has_lower || info.lower_max_z === null) return true;
        const isLow = z <= info.lower_max_z;
        return this.patternsFloor === 'lower' ? isLow : !isLow;
      };
      const outcomeOk = won => {
        if (this.patternsOutcome === 'won') return won;
        if (this.patternsOutcome === 'lost') return !won;
        return true;
      };

      const layer = this.patternsLayer;

      if (layer === 'heatmap') {
        const pts = [];
        if (this.patternsOutcome === 'all' || this.patternsOutcome === 'won') {
          for (const p of (data.heatmap?.won || [])) if (floorOk(p[2])) pts.push(p);
        }
        if (this.patternsOutcome === 'all' || this.patternsOutcome === 'lost') {
          for (const p of (data.heatmap?.lost || [])) if (floorOk(p[2])) pts.push(p);
        }
        ctx.save();
        ctx.globalCompositeOperation = 'lighter';
        for (const p of pts) {
          const [x, y] = toPx(p[0], p[1]);
          const grad = ctx.createRadialGradient(x, y, 0, x, y, 22);
          grad.addColorStop(0, 'rgba(239, 68, 68, 0.10)');
          grad.addColorStop(0.5, 'rgba(245, 158, 11, 0.04)');
          grad.addColorStop(1, 'rgba(212, 175, 55, 0)');
          ctx.fillStyle = grad;
          ctx.beginPath();
          ctx.arc(x, y, 22, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.restore();
      } else if (layer === 'paths') {
        for (const tr of (data.paths || [])) {
          if (!outcomeOk(tr.won)) continue;
          ctx.save();
          ctx.beginPath();
          let started = false;
          for (const pt of (tr.points || [])) {
            if (!floorOk(pt[2])) { started = false; continue; }
            const [x, y] = toPx(pt[0], pt[1]);
            if (!started) { ctx.moveTo(x, y); started = true; }
            else ctx.lineTo(x, y);
          }
          ctx.strokeStyle = tr.won ? 'rgba(34, 197, 94, 0.55)' : 'rgba(239, 68, 68, 0.55)';
          ctx.lineWidth = 2.5;
          ctx.stroke();
          ctx.restore();
        }
      } else if (layer === 'deaths') {
        for (const d of (data.deaths || [])) {
          if (!outcomeOk(d.won) || !floorOk(d.z)) continue;
          const [x, y] = toPx(d.x, d.y);
          ctx.save();
          ctx.strokeStyle = d.won ? '#22c55e' : '#ef4444';
          ctx.lineWidth = 3.5;
          ctx.beginPath();
          ctx.moveTo(x - 9, y - 9); ctx.lineTo(x + 9, y + 9);
          ctx.moveTo(x + 9, y - 9); ctx.lineTo(x - 9, y + 9);
          ctx.stroke();
          ctx.restore();
        }
      } else if (layer.startsWith('cp_')) {
        const ck = layer.slice(3);
        const pts = data.checkpoints?.[ck] || [];
        for (const p of pts) {
          if (!outcomeOk(p.won) || !floorOk(p.z)) continue;
          const [x, y] = toPx(p.x, p.y);
          ctx.save();
          ctx.fillStyle = p.won ? 'rgba(34, 197, 94, 0.85)' : 'rgba(239, 68, 68, 0.85)';
          ctx.strokeStyle = '#0b0b0d';
          ctx.lineWidth = 2;
          ctx.beginPath();
          ctx.arc(x, y, 10, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
          ctx.restore();
        }
      }
    },
    toggleCategory(id) {
      this.expandedCats[id] = !this.expandedCats[id];
    },
    expandAllCategories() {
      const target = !this.allCategoriesExpanded;
      this.currentCategories.forEach(c => {
        this.expandedCats[c.id] = target;
      });
    },
    openTooltip(key) {
      const meta = window.METRICS_META?.[key];
      if (!meta) return;
      this.activeTooltip = meta;
    },
    clearError() {
      this.errorMsg = '';
      this.errorHint = '';
      this.lastRetryAction = null;
    },
    showError(err, retryFn = null) {
      if (typeof err === 'string') {
        this.errorMsg = err;
        this.errorHint = '';
      } else if (err?.detail && typeof err.detail === 'object') {
        this.errorMsg = err.detail.message || 'Erro desconhecido.';
        this.errorHint = err.detail.hint || '';
      } else {
        this.errorMsg = err?.detail || err?.message || 'Erro inesperado.';
        this.errorHint = '';
      }
      this.lastRetryAction = retryFn;
    },

    async loadSettings() {
      try {
        const res = await fetch('/api/settings');
        if (!res.ok) return;
        const data = await res.json();
        this.settings = data;
        this.tradeWindow = data.trade_window_s || 5.0;
        this.settingsForm = {
          steam_id64: data.steam_id64 || '',
          steam_api_key: '',
          steam_auth_code: '',
          known_share_code: data.known_share_code || '',
          replays_dir: data.replays_dir || '',
          trade_window_s: data.trade_window_s || 5.0,
          cache_enabled: Boolean(data.cache_enabled),
        };
      } catch (_) {}
    },
    async saveSettings() {
      this.settingsFeedback = '';
      try {
        const res = await fetch('/api/settings', {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(this.settingsForm),
        });
        const data = await res.json();
        if (!res.ok) throw data;
        this.settings = data;
        this.tradeWindow = data.trade_window_s || 5.0;
        this.settingsForm.steam_api_key = '';
        this.settingsForm.steam_auth_code = '';
        this.settingsFeedbackOk = true;
        this.settingsFeedback = 'Configurações salvas localmente!';
        this.loadReplays();
      } catch (e) {
        this.settingsFeedbackOk = false;
        this.settingsFeedback = e?.detail || 'Falha ao salvar configurações.';
      }
    },
    async clearSteamSecrets() {
      try {
        const res = await fetch('/api/settings', {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ clear_steam_secrets: true }),
        });
        this.settings = await res.json();
        this.settingsFeedbackOk = true;
        this.settingsFeedback = 'Chaves Steam removidas.';
      } catch (_) {}
    },
    async testSteam() {
      this.settingsFeedback = 'Testando conexão com a Steam…';
      this.settingsFeedbackOk = true;
      try {
        const res = await fetch('/api/steam/test', { method: 'POST' });
        const data = await res.json();
        if (!res.ok) throw data;
        this.settingsFeedbackOk = true;
        this.settingsFeedback = data.message;
      } catch (e) {
        this.settingsFeedbackOk = false;
        this.settingsFeedback = (e?.detail?.message || e?.detail || 'Erro ao testar Steam.');
      }
    },
    async clearCache() {
      try {
        await fetch('/api/cache/clear', { method: 'POST' });
        await this.loadSettings();
      } catch (_) {}
    },

    async loadReplays() {
      try {
        const res = await fetch('/api/replays');
        if (res.ok) this.replays = await res.json();
        await this.scanReplays();
      } catch (_) {}
    },
    async scanReplays() {
      try {
        const res = await fetch('/api/replays/scan');
        if (res.ok) this.replaysScan = await res.json();
      } catch (_) {}
    },
    async analyzeBatchNewReplays() {
      const files = (this.replaysScan?.new_files || []).map(f => f.filename);
      if (!files.length) return;
      this.batchAnalyzing = true;
      this.batchResult = null;
      try {
        const res = await fetch('/api/replays/analyze-batch', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ filenames: files }),
        });
        if (res.ok) {
          this.batchResult = await res.json();
          await this.scanReplays();
        }
      } catch (_) {
        this.batchResult = { total: files.length, succeeded: 0 };
      } finally {
        this.batchAnalyzing = false;
      }
    },
    async restoreBackup(event) {
      const file = event?.target?.files?.[0];
      if (!file) return;
      if (!window.confirm(`Restaurar o backup "${file.name}"? Isso substituirá o banco de dados atual.`)) {
        event.target.value = '';
        return;
      }
      this.restoreStatus = 'Restaurando...';
      try {
        const fd = new FormData();
        fd.append('file', file);
        const res = await fetch('/api/backup/restore', { method: 'POST', body: fd });
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          this.restoreStatus = err.detail || 'Falha ao restaurar backup.';
        } else {
          const data = await res.json();
          this.restoreStatus = `Backup restaurado com sucesso (${Math.round((data.size_bytes || 0) / 1024)} KB). Recarregue a página.`;
        }
      } catch (_) {
        this.restoreStatus = 'Erro ao enviar arquivo de backup.';
      } finally {
        event.target.value = '';
      }
    },

    onDropFile(e) {
      this.dragActive = false;
      const file = e.dataTransfer?.files?.[0];
      if (file) this.uploadDemoFile(file);
    },
    onFileSelected(e) {
      const file = e.target.files?.[0];
      if (file) this.uploadDemoFile(file);
      e.target.value = '';
    },
    async uploadDemoFile(file) {
      this.clearError();
      this.loading = true;
      this.loadingMessage = `Processando ${file.name}…`;
      const form = new FormData();
      form.append('file', file);
      try {
        const res = await fetch(`/api/demo/upload?trade=${encodeURIComponent(this.tradeWindow)}&modified=${file.lastModified / 1000}`, {
          method: 'POST',
          body: form,
        });
        const data = await res.json();
        if (!res.ok) throw data;
        this.applyMatch(data);
      } catch (e) {
        this.showError(e, () => this.uploadDemoFile(file));
      } finally {
        this.loading = false;
      }
    },
    async analyzeLocalReplay(filename) {
      this.clearError();
      this.loading = true;
      this.loadingMessage = `Processando replay local: ${filename}…`;
      try {
        const res = await fetch('/api/replays/analyze', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ filename, trade: this.tradeWindow }),
        });
        const data = await res.json();
        if (!res.ok) throw data;
        this.applyMatch(data);
      } catch (e) {
        this.showError(e, () => this.analyzeLocalReplay(filename));
      } finally {
        this.loading = false;
      }
    },
    async loadLibrary() {
      try {
        const res = await fetch('/api/matches');
        if (res.ok) this.library = await res.json();
      } catch (_) {}
    },
    async openMatch(id) {
      this.clearError();
      try {
        const res = await fetch(`/api/matches/${id}`);
        const data = await res.json();
        if (!res.ok) throw data;
        this.applyMatch(data);
      } catch (e) {
        this.showError(e, () => this.openMatch(id));
      }
    },
    async loadTopAlerts() {
      this.topAlerts = [];
      const player = this.selectedPlayer;
      const rid = this.match?.replay_id;
      if (!player || !rid) return;
      try {
        const res = await fetch(`/api/alerts?${new URLSearchParams({ replay_id: rid, player_id: player.steamid })}`);
        if (!res.ok || player !== this.selectedPlayer) return;
        const items = (await res.json()).items || [];
        this.topAlerts = [...new Map(items.map(a => [a.type, a])).values()].slice(0, 3);
      } catch (_) {}
    },
    roundInfo(r) {
      const mine = this.teams[0]?.id;
      const won = r.winner_team === mine;
      const other = r.winner_side === 'terrorist' ? 'counter-terrorist' : 'terrorist';
      const side = won ? r.winner_side : other;
      return { result: won ? 'won' : 'lost', side, buy: side === 'terrorist' ? r.buy_type_t : r.buy_type_ct, site: r.site };
    },
    roundMatches(r) {
      const info = this.roundInfo(r);
      return Object.entries(this.roundFilter).every(([k, v]) => !v || info[k] === v);
    },
    flash(a, b) { return this.match?.flash_matrix?.[`${a.steamid}>${b.steamid}`] || [0, 0]; },
    duel(a, b) { return this.duelCounts[`${a.steamid}>${b.steamid}`] || 0; },
    reasonIcon(reason) {
      const r = String(reason || '').toLowerCase();
      return r.includes('defus') ? '✂' : r.includes('explod') ? '💣' : r.includes('time') ? '⏱' : '☠';
    },
    applyMatch(data) {
      this.roundFilter = { result: '', side: '', buy: '', site: '' };
      this.loadLibrary();
      this.match = data;
      // abre no jogador das Configurações, se ele estiver na partida
      const mine = String(this.settings.steam_id64 || '').trim();
      this.selectedPlayerIdx = Math.max(0, data.players.findIndex(p => String(p.steamid) === mine));
      this.compareIdxA = 0;
      this.compareIdxB = Math.min(1, Math.max(0, (data.players?.length || 1) - 1));
      this.sideFilter = 'all';
      this.categoryFilter = 'all';
      this.expandedCats = {}; // Todas as categorias iniciam recolhidas
      this.replayTarget = { round: null, t: null, seq: 0 };
      this.activeTab = 'analysis';
      this.loadSettings(); // Atualiza contador de cache
      this.$nextTick(() => {
        this.renderRadar();
        this.renderRoundsChart();
      });
    },

    async decodeShareCode() {
      this.clearError();
      this.decodedShare = null;
      if (!this.shareCodeInput.trim()) return;
      try {
        const res = await fetch('/api/steam/decode', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ share_code: this.shareCodeInput.trim() }),
        });
        const data = await res.json();
        if (!res.ok) throw data;
        this.decodedShare = data;
      } catch (e) {
        this.showError(e);
      }
    },
    async syncSteamMatches() {
      this.clearError();
      this.loading = true;
      this.loadingMessage = 'Consultando códigos de partida na Steam…';
      try {
        const res = await fetch('/api/steam/sync', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ max_matches: 10 }),
        });
        const data = await res.json();
        if (!res.ok) throw data;
        this.steamSyncResult = data;
        await this.loadSettings();
      } catch (e) {
        this.showError(e, () => this.syncSteamMatches());
      } finally {
        this.loading = false;
      }
    },

    renderRadar() {
      const el = this.$refs.radarChartEl;
      if (!el || !window.echarts || !this.currentCategories.length) return;
      if (!this.charts.radar) this.charts.radar = echarts.init(el);
      const cats = this.currentCategories;
      this.charts.radar.setOption({
        backgroundColor: 'transparent',
        tooltip: { trigger: 'item' },
        radar: {
          indicator: cats.map(c => ({ name: c.title, max: 100 })),
          splitNumber: 4,
          axisName: { color: '#d3cec3', fontSize: 11 },
          splitLine: { lineStyle: { color: '#34302a' } },
          splitArea: { areaStyle: { color: ['#0b0b0d', '#141416'] } },
          axisLine: { lineStyle: { color: '#34302a' } },
        },
        series: [{
          type: 'radar',
          data: [{
            value: cats.map(c => c.score ?? 0),
            name: this.selectedPlayer?.name || 'Jogador',
            areaStyle: { color: 'rgba(212, 175, 55, 0.25)' },
            lineStyle: { color: '#d4af37', width: 2 },
            itemStyle: { color: '#d4af37' },
          }],
        }],
      });
    },

    renderRoundsChart() {
      const el = this.$refs.roundsChartEl;
      if (!el || !window.echarts || !this.match?.rounds?.length) return;
      if (!this.charts.rounds) this.charts.rounds = echarts.init(el);
      const rounds = this.match.rounds;
      this.charts.rounds.setOption({
        backgroundColor: 'transparent',
        tooltip: {
          trigger: 'axis',
          formatter: (params) => {
            const idx = params[0].dataIndex;
            const r = rounds[idx];
            return [
              `<strong>Round ${r.round_num}</strong>`,
              `Vencedor: ${r.winner_side === 'counter-terrorist' ? 'CT' : 'T'}`,
              `Kills registradas: ${r.kills.length}`,
              `Bomba plantada: ${r.bomb_planted ? 'Sim' : 'Não'}`,
              r.econ_ct != null ? `Economia CT: $${r.econ_ct}` : '',
              r.econ_t != null ? `Economia T: $${r.econ_t}` : '',
            ].filter(Boolean).join('<br/>');
          },
        },
        grid: { left: 36, right: 20, top: 24, bottom: 32 },
        xAxis: {
          type: 'category',
          data: rounds.map(r => `R${r.round_num}`),
          axisLabel: { color: '#a19d94', fontSize: 10 },
          axisLine: { lineStyle: { color: '#34302a' } },
        },
        yAxis: {
          type: 'value',
          name: 'Kills',
          nameTextStyle: { color: '#a19d94', fontSize: 10 },
          axisLabel: { color: '#a19d94', fontSize: 10 },
          splitLine: { lineStyle: { color: '#1d1c1f' } },
        },
        series: [{
          type: 'bar',
          data: rounds.map(r => ({
            value: r.kills.length,
            itemStyle: {
              color: r.winner_side === 'counter-terrorist' ? '#3b82f6' : '#f59e0b',
              borderRadius: [4, 4, 0, 0],
            },
          })),
        }],
      });
    },

    renderCompareChart() {
      const el = this.$refs.compareBarChartEl;
      if (!el || !window.echarts || !this.match) return;
      if (!this.charts.compare) this.charts.compare = echarts.init(el);
      const catsA = this.playerA.profiles.all.categories || [];
      const catsB = this.playerB.profiles.all.categories || [];
      this.charts.compare.setOption({
        backgroundColor: 'transparent',
        tooltip: { trigger: 'axis' },
        legend: { textStyle: { color: '#d3cec3' }, top: 0 },
        grid: { left: 36, right: 20, top: 36, bottom: 32 },
        xAxis: {
          type: 'category',
          data: catsA.map(c => c.title),
          axisLabel: { color: '#a19d94', fontSize: 10 },
          axisLine: { lineStyle: { color: '#34302a' } },
        },
        yAxis: {
          type: 'value',
          max: 100,
          axisLabel: { color: '#a19d94', fontSize: 10 },
          splitLine: { lineStyle: { color: '#1d1c1f' } },
        },
        series: [
          {
            name: this.playerA.name,
            type: 'bar',
            data: catsA.map(c => c.score ?? 0),
            itemStyle: { color: '#d4af37', borderRadius: [3, 3, 0, 0] },
          },
          {
            name: this.playerB.name,
            type: 'bar',
            data: catsB.map(c => c.score ?? 0),
            itemStyle: { color: '#22c55e', borderRadius: [3, 3, 0, 0] },
          },
        ],
      });
    },
  },
}).mount('#app');
