window.WalsegJournalRail = {
  name: "WalsegJournalRail",
  props: { entries: Array, shardEvents: Array },
  methods: {
    fmtHex(v) {
      if (!v) return "—";
      return window.WalsegFormat ? window.WalsegFormat.shortenHex(v, 10) : String(v).slice(0, 20);
    },
    fmtByte(v) {
      const n = Number(v || 0);
      return "0x" + n.toString(16).padStart(2, "0").toUpperCase();
    },
  },
  template: `
  <section class="panel">
    <h2>回放日志册</h2>
    <p class="muted">检查点、投喂与段切换动作按时间序落账；walseg-10 分片错位拒落额外写 <code>shard_mismatch_reject</code> 审计行。</p>
    <table v-if="entries.length">
      <thead><tr><th>时间</th><th>卷</th><th>段</th><th>LSN</th><th>动作</th><th>摘要</th></tr></thead>
      <tbody>
        <tr v-for="e in entries" :key="e.id" :class="{ 'journal-shard-row': e.action === 'shard_mismatch_reject' }">
          <td>{{ e.created_at }}</td><td>{{ e.volume_id }}</td><td>{{ e.seg_no }}</td>
          <td>{{ e.lsn }}</td>
          <td>
            <span :class="e.action === 'shard_mismatch_reject' ? 'tag-bad' : 'tag-ok'">{{ e.action }}</span>
          </td>
          <td class="journal-detail">{{ e.detail }}</td>
        </tr>
      </tbody>
    </table>
    <p v-else class="muted">暂无日志。</p>

    <h2 class="ledger-title">错位拒译台账 · shard_gate_events（三面面板同源数据源）</h2>
    <p class="muted">甲路径只记归属事实、内容指纹（SHA-256）与判定耗时，不保存错位原始页字节；每次投喂尝试一条，争用双投各记一笔。</p>
    <table v-if="shardEvents && shardEvents.length" class="ledger-table">
      <thead>
        <tr><th>时间</th><th>案件/样本</th><th>目标卷目录</th><th>页头键</th><th>归属卷</th><th>裁决</th><th>判定耗时</th><th>页指纹</th></tr>
      </thead>
      <tbody>
        <tr v-for="ev in shardEvents" :key="ev.id">
          <td>{{ ev.created_at }}</td>
          <td><span class="case-tag">{{ ev.case_no }}</span><br/><span class="muted">{{ ev.sample_id }}</span></td>
          <td>{{ ev.vol_key }}<br/><span class="muted">shard={{ ev.directory_shard_id }}</span></td>
          <td class="tag-bad">{{ fmtByte(ev.header_shard_byte) }}<br/><span class="muted">→{{ ev.resolved_shard_id }}</span></td>
          <td>{{ ev.claimed_vol_key || '—' }}</td>
          <td><span class="pill pill-bad">{{ ev.verdict }}</span><br/><span class="muted">{{ ev.route }}</span></td>
          <td>{{ Number(ev.gate_latency_ms).toFixed(3) }} ms</td>
          <td><code>{{ fmtHex(ev.page_fingerprint) }}</code></td>
        </tr>
      </tbody>
    </table>
    <p v-else class="muted">暂无错位拒译记录；到「投喂」页复现 WS-SHD-10 后此处与段卷页三面面板同步出现。</p>
  </section>`
};
