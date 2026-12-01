<template>
  <el-dialog
    :model-value="modelValue"
    title="加入合集"
    width="min(440px, 92vw)"
    @open="load"
    @close="emit('update:modelValue', false)"
  >
    <button type="button" class="pick-btn" @click="openPicker">
      <template v-if="selected">
        <LazyCover
          v-if="selected.cover_node_id && selected.cover_rel_path"
          class="pick-cover"
          :src="coverThumbUrl(selected.cover_node_id, selected.cover_rel_path)"
        />
        <span v-else class="pick-cover placeholder">无封面</span>
        <span class="pick-text">
          <span class="pick-name">{{ selected.name }}</span>
          <span class="pick-sub">{{ selected.chapter_count }} 话 · {{ selected.image_count }} 张</span>
        </span>
        <el-icon class="pick-clear" @click.stop="selectedId = null"><Close /></el-icon>
      </template>
      <span v-else>加入已有合集</span>
    </button>
    <el-input v-model="newName" maxlength="200" placeholder="或填写新合集名称" style="margin-top: 12px" />
    <template #footer>
      <el-button @click="emit('update:modelValue', false)">取消</el-button>
      <el-button type="primary" :disabled="!canSubmit" :loading="saving" @click="confirm">加入</el-button>
    </template>
  </el-dialog>

  <el-dialog v-model="pickerOpen" title="选择合集" width="min(520px, 92vw)" append-to-body @open="resetPicker">
    <el-input v-model="keyword" clearable placeholder="搜索合集" />
    <div class="list" @scroll="onScroll">
      <button
        v-for="item in visible"
        :key="item.id"
        type="button"
        class="row"
        :class="{ active: item.id === selectedId }"
        @click="pick(item.id)"
      >
        <LazyCover
          v-if="item.cover_node_id && item.cover_rel_path"
          class="row-cover"
          :src="coverThumbUrl(item.cover_node_id, item.cover_rel_path)"
        />
        <span v-else class="row-cover placeholder">无封面</span>
        <span class="row-text">
          <span class="row-name">{{ item.name }}</span>
          <span class="row-sub">{{ item.chapter_count }} 话 · {{ item.image_count }} 张</span>
        </span>
      </button>
      <p v-if="!matched.length" class="empty">无匹配合集</p>
      <p v-else-if="visible.length < matched.length" class="more">下拉显示更多</p>
    </div>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Close } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { addCollectionChapters, createCollection, fetchCollections } from '@/api/collections'
import { apiErrorMessage } from '@/api/http'
import { coverThumbUrl } from '@/api/nodes'
import LazyCover from '@/components/LazyCover.vue'
import type { CollectionSummary } from '@/types/collection'

const PAGE = 10

const props = defineProps<{ modelValue: boolean; nodeIds: number[] }>()
const emit = defineEmits<{ 'update:modelValue': [boolean]; done: [] }>()

const items = ref<CollectionSummary[]>([])
const selectedId = ref<number | null>(null)
const newName = ref('')
const saving = ref(false)
const pickerOpen = ref(false)
const keyword = ref('')
const shown = ref(PAGE)

const selected = computed(() => items.value.find((item) => item.id === selectedId.value) ?? null)
const canSubmit = computed(() => Boolean(newName.value.trim() || selectedId.value))
const matched = computed(() => {
  const q = keyword.value.trim().toLowerCase()
  if (!q) return items.value
  return items.value.filter((item) => item.name.toLowerCase().includes(q))
})
const visible = computed(() => matched.value.slice(0, shown.value))

watch(keyword, () => {
  shown.value = PAGE
})

watch(
  () => props.modelValue,
  (open) => {
    if (!open) pickerOpen.value = false
  },
)

const load = async () => {
  selectedId.value = null
  newName.value = ''
  items.value = (await fetchCollections()).data
}

const openPicker = () => {
  pickerOpen.value = true
}

const resetPicker = () => {
  keyword.value = ''
  shown.value = PAGE
}

const onScroll = (event: Event) => {
  const el = event.currentTarget as HTMLElement
  if (shown.value >= matched.value.length) return
  if (el.scrollTop + el.clientHeight < el.scrollHeight - 24) return
  shown.value += PAGE
}

const pick = (id: number) => {
  selectedId.value = id
  pickerOpen.value = false
}

const confirm = async () => {
  saving.value = true
  try {
    let id = selectedId.value
    const name = newName.value.trim()
    if (name) id = (await createCollection(name)).data.id
    if (id == null) return
    const { data } = await addCollectionChapters(id, props.nodeIds)
    ElMessage.success(data.skipped ? `已加入 ${data.added} 话，跳过 ${data.skipped}` : `已加入 ${data.added} 话`)
    emit('done')
    emit('update:modelValue', false)
  } catch (err) {
    ElMessage.error(apiErrorMessage(err, '加入失败'))
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.pick-btn,
.row {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  border: 1px solid var(--app-border);
  border-radius: 8px;
  background: var(--app-surface);
  color: var(--app-text);
  text-align: left;
  cursor: pointer;
}

.pick-btn {
  min-height: 72px;
  padding: 8px 12px;
}

.pick-btn:hover,
.row:hover,
.row.active {
  border-color: var(--el-color-primary);
}

.pick-cover,
.row-cover {
  flex: 0 0 72px;
  width: 72px;
  height: 96px;
  border-radius: 6px;
  overflow: hidden;
  background: var(--app-cover-bg);
}

.pick-cover :deep(.cover),
.row-cover :deep(.cover),
.placeholder {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.placeholder {
  display: grid;
  place-items: center;
  color: var(--app-text-muted);
  font-size: 12px;
}

.pick-text,
.row-text {
  display: flex;
  flex-direction: column;
  min-width: 0;
  gap: 2px;
}

.pick-name,
.row-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-weight: 600;
}

.pick-sub,
.row-sub,
.more,
.empty {
  color: var(--app-text-muted);
  font-size: 12px;
}

.pick-clear {
  margin-left: auto;
  color: var(--app-text-muted);
}

.list {
  max-height: 520px;
  margin-top: 12px;
  overflow: auto;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.row {
  padding: 8px;
}

.more,
.empty {
  margin: 0;
  text-align: center;
}
</style>
