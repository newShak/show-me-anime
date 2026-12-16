<template>
  <div v-if="matches.length" class="series-paths">
    <span class="label">可能属于</span>
    <button
      v-for="item in matches"
      :key="item.node_id"
      type="button"
      class="match"
      @click="emit('pick', item.path)"
    >
      「{{ nodeLabel(item) }}」（{{ item.path }}）
    </button>
  </div>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import { suggestSeriesPaths } from '@/api/download'
import type { SeriesPathMatch } from '@/types/download'
import { nodeLabel } from '@/utils/nodeLabel'

const props = defineProps<{ titles: string[] }>()
const emit = defineEmits<{ pick: [path: string] }>()

const matches = ref<SeriesPathMatch[]>([])

watch(
  () => props.titles.join('\n'),
  async () => {
    const titles = props.titles.map((title) => title.trim()).filter(Boolean)
    if (!titles.length) {
      matches.value = []
      return
    }
    try {
      const { data } = await suggestSeriesPaths(titles)
      matches.value = data.matches
    } catch {
      matches.value = []
    }
  },
  { immediate: true },
)
</script>

<style scoped>
.series-paths {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 8px;
  margin-top: 8px;
  align-items: center;
}

.label {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.match {
  border: 0;
  background: transparent;
  color: var(--el-color-primary);
  cursor: pointer;
  padding: 0;
  font-size: 13px;
  text-align: left;
}
</style>
