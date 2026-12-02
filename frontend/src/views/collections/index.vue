<template>
  <div class="page">
    <header class="head">
      <h1>合集</h1>
      <div class="head-actions">
        <el-button v-if="items.length" text @click="toggleSelectMode">{{ selectMode ? '取消' : '选择' }}</el-button>
        <el-button type="danger" plain :disabled="loading || !items.length" @click="onDeleteAll">
          删除所有合集
        </el-button>
        <el-button @click="suggestOpen = true">整理未分组</el-button>
        <el-button type="primary" @click="onCreate">新建合集</el-button>
      </div>
    </header>
    <el-input v-model="keyword" clearable placeholder="搜索合集名称" class="search" />
    <div v-if="selectMode && visibleItems.length" class="batch-bar">
      <el-button text size="small" @click="toggleSelectAll">{{ allSelected ? '取消全选' : '全选' }}</el-button>
      <el-button
        text
        size="small"
        type="danger"
        :disabled="!selectedIds.length"
        :loading="deleting"
        @click="onBatchDelete"
      >
        删除{{ selectedIds.length ? ` (${selectedIds.length})` : '' }}
      </el-button>
    </div>
    <el-skeleton v-if="loading" :rows="4" animated />
    <div v-else-if="visibleItems.length" class="grid">
      <article
        v-for="item in visibleItems"
        :key="item.id"
        class="card"
        :class="{ selected: selectMode && selectedIds.includes(item.id) }"
        @click="onCardClick(item.id)"
      >
        <el-checkbox
          v-if="selectMode"
          class="check"
          :model-value="selectedIds.includes(item.id)"
          @click.stop
          @change="toggleSelect(item.id)"
        />
        <div class="cover-wrap">
          <LazyCover
            v-if="item.cover_node_id && item.cover_rel_path"
            :src="coverThumbUrl(item.cover_node_id, item.cover_rel_path)"
          />
          <div v-else class="placeholder">无封面</div>
        </div>
        <div class="meta">
          <div class="name card-title" :title="item.name">{{ item.name }}</div>
          <div class="sub">{{ item.chapter_count }} 话 · {{ item.image_count }} 张</div>
        </div>
        <div class="actions">
          <el-button text size="small" @click.stop="onEdit(item.id)">编辑</el-button>
          <el-button text size="small" type="danger" @click.stop="onDelete(item)">删除</el-button>
        </div>
      </article>
    </div>
    <el-empty v-else :description="items.length ? '无匹配合集' : '还没有合集'" />
    <CollectionEditDialog v-model="editOpen" :detail="editing" @saved="load" />
    <CollectionSuggestDialog v-model="suggestOpen" mode="organize" @done="load" />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { onBeforeRouteLeave, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import CollectionEditDialog from '@/components/CollectionEditDialog.vue'
import CollectionSuggestDialog from '@/components/CollectionSuggestDialog.vue'
import LazyCover from '@/components/LazyCover.vue'
import {
  createCollection,
  deleteAllCollections,
  deleteCollection,
  fetchCollection,
  fetchCollections,
} from '@/api/collections'
import { apiErrorMessage } from '@/api/http'
import { coverThumbUrl } from '@/api/nodes'
import { restorePageScroll, savePageScroll } from '@/composables/usePageScroll'
import type { CollectionDetail, CollectionSummary } from '@/types/collection'

const DELETE_ALL_CONFIRM = '确定全部删除'
const COLLECTIONS_SCROLL = 'collections'

const router = useRouter()
const items = ref<CollectionSummary[]>([])
const keyword = ref('')
const loading = ref(false)
const visibleItems = computed(() => {
  const q = keyword.value.trim().toLowerCase()
  if (!q) return items.value
  return items.value.filter((item) => item.name.toLowerCase().includes(q))
})
const editOpen = ref(false)
const suggestOpen = ref(false)
const editing = ref<CollectionDetail | null>(null)
const selectMode = ref(false)
const selectedIds = ref<number[]>([])
const deleting = ref(false)
const allSelected = computed(
  () => visibleItems.value.length > 0 && visibleItems.value.every((item) => selectedIds.value.includes(item.id)),
)

const toggleSelectMode = () => {
  selectMode.value = !selectMode.value
  if (!selectMode.value) selectedIds.value = []
}

const toggleSelect = (id: number) => {
  const set = new Set(selectedIds.value)
  if (set.has(id)) set.delete(id)
  else set.add(id)
  selectedIds.value = [...set]
}

const toggleSelectAll = () => {
  const visible = visibleItems.value.map((item) => item.id)
  if (allSelected.value) {
    const hide = new Set(visible)
    selectedIds.value = selectedIds.value.filter((id) => !hide.has(id))
    return
  }
  selectedIds.value = [...new Set([...selectedIds.value, ...visible])]
}

const onCardClick = (id: number) => {
  if (selectMode.value) toggleSelect(id)
  else open(id)
}

const load = async () => {
  loading.value = true
  try {
    items.value = (await fetchCollections()).data
  } catch (err) {
    ElMessage.error(apiErrorMessage(err, '合集加载失败'))
  } finally {
    loading.value = false
  }
  await restorePageScroll(COLLECTIONS_SCROLL)
}

onBeforeRouteLeave(() => {
  savePageScroll(COLLECTIONS_SCROLL)
})

const open = (id: number) => router.push(`/collections/${id}`)

const onCreate = async () => {
  try {
    const { value } = await ElMessageBox.prompt('合集名称', '新建合集', {
      inputPattern: /\S+/,
      inputErrorMessage: '名称不能为空',
    })
    await createCollection(value.trim())
    await load()
  } catch (err) {
    if (err === 'cancel' || err === 'close') return
    ElMessage.error(apiErrorMessage(err, '创建失败'))
  }
}

const onEdit = async (id: number) => {
  editing.value = (await fetchCollection(id)).data
  editOpen.value = true
}

const onDeleteAll = async () => {
  try {
    await ElMessageBox.prompt('将删除全部合集，相册文件会保留。请输入「确定全部删除」。', '删除所有合集', {
      type: 'warning',
      confirmButtonText: '删除',
      inputPlaceholder: DELETE_ALL_CONFIRM,
      inputValidator: (value) => (value === DELETE_ALL_CONFIRM ? true : '请输入确定全部删除'),
    })
    await deleteAllCollections()
    ElMessage.success('已删除全部合集')
    await load()
  } catch (err) {
    if (err === 'cancel' || err === 'close') return
    ElMessage.error(apiErrorMessage(err, '删除失败'))
  }
}

const onBatchDelete = async () => {
  const picked = items.value.filter((item) => selectedIds.value.includes(item.id))
  if (!picked.length) return
  try {
    await ElMessageBox.confirm(
      `删除 ${picked.length} 个合集？\n\n${picked.map((item) => item.name).join('、')}\n\n相册文件会保留。`,
      '删除合集',
      { type: 'warning', confirmButtonText: '删除' },
    )
    deleting.value = true
    for (const item of picked) await deleteCollection(item.id)
    selectedIds.value = []
    selectMode.value = false
    ElMessage.success(`已删除 ${picked.length} 个合集`)
    await load()
  } catch (err) {
    if (err === 'cancel' || err === 'close') return
    ElMessage.error(apiErrorMessage(err, '删除失败'))
    await load()
  } finally {
    deleting.value = false
  }
}

const onDelete = async (item: CollectionSummary) => {
  try {
    await ElMessageBox.confirm(`删除合集「${item.name}」？相册文件会保留。`, '删除合集', {
      type: 'warning',
    })
    await deleteCollection(item.id)
    await load()
  } catch (err) {
    if (err === 'cancel' || err === 'close') return
    ElMessage.error(apiErrorMessage(err, '删除失败'))
  }
}

onMounted(load)
</script>

<style scoped>
.page {
  padding: 24px;
}
.head,
.head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.head {
  justify-content: space-between;
  margin-bottom: 20px;
}
.head h1 {
  margin: 0;
  font-size: 22px;
}
.search {
  max-width: 360px;
  margin-bottom: 16px;
}
.batch-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  margin: -8px 0 12px;
}
.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(var(--grid-card-min), 180px), 1fr));
  gap: 16px;
}
.card {
  position: relative;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  cursor: pointer;
  border: 1px solid var(--app-border);
  border-radius: 10px;
  background: var(--app-surface);
  box-shadow: var(--app-card-shadow);
}
.card:hover {
  box-shadow: var(--app-card-shadow-hover);
}
.card.selected {
  border-color: var(--el-color-primary);
  box-shadow: 0 0 0 1px var(--el-color-primary);
}
.check {
  position: absolute;
  top: 10px;
  left: 10px;
  z-index: 2;
}
.cover-wrap {
  background: var(--app-cover-bg);
}
.cover-wrap :deep(.cover),
.placeholder {
  width: 100%;
  aspect-ratio: 3 / 4;
  object-fit: cover;
  background: var(--app-cover-bg);
}
.placeholder {
  display: grid;
  place-items: center;
  color: var(--app-text-muted);
}
.meta {
  padding: 12px 12px 0;
}
.name {
  font-weight: 600;
}
.sub {
  margin-top: 4px;
  color: var(--app-text-muted);
  font-size: 13px;
}
.actions {
  display: flex;
  justify-content: flex-end;
  margin-top: 8px;
  padding: 4px 8px;
  border-top: 1px solid var(--app-border);
}
</style>
