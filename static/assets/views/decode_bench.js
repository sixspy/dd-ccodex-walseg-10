window.WalsegDecodeBench = {
  name: "WalsegDecodeBench",
  props: { faults: Array, volumes: Array, selectedVol: String },
  data() {
    return { pages: [], busy: false, decodeVol: "VOL-SHARD-01", loadedCanonical: false };
  },
  watch: {
    selectedVol(v) { if (v) this.decodeVol = v; },
  },
  methods: {
    async scanFile(file) {
      if (!file) return;
      const fd = new FormData();
      fd.append("file", file);
      if (this.decodeVol) fd.append("vol_key", this.decodeVol);
      this.busy = true;
      try {
        const res = await fetch("/api/decode/preview", { method: "POST", body: fd, credentials: "include" });
        const data = await res.json();
        this.pages = data.pages || [];
      } finally { this.busy = false; }
    },
    async preview() {
      const file = this.$refs.sample.files[0];
      if (!file) return;
      await this.scanFile(file);
    },
    async loadCanonical() {
      this.busy = true;
      try {
        const res = await fetch("/api/lab/samples/WS-SHD-10/bytes", { credentials: "include" });
        const blob = await res.blob();
        const file = new File([blob], "page_ws_shd_10.bin", { type: "application/octet-stream" });
        const dt = new DataTransfer();
        dt.items.add(file);
        this.$refs.sample.files = dt.files;
        this.decodeVol = "VOL-SHARD-01";
        this.loadedCanonical = true;
        await this.scanFile(file);
      } finally { this.busy = false; }
    },
    shardTagClass(p) {
      const a = p.shard_attribution;
      if (!a) return "muted";
      return a.match ? "tag-ok" : "tag-bad";
    },
    wiredCount() {
      return (this.faults || []).filter(f => f.wired).length;
    },
  },
  template: `
  <section class="panel">
    <h2>解码预览 · 页头分片键字节域与页型故障表</h2>
    <p class="muted">解码面只扫页不上账；选择目标卷后，会把页头偏移 18 的分片键字节码与该卷目录 shard_id 做归属比对，
      错位页在此即显 <strong class="tag-bad">SHARD_MISMATCH</strong>，供投喂闸与三面面板共用同一判定口径。</p>
    <div class="form-row">
      <label>比对卷目录
        <select v-model="decodeVol">
          <option v-for="v in volumes" :key="v.vol_key" :value="v.vol_key">{{ v.vol_key }} · 目录 shard={{ v.shard_id }}</option>
        </select>
      </label>
      <label>样本页文件<input type="file" ref="sample"/></label>
      <button class="btn" :disabled="busy" @click="preview">扫页预览</button>
      <button class="btn btn-danger" :disabled="busy" @click="loadCanonical">载入 WS-SHD-10 并比对 A 卷</button>
    </div>
    <p v-if="loadedCanonical" class="muted">已载入标准样本 <code>fixtures/pages/page_ws_shd_10.bin</code>（与 /api/lab/samples/WS-SHD-10/bytes 同源）。</p>

    <div class="grid-two">
      <div>
        <h3 class="muted">扫页结果（含分片归属面）</h3>
        <div v-if="!pages.length" class="muted">尚未扫页。可直接点击「载入 WS-SHD-10 并比对 A 卷」。</div>
        <div v-for="p in pages" :key="p.index" class="page-line theme-line-2">
          <div>
            <span :class="p.ok ? 'tag-ok' : 'tag-bad'">#{{ p.index }}</span>
            <template v-if="p.ok">
              <span class="muted">页型 0x{{ p.page_type.toString(16).padStart(2,'0') }} · E{{ p.epoch }} · LSN {{ p.lsn }} · 记录 {{ p.records.length }}</span>
              <span class="shard-byte">分片键域@18 = 0x{{ Number(p.shard_key || 0).toString(16).padStart(2,'0').toUpperCase() }}</span>
            </template>
            <span v-else class="tag-bad">{{ p.error_code }}</span>
          </div>
          <div v-if="p.ok && p.shard_attribution" class="attribution-line">
            <span class="pill" :class="p.shard_attribution.match ? 'pill-ok' : 'pill-bad'">
              {{ p.shard_attribution.match
                   ? '分片对位：' + p.shard_attribution.header_shard_label + ' = 目录 ' + p.shard_attribution.directory_shard_id
                   : '分片错位 ' + p.shard_attribution.header_shard_label + ' ≠ 目录 shard ' + p.shard_attribution.directory_shard_id + ' → ' + p.shard_attribution.error_code }}
            </span>
          </div>
          <div v-if="p.ok" class="record-mini muted">
            <span v-for="r in p.records.slice(0, 6)" :key="r.offset" class="rec-chip">{{ r.rtype_name }}@{{ r.offset }}×{{ r.length }}B</span>
            <span v-if="p.records.length > 6">…共 {{ p.records.length }} 条</span>
          </div>
        </div>
      </div>
      <div>
        <h3 class="muted">登记故障表（15 切口 · 已接线 {{ wiredCount() }}）</h3>
        <div class="fault-grid">
          <div v-for="f in faults" :key="f.slug" class="fault-card" :class="{ 'fault-wired': f.wired, 'fault-cut10': f.slug === 'shard_mismatch' }">
            <strong>{{ f.cut_id }}. {{ f.title }}</strong><br/>
            <span class="muted">页型 0x{{ f.page_type.toString(16) }} ·
              <span :class="f.wired ? 'tag-ok' : 'muted'">{{ f.wired ? '已接线' : '空桩' }}</span>
            </span>
            <div v-if="f.slug === 'shard_mismatch'" class="cut10-note">
              WS-SHD-10：甲路径整页无状态拒丢；三面同源面板见「段卷」页。
            </div>
          </div>
        </div>
      </div>
    </div>
    <p class="muted">扫页预览不上账；真正投喂时由 IngestPipeline 的 ShardGuard 再做一次同源裁决并落拒译台账。</p>
  </section>`
};
