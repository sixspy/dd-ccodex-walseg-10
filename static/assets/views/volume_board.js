window.WalsegVolumeBoard = {
  name: "WalsegVolumeBoard",
  props: { cards: Array },
  methods: {
    quotaLabel(card) {
      if (!window.WalsegFormat) return card.used_pages + "/" + card.quota_pages;
      return window.WalsegFormat.formatQuota(card.used_pages, card.quota_pages);
    },
    stateClass(card) {
      const ratio = card.quota_pages ? card.used_pages / card.quota_pages : 0;
      if (ratio >= 1) return "tag-bad";
      if (ratio >= 0.85) return "tag-warn";
      return "tag-ok";
    },
    guard(card) {
      return card.shard_guard || null;
    },
  },
  template: `
  <section class="panel">
    <h2>段卷配额与卷目录看板</h2>
    <p class="muted">配额灯只反映 used/quota；分片守卫灯与 walseg-10 拒译台账同源——收到跨分片错投并拒落时显红，绝不挂「匹配齐套」绿标。</p>
    <div class="fault-grid">
      <div v-for="c in cards" :key="c.vol_key" class="fault-card board-card">
        <strong>{{ c.vol_key }}</strong>
        <div class="muted">分片 {{ c.shard_id }} · {{ c.status }}</div>
        <div :class="stateClass(c)">{{ quotaLabel(c) }}</div>
        <div class="muted">段 {{ c.segment_count }} · 隔离 {{ c.quarantine_rows }}</div>
        <div class="muted">{{ c.note }}</div>
        <div v-if="guard(c)" class="guard-badge"
             :class="guard(c).green_match ? 'guard-clear' : 'guard-blocked'">
          <template v-if="guard(c).green_match">分片守卫：目录无错位拒落</template>
          <template v-else>
            分片守卫：错位已拦截 ×{{ guard(c).mismatch_reject_total }}
            （页头 0x{{ Number(guard(c).last_header_shard || 0).toString(16).padStart(2,'0').toUpperCase() }}
             ≠ 目录 {{ guard(c).last_directory_shard }}）
          </template>
        </div>
      </div>
    </div>
  </section>`,
};
