window.WalsegIngestLane = {
  name: "WalsegIngestLane",
  props: { volumes: Array, selectedVol: String, lastJob: Object, policy: Object },
  emits: ["ingested", "repro"],
  data() {
    return {
      sourceName: "",
      strictCrc: true,
      busy: false,
      message: "",
      messageKind: "muted",
      jobDetail: null,
      reproBusy: false,
      raceBusy: false,
      reproResult: null,
      raceResults: null,
      sampleInfo: null,
    };
  },
  async mounted() {
    try {
      const res = await fetch("/api/lab/samples", { credentials: "include" });
      const data = await res.json();
      if (data.ok) this.sampleInfo = data.items[0];
    } catch (e) { /* 离线时仅隐藏元数据 */ }
  },
  methods: {
    async submit() {
      const file = this.$refs.file.files[0];
      if (!file) { this.setMessage("请选择段文件", "bad"); return; }
      const fd = new FormData();
      fd.append("vol_key", this.selectedVol);
      fd.append("source_name", this.sourceName || file.name);
      fd.append("strict_crc", this.strictCrc ? "true" : "false");
      fd.append("file", file);
      this.busy = true;
      this.setMessage("");
      try {
        const data = await this.postForm(fd);
        if (!data.ok) { this.setMessage(data.message || "投喂失败", "bad"); return; }
        this.setMessage("作业 " + data.outcome.job_key + " 完成：好页 " + data.outcome.good_pages +
          " · 分片错位拒 " + (data.outcome.shard_mismatch_pages || 0) + " · 其他坏页 " + data.outcome.codec_reject_pages, "ok");
        await this.loadJob(data.outcome.job_key);
        this.$emit("ingested", data.outcome);
      } finally { this.busy = false; }
    },
    async postForm(fd) {
      const res = await fetch("/api/ingest/upload", { method: "POST", body: fd, credentials: "include" });
      return res.json();
    },
    async loadJob(jobKey) {
      try {
        const res = await fetch("/api/ingest/jobs/" + encodeURIComponent(jobKey), { credentials: "include" });
        const data = await res.json();
        this.jobDetail = data.ok ? data.job : null;
      } catch (e) { this.jobDetail = null; }
    },
    async fetchSampleFile() {
      const res = await fetch("/api/lab/samples/WS-SHD-10/bytes", { credentials: "include" });
      if (!res.ok) throw new Error("样本下载失败 " + res.status);
      const blob = await res.blob();
      return new File([blob], "page_ws_shd_10.bin", { type: "application/octet-stream" });
    },
    buildReproForm(file, source, sample) {
      const fd = new FormData();
      fd.append("vol_key", "VOL-SHARD-01");
      fd.append("source_name", source);
      fd.append("strict_crc", "true");
      fd.append("case_no", "walseg-10");
      fd.append("sample_id", sample || "WS-SHD-10");
      fd.append("file", file);
      return fd;
    },
    async reproSingle() {
      this.reproBusy = true;
      this.reproResult = null;
      this.raceResults = null;
      this.setMessage("正在取回 WS-SHD-10 标准样本并投喂 A 卷入口…", "muted");
      try {
        const file = await this.fetchSampleFile();
        const data = await this.postForm(this.buildReproForm(file, "WS-SHD-10-UI", "WS-SHD-10"));
        if (!data.ok) { this.setMessage(data.message || "复现投喂失败", "bad"); return; }
        this.reproResult = data.outcome;
        await this.loadJob(data.outcome.job_key);
        this.setMessage("复现完成：" + data.outcome.state + " —— 错位页已按甲路径整页拒落，A 卷正式段零增。", "ok");
        this.$emit("repro");
      } catch (e) {
        this.setMessage("复现异常：" + e.message, "bad");
      } finally { this.reproBusy = false; }
    },
    async reproRace() {
      this.raceBusy = true;
      this.raceResults = null;
      this.reproResult = null;
      this.setMessage("两路并发投喂同一 WS-SHD-10 错位页（争用复现）…", "muted");
      try {
        const fileA = await this.fetchSampleFile();
        const fileB = new File([fileA.slice()], "page_ws_shd_10.bin", { type: "application/octet-stream" });
        const fdA = this.buildReproForm(fileA, "WS-SHD-10-RACE-A", "WS-SHD-10-RACE");
        const fdB = this.buildReproForm(fileB, "WS-SHD-10-RACE-B", "WS-SHD-10-RACE");
        const t0 = performance.now();
        const [ra, rb] = await Promise.all([this.postForm(fdA), this.postForm(fdB)]);
        const wall = Math.round(performance.now() - t0);
        this.raceResults = {
          wall_ms: wall,
          rows: [
            { tag: "并发路 A", data: ra },
            { tag: "并发路 B", data: rb },
          ],
        };
        const bothRejected = ra.ok && rb.ok &&
          ra.outcome.shard_mismatch_pages === 1 && rb.outcome.shard_mismatch_pages === 1 &&
          ra.outcome.good_pages === 0 && rb.outcome.good_pages === 0;
        this.setMessage(
          bothRejected
            ? "争用复现通过：两路同时投喂，两边都被分片键闸拒落，均未进入 A 卷正式段（墙钟 " + wall + "ms）。"
            : "争用复现异常：存在一路未按口径拒落，请查看三面面板！",
          bothRejected ? "ok" : "bad"
        );
        if (ra.ok) await this.loadJob(ra.outcome.job_key);
        this.$emit("repro");
      } catch (e) {
        this.setMessage("争用复现异常：" + e.message, "bad");
      } finally { this.raceBusy = false; }
    },
    setMessage(text, kind) { this.message = text; this.messageKind = kind || "muted"; },
    previewOf(row) {
      try { return JSON.parse(row.preview_json || "[]"); } catch (e) { return []; }
    },
  },
  template: `
  <section class="panel">
    <h2>字节投喂 · 分片键错位闸</h2>
    <p class="muted">仅接受 512 字节整数倍原始段；页头偏移 18 的分片键字节域与目标卷目录 shard_id 对位后才允许入正式段。
      分片错位按锁定的甲路径整页无状态拒丢：正式段卷零增、不留草稿、不存原页，只增拒译统计与台账。</p>

    <div class="repro-card">
      <div class="repro-head">
        <strong>标准样本复现 · {{ sampleInfo ? sampleInfo.sample_id : 'WS-SHD-10' }}（编号 walseg-10）</strong>
        <span class="case-tag">B 键 0x02 → 误投 A 卷 VOL-SHARD-01</span>
      </div>
      <div class="repro-facts muted" v-if="sampleInfo">
        512B 定长页 · 页型 0x{{ sampleInfo.header.page_type.replace('0x','') }}（切口 10）·
        epoch={{ sampleInfo.header.epoch }} / lsn={{ sampleInfo.header.lsn }} ·
        分片域@{{ sampleInfo.header.shard_key_offset }}=<code>{{ sampleInfo.header.shard_key_byte }}</code>
        （{{ sampleInfo.header.attributed_vol_key }} · {{ sampleInfo.header.attributed_role }}）·
        目标目录 {{ sampleInfo.target.vol_key }} shard={{ sampleInfo.target.directory_shard_id }}（{{ sampleInfo.target.role }}）
      </div>
      <div class="form-row" style="margin-top:10px">
        <button class="btn btn-danger" :disabled="reproBusy || raceBusy" @click="reproSingle">
          {{ reproBusy ? '投喂中…' : '① 一键复现：投喂 WS-SHD-10 到 A 卷' }}
        </button>
        <button class="btn" :disabled="reproBusy || raceBusy" @click="reproRace">
          {{ raceBusy ? '并发中…' : '② 争用复现：双路并发同一错位页' }}
        </button>
        <span class="muted" v-if="policy">路线 {{ policy.route }} · 拒入预算 P95≤{{ policy.budget_ms }}ms</span>
      </div>

      <div v-if="reproResult" class="outcome-box">
        <div class="outcome-grid">
          <span>作业 <code>{{ reproResult.job_key }}</code></span>
          <span>状态 <strong :class="reproResult.state==='shard_mismatch_rejected' ? 'tag-bad' : 'tag-warn'">{{ reproResult.state }}</strong></span>
          <span>好页 <b>{{ reproResult.good_pages }}</b></span>
          <span>分片错位拒 <b class="tag-bad">{{ reproResult.shard_mismatch_pages }}</b></span>
          <span>其他坏页 <b>{{ reproResult.codec_reject_pages }}</b></span>
          <span>写正式段 <b>{{ reproResult.segment_written ? '是' : '否（零增）' }}</b></span>
          <span>判定耗时 <b>{{ reproResult.max_gate_latency_ms }} ms</b></span>
        </div>
      </div>

      <div v-if="raceResults" class="race-box">
        <table>
          <thead><tr><th>并发路</th><th>作业</th><th>好页</th><th>分片拒</th><th>状态</th><th>写正式段</th></tr></thead>
          <tbody>
            <tr v-for="r in raceResults.rows" :key="r.tag">
              <td>{{ r.tag }}</td>
              <td><code>{{ r.data.ok ? r.data.outcome.job_key : '—' }}</code></td>
              <td>{{ r.data.ok ? r.data.outcome.good_pages : 'ERR' }}</td>
              <td class="tag-bad">{{ r.data.ok ? r.data.outcome.shard_mismatch_pages : 'ERR' }}</td>
              <td>{{ r.data.ok ? r.data.outcome.state : (r.data.message||'失败') }}</td>
              <td :class="r.data.ok && !r.data.outcome.segment_written ? 'tag-ok' : 'tag-bad'">
                {{ r.data.ok ? (r.data.outcome.segment_written ? '是（违规）' : '否') : 'ERR' }}
              </td>
            </tr>
          </tbody>
        </table>
        <p class="muted">双路墙钟约 {{ raceResults.wall_ms }}ms；服务端经 store.ingest_lock 串行记账，两笔尝试各留台账。</p>
      </div>
    </div>

    <details class="manual-upload">
      <summary class="muted">手工投喂任意段文件（常规通道）</summary>
      <div class="form-row" style="margin-top:10px">
        <label>源名<input v-model="sourceName" placeholder="如 seg-demo-a"/></label>
        <label>严检 CRC<input type="checkbox" v-model="strictCrc"/></label>
        <label>段文件<input type="file" ref="file"/></label>
        <button class="btn" :disabled="busy" @click="submit">{{ busy ? '投喂中…' : '开始投喂' }}</button>
      </div>
      <div v-if="lastJob" class="muted">最近作业：{{ lastJob.job_key }} · 好页 {{ lastJob.good_pages }} / 坏页 {{ lastJob.bad_pages }}</div>
    </details>

    <p :class="messageKind === 'bad' ? 'tag-bad' : (messageKind === 'ok' ? 'tag-ok' : 'muted')" style="margin-top:10px">{{ message }}</p>

    <div v-if="jobDetail" class="job-detail">
      <h3 class="muted">作业 {{ jobDetail.job_key }} 逐页裁决（{{ jobDetail.state }}）</h3>
      <table>
        <thead><tr><th>页序</th><th>LSN</th><th>裁决</th><th>错误码</th><th>分片域/记录预览</th></tr></thead>
        <tbody>
          <tr v-for="p in jobDetail.pages" :key="p.id">
            <td>#{{ p.page_index }}</td>
            <td>{{ p.lsn === null ? '—' : p.lsn }}</td>
            <td :class="p.verdict === 'accept' ? 'tag-ok' : 'tag-bad'">{{ p.verdict }}</td>
            <td><code>{{ p.error_code || '—' }}</code></td>
            <td><code class="preview-code">{{ (previewOf(p).length ? JSON.stringify(previewOf(p)[0]) : (p.preview_json||'')).slice(0, 220) }}</code></td>
          </tr>
        </tbody>
      </table>
    </div>

    <ul class="muted" style="margin-top:10px;padding-left:18px">
      <li>段文件须为 512 字节整数倍，否则上传接口直接拒。</li>
      <li>结构畸形页（CRC/魔数/TLV）走既有隔离廊通道；分片键错位走甲路径拒译台账，两通道不混用。</li>
      <li>配额按实际接纳好页递增；纯错位作业不增 used_pages、不产生段行。</li>
    </ul>
  </section>`
};
