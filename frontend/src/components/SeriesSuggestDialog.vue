<template>
  <el-dialog
    :model-value="modelValue"
    title="扫描系列"
    width="min(860px, 94vw)"
    @close="emit('update:modelValue', false)"
  >
    <el-skeleton v-if="loading || !loaded" :rows="4" animated />
    <el-empty v-else-if="!items.length" description="没有可标为系列的目录" />
    <div v-else class="list">
      <div class="toolbar">
        <el-checkbox
          :model-value="allPicked"
          :indeterminate="somePicked"
          :disabled="writing"
          @change="(value: boolean | string | number) => toggleAll(Boolean(value))"
        >
          全选
        </el-checkbox>
        <p class="hint">封面是各话的前几张。关掉窗口不会写入。</p>
      </div>
      <div v-for="item in items" :key="item.node_id" class="row">
        <el-checkbox
          :model-value="picked.has(item.node_id)"
          @change="(value: boolean | string | number) => setPicked(item.node_id, Boolean(value))"
        />
        <div class="covers">
          <div v-for="cover in item.covers" :key="cover.node_id" class="thumb" :title="cover.name">
            <LazyCover :src="coverSrc(cover)" />
          </div>
          <span v-if="item.chapter_count > item.covers.length" class="more">
            +{{ item.chapter_count - item.covers.length }}
          </span>
        </div>
        <div class="meta">
          <div class="name" :title="item.path">{{ nodeLabel(item) }}</div>
          <div class="path" :title="item.path">{{ item.path }}</div>
          <div class="chapters" :title="item.chapter_names.join('、')">
            {{ item.chapter_count }} 话 · {{ previewNames(item) }}
          </div>
        </div>
      </div>
    </div>
    <template #footer>
      <el-button :disabled="!picked.size || writing" @click="submit('not_series', false)">选中的不是系列</el-button>
      <el-button :disabled="!picked.size || writing" @click="submit('series', false)">确认选中</el-button>
      <el-button type="primary" :disabled="!items.length || writing" @click="submit('series', true)">全部确认</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import LazyCover from '@/components/LazyCover.vue'
import { applySeriesMarks, coverThumbUrl, fetchSeriesSuggestions } from '@/api/nodes'
import { apiErrorMessage } from '@/api/http'
import type { SeriesMark, SeriesSuggestion, SeriesSuggestionCover } from '@/types/node'
import { nodeLabel } from '@/utils/nodeLabel'

const props = defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  done: []
}>()

const loading = ref(false)
const loaded = ref(false)
const writing = ref(false)
const items = ref<SeriesSuggestion[]>([])
const picked = ref(new Set<number>())

const allPicked = computed(
  () => items.value.length > 0 && items.value.every((item) => picked.value.has(item.node_id)),
)
const somePicked = computed(() => picked.value.size > 0 && !allPicked.value)

const previewNames = (item: SeriesSuggestion) => {
  const text = item.chapter_names.join('、')
  return item.chapter_count > item.chapter_names.length ? `${text} 等` : text
}

const coverSrc = (cover: SeriesSuggestionCover) =>
  cover.cover_rel_path ? coverThumbUrl(cover.node_id, cover.cover_rel_path) : ''

const setPicked = (id: number, on: boolean) => {
  const next = new Set(picked.value)
  if (on) next.add(id)
  else next.delete(id)
  picked.value = next
}

const toggleAll = (on: boolean) => {
  picked.value = on ? new Set(items.value.map((item) => item.node_id)) : new Set()
}

const load = async () => {
  loading.value = true
  loaded.value = false
  picked.value = new Set()
  try {
    const { data } = await fetchSeriesSuggestions()
    items.value = data.items
    loaded.value = true
  } catch (err) {
    items.value = []
    loaded.value = true
    ElMessage.error(apiErrorMessage(err, '扫描失败'))
  } finally {
    loading.value = false
  }
}

const submit = async (mark: SeriesMark, all: boolean) => {
  const ids = all ? items.value.map((item) => item.node_id) : [...picked.value]
  if (!ids.length || !mark) return
  writing.value = true
  try {
    const { data } = await applySeriesMarks(ids, mark)
    const label = mark === 'series' ? '已标为系列' : '已标为不是系列'
    ElMessage.success(`${label} ${data.updated} 个`)
    emit('update:modelValue', false)
    emit('done')
  } catch (err) {
    ElMessage.error(apiErrorMessage(err, '写入失败'))
  } finally {
    writing.value = false
  }
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) void load()
  },
)
</script>

<style scoped>
.toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
}

.hint {
  margin: 0;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.list {
  display: flex;
  flex-direction: column;
  gap: 12px;
  max-height: 62vh;
  overflow: auto;
}

.row {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 8px 12px;
  align-items: start;
}

.row > :deep(.el-checkbox) {
  grid-row: 1 / span 2;
  align-self: center;
}

.covers {
  display: flex;
  gap: 6px;
  align-items: center;
  min-width: 0;
  overflow: auto;
}

.thumb {
  width: 54px;
  flex: 0 0 54px;
  border-radius: 4px;
  overflow: hidden;
  background: var(--app-cover-bg);
}

.more {
  flex: 0 0 auto;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.meta {
  grid-column: 2;
  min-width: 0;
}

.name,
.path,
.chapters {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.path,
.chapters {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
</style>
