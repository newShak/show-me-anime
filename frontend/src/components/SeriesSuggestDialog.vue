<template>
  <el-dialog
    :model-value="modelValue"
    title="扫描系列"
    width="min(720px, 92vw)"
    @close="emit('update:modelValue', false)"
  >
    <el-skeleton v-if="loading || !loaded" :rows="4" animated />
    <el-empty v-else-if="!items.length" description="没有可标为系列的目录" />
    <div v-else class="list">
      <p class="hint">只列出还没打标、并且子文件夹像章节的目录。关掉窗口不会写入。</p>
      <div v-for="item in items" :key="item.node_id" class="row">
        <el-checkbox
          :model-value="picked.has(item.node_id)"
          @change="(value: boolean | string | number) => setPicked(item.node_id, Boolean(value))"
        />
        <span class="name" :title="item.name">{{ item.name }}</span>
        <span class="path" :title="item.path">{{ item.path }}</span>
        <span class="chapters" :title="item.chapter_names.join('、')">
          {{ item.chapter_count }} 话 · {{ previewNames(item) }}
        </span>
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
import { ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { applySeriesMarks, fetchSeriesSuggestions } from '@/api/nodes'
import { apiErrorMessage } from '@/api/http'
import type { SeriesMark, SeriesSuggestion } from '@/types/node'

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

const previewNames = (item: SeriesSuggestion) => {
  const text = item.chapter_names.join('、')
  return item.chapter_count > item.chapter_names.length ? `${text} 等` : text
}

const setPicked = (id: number, on: boolean) => {
  const next = new Set(picked.value)
  if (on) next.add(id)
  else next.delete(id)
  picked.value = next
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
.hint {
  margin: 0 0 12px;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 420px;
  overflow: auto;
}

.row {
  display: grid;
  grid-template-columns: auto minmax(80px, 140px) minmax(120px, 1fr);
  gap: 8px 12px;
  align-items: center;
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

.chapters {
  grid-column: 2 / -1;
}
</style>
