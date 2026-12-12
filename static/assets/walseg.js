/* WAL 段实验室 · walseg-10 主壳（Vue 3 全局构建，无打包步骤）。
 * 五个交付页：值班登录（未登录态）/ 段卷 / 投喂 / 解码 / 日志。
 * 三块面板数据统一来自 /api/lab/ws-shd-10/panels 同源快照；
 * 任意投喂/复现完成后整壳刷新，保证归属面、目录状态、段卷账实不漂移。
 */
const { createApp } = Vue;

const VIEW_NAMES = ["segments", "ingest", "decode", "journal"];

createApp({
  components: {
    WalsegSegmentDeck: window.WalsegSegmentDeck,
    WalsegVolumeBoard: window.WalsegVolumeBoard,
    WalsegQuarantineShelf: window.WalsegQuarantineShelf,
    WalsegShardGuard: window.WalsegShardGuard,
    WalsegIngestLane: window.WalsegIngestLane,
    WalsegJournalRail: window.WalsegJournalRail,
    WalsegDecodeBench: window.WalsegDecodeBench,
  },
  data() {
    return {
      view: "segments",
      profile: null,
      login: "walseg01",
      password: "walseg01",
      loginError: "",
      loginBusy: false,
      volumes: [],
      selectedVol: "VOL-SHARD-01",
      segments: [],
      journal: [],
      faults: [],
      lastJob: null,
      boardCards: [],
      quarantine: [],
      guardPanel: null,
      shardEvents: [],
      runReport: null,
    };
  },
  async mounted() {
    window.addEventListener("hashchange", this.syncHashView);
    this.syncHashView();
    await this.trySession();
  },
  beforeUnmount() {
    window.removeEventListener("hashchange", this.syncHashView);
  },
  methods: {
    syncHashView() {
      const hash = (location.hash || "").replace("#/", "").replace("#", "");
      if (VIEW_NAMES.includes(hash) && hash !== this.view) this.view = hash;
    },
    setView(name) {
      this.view = name;
      if (VIEW_NAMES.includes(name) && ("#/" + name) !== location.hash) {
        location.hash = "#/" + name;
      }
    },
    fillAccount(login, password) {
      this.login = login;
      this.password = password;
      this.loginError = "";
    },
    async trySession() {
      const res = await fetch("/api/auth/me", { credentials: "include" });
      if (res.ok) {
        const data = await res.json();
        this.profile = data.profile;
        await this.bootstrap();
      }
    },
    async doLogin() {
      this.loginError = "";
      this.loginBusy = true;
      try {
        const res = await fetch("/api/auth/login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          credentials: "include",
          body: JSON.stringify({ login: this.login, password: this.password }),
        });
        const data = await res.json();
        if (!data.ok) { this.loginError = data.message || "登录失败"; return; }
        this.profile = data.profile;
        if (!location.hash) location.hash = "#/segments";
        await this.bootstrap();
      } finally {
        this.loginBusy = false;
      }
    },
    async logout() {
      try { await fetch("/api/auth/logout", { method: "POST", credentials: "include" }); } catch (e) { /* ignore */ }
      this.profile = null;
      this.guardPanel = null;
      location.hash = "";
    },
    async bootstrap() {
      await this.loadVolumes();
      if (this.volumes.length && !this.volumes.some(v => v.vol_key === this.selectedVol)) {
        this.selectedVol = this.volumes[0].vol_key;
      }
      await Promise.all([
        this.loadSegments(),
        this.loadJournal(),
        this.loadFaults(),
        this.loadBoardCards(),
        this.loadGuard(),
        this.loadShardEvents(),
        this.loadQuarantine(),
        this.loadRunReport(),
      ]);
    },
    async refreshLab() {
      await this.loadVolumes();
      await Promise.all([
        this.loadSegments(),
        this.loadJournal(),
        this.loadBoardCards(),
        this.loadGuard(),
        this.loadShardEvents(),
        this.loadQuarantine(),
        this.loadRunReport(),
      ]);
    },
    async loadVolumes() {
      const res = await fetch("/api/volumes", { credentials: "include" });
      if (res.ok) this.volumes = (await res.json()).items || [];
    },
    async loadSegments() {
      if (!this.selectedVol) return;
      const res = await fetch("/api/volumes/" + encodeURIComponent(this.selectedVol) + "/segments", { credentials: "include" });
      if (res.ok) this.segments = (await res.json()).items || [];
    },
    async loadJournal() {
      const res = await fetch("/api/journal/recent", { credentials: "include" });
      if (res.ok) this.journal = (await res.json()).items || [];
    },
    async loadFaults() {
      const res = await fetch("/api/slotbook/faults", { credentials: "include" });
      if (res.ok) this.faults = (await res.json()).items || [];
    },
    async loadBoardCards() {
      const res = await fetch("/api/volumes/board", { credentials: "include" });
      if (res.ok) this.boardCards = (await res.json()).items || [];
    },
    async loadGuard() {
      const res = await fetch("/api/lab/ws-shd-10/panels", { credentials: "include" });
      if (res.ok) this.guardPanel = (await res.json()).panel;
    },
    async loadShardEvents() {
      const res = await fetch("/api/shard-gate/events?limit=40", { credentials: "include" });
      if (res.ok) this.shardEvents = (await res.json()).items || [];
    },
    async loadQuarantine() {
      if (!this.selectedVol) return;
      const res = await fetch("/api/quarantine/" + encodeURIComponent(this.selectedVol), { credentials: "include" });
      if (res.ok) this.quarantine = (await res.json()).items || [];
    },
    async loadRunReport() {
      try {
        const res = await fetch("/api/lab/run-report", { credentials: "include" });
        if (res.ok) {
          const data = await res.json();
          this.runReport = data.available ? data.report : null;
        }
      } catch (e) { this.runReport = null; }
    },
    onSelectVol(key) {
      this.selectedVol = key;
      this.loadSegments();
      this.loadQuarantine();
    },
    onIngested(outcome) {
      this.lastJob = outcome;
      this.refreshLab();
    },
  },
  template: `
  <div class="shell" v-if="profile">
    <header class="topbar">
      <div class="brand">WAL 段实验室 · walseg-10
        <span class="brand-sub">跨分片键错投治理</span>
      </div>
      <nav class="nav">
        <button :class="{active: view==='segments'}" @click="setView('segments')">段卷</button>
        <button :class="{active: view==='ingest'}" @click="setView('ingest')">投喂</button>
        <button :class="{active: view==='decode'}" @click="setView('decode')">解码</button>
        <button :class="{active: view==='journal'}" @click="setView('journal')">日志</button>
      </nav>
      <div class="topbar-right">
        <span class="profile-chip">{{ profile.display_name }} · {{ profile.login }}（{{ profile.role }}）</span>
        <button class="btn btn-ghost btn-sm" @click="logout">退出值班</button>
      </div>
    </header>
    <main class="main">
      <div v-show="view==='segments'" class="page-stack">
        <WalsegShardGuard :panel="guardPanel" :report="runReport" @refresh="refreshLab"/>
        <WalsegVolumeBoard :cards="boardCards"/>
        <WalsegSegmentDeck :volumes="volumes" :segments="segments"
          :selected-vol="selectedVol" @select-vol="onSelectVol"/>
        <WalsegQuarantineShelf :items="quarantine" :vol-key="selectedVol"/>
      </div>
      <WalsegIngestLane v-show="view==='ingest'" :volumes="volumes" :selected-vol="selectedVol"
        :last-job="lastJob" :policy="guardPanel ? guardPanel.policy : null"
        @ingested="onIngested" @repro="refreshLab"/>
      <WalsegDecodeBench v-show="view==='decode'" :faults="faults" :volumes="volumes"
        :selected-vol="selectedVol"/>
      <WalsegJournalRail v-show="view==='journal'" :entries="journal" :shard-events="shardEvents"/>
    </main>
    <footer class="footer">
      512 字节定长页 · 页头偏移 18 分片键字节域 · 路线甲 A_STATELESS_REJECT ·
      实验证据见 evidence/ws-shd-10/REPORT.md · 自检 scripts/run_ws_shd_10.py
    </footer>
  </div>

  <div v-else class="login-page">
    <div class="login-brand">
      <h1>WAL 段实验室</h1>
      <p>批量迁移 · 跨分片键错投脏页对抗台 · 案件编号 <strong>walseg-10</strong> / 样本 <strong>WS-SHD-10</strong></p>
      <ul class="login-facts">
        <li>主链路：分片键错位禁落入本卷正式（甲路径 · 整页无状态拒丢）</li>
        <li>三块面板同源：分片归属面 / 卷目录状态 / 本卷段卷，无假绿方可结单</li>
        <li>五个交付页：值班登录 · 段卷 · 投喂 · 解码 · 日志</li>
      </ul>
    </div>
    <div class="login-box panel">
      <h2>值班登录</h2>
      <input v-model="login" placeholder="账号" autocomplete="username"/>
      <input v-model="password" type="password" placeholder="口令" autocomplete="current-password"
             @keyup.enter="doLogin"/>
      <button :disabled="loginBusy" @click="doLogin">{{ loginBusy ? '登录中…' : '进入实验室' }}</button>
      <p class="tag-bad" v-if="loginError">{{ loginError }}</p>
      <div class="account-chips">
        <button type="button" class="account-chip" @click="fillAccount('walseg01','walseg01')">
          段装载员甲 · walseg01
        </button>
        <button type="button" class="account-chip" @click="fillAccount('walseg02','walseg02')">
          回放值班乙 · walseg02
        </button>
      </div>
      <p class="muted login-hint">演示账号口令与账号相同；会话为 HttpOnly Cookie，8 小时有效。</p>
    </div>
  </div>
  `,
}).mount("#app");
