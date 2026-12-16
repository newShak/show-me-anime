<template>
  <div class="page">
    <el-skeleton v-if="loading" :rows="5" animated />
    <template v-else-if="detail">
      <header class="head">
        <div>
          <el-button text @click="router.push('/collections')">← 合集</el-button>
          <h1>{{ detail.name }}</h1>
          <p>{{ detail.chapter_count }} 话 · {{ detail.image_count }} 张</p>
        </div>
        <div class="head-actions">
          <el-button @click="suggestOpen = true">搜集未分组</el-button>
          <el-button @click="editOpen = true">编辑</el-button>
          <el-button type="danger" plain @click="onDelete">删除合集</el-button>
        </div>
      </header>

      <el-empty v-if="!detail.chapters.length" description="合集里还没有章节" />
      <template v-else>
        <div class="batch-bar">
          <el-button text size="small" @click="toggleSelectMode">{{ selectMode ? '取消' : '选择' }}</el-button>
          <template v-if="selectMode">
            <el-button text size="small" @click="toggleSelectAll">{{ allSelected ? '取消全选' : '全选' }}</el-button>
            <el-button text size="small" :disabled="!selectedIds.length" @click="onBatchRemove">
              移出{{ selectedIds.length ? ` (${selectedIds.length})` : '' }}
            </el-button>
            <el-button text size="small" :disabled="!selectedIds.length" @click="openTagPicker(orderedSelectedIds)">
              标签{{ selectedIds.length ? ` (${selectedIds.length})` : '' }}
            </el-button>
            <el-button text size="small" :disabled="!selectedIds.length" @click="openMovePicker(orderedSelectedIds)">
              移动{{ selectedIds.length ? ` (${selectedIds.length})` : '' }}
            </el-button>
            <el-button text size="small" :disabled="!selectedIds.length" @click="openJoin(orderedSelectedIds)">
              加入合集{{ selectedIds.length ? ` (${selectedIds.length})` : '' }}
            </el-button>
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
          </template>
        </div>
        <p class="drag-hint">{{ selectMode ? '点击章节可多选' : '按住章节拖动可调整顺序' }}</p>
        <div ref="chaptersRef" class="chapters">
          <article
            v-for="(chapter, index) in detail.chapters"
            :key="chapter.node_id"
            class="chapter"
            :class="{
              active: chapter.node_id === activeId,
              selected: selectMode && selectedIds.includes(chapter.node_id),
              dragging: dragFrom === index,
              over: dragOver === index && dragFrom !== index,
            }"
            :data-chapter-index="index"
            @click="onChapterClick(chapter.node_id)"
            @pointerdown="onChapterPointerDown(index, $event)"
            @pointermove="onChapterPointerMove"
            @pointerup="onChapterPointerUp"
            @pointercancel="onChapterPointerUp"
          >
            <el-checkbox
              v-if="selectMode"
              class="check"
              :model-value="selectedIds.includes(chapter.node_id)"
              @pointerdown.stop
              @click.stop
              @change="toggleSelect(chapter.node_id)"
            />
            <div class="chapter-cover">
              <LazyCover
                v-if="chapter.cover_rel_path"
                :src="coverThumbUrl(chapter.node_id, chapter.cover_rel_path)"
              />
              <div v-else class="placeholder">无封面</div>
            </div>
            <div class="chapter-meta">
              <strong class="card-title" :title="chapter.name">{{ nodeLabel(chapter) }}</strong>
              <span>{{ chapter.image_count }} 张</span>
            </div>
            <div class="chapter-actions" @pointerdown.stop @click.stop>
              <el-button text size="small" @click="readChapter(chapter.node_id)">阅读</el-button>
              <el-button text size="small" @click="openAlbum(chapter.node_id)">相册</el-button>
              <el-button text size="small" @click="removeChapter(chapter.node_id)">移出</el-button>
              <el-button text size="small" type="danger" @click="deleteChapter(chapter.node_id, nodeLabel(chapter))">删除</el-button>
            </div>
          </article>
        </div>

        <section class="preview">
          <div class="preview-bar">
            <h2 class="card-title" :title="activeChapter?.name">{{ activeChapter ? nodeLabel(activeChapter) : '' }}</h2>
            <el-button :disabled="allVisible" @click="visibleCount += PREVIEW_PAGE">更多</el-button>
            <el-button :disabled="allVisible" @click="visibleCount = images.length">全部预览</el-button>
            <el-button v-if="activeId != null" type="primary" @click="readChapter(activeId)">阅读此话</el-button>
          </div>
          <ImageGrid :node-id="activeId ?? 0" :images="visibleImages" @open="openAt" />
        </section>
      </template>
      <CollectionEditDialog v-model="editOpen" :detail="detail" @saved="load" />
      <CollectionSuggestDialog
        v-model="suggestOpen"
        mode="gather"
        :collection-id="detail.id"
        @done="load"
      />
      <TagPickerDialog
        v-model="tagPickerOpen"
        :all-tags="allTags"
        :existing-tags="tagPickerExistingTags"
        :exclude-tag-ids="tagPickerExcludeIds"
        :title="tagPickerTitle"
        :submitting="tagPickerSubmitting"
        @confirm="onTagPickerConfirm"
        @remove="onTagPickerRemove"
        @tag-created="onTagCreated"
      />
      <CollectionJoinDialog v-model="joinOpen" :node-ids="joinNodeIds" />
      <NodeMoveDialog
        v-model="movePickerOpen"
        :title="movePickerTitle"
        :exclude-paths="moveExcludePaths"
        :submitting="moving"
        @confirm="onMoveConfirm"
      />
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import CollectionEditDialog from '@/components/CollectionEditDialog.vue'
import CollectionJoinDialog from '@/components/CollectionJoinDialog.vue'
import CollectionSuggestDialog from '@/components/CollectionSuggestDialog.vue'
import ImageGrid from '@/components/ImageGrid.vue'
import LazyCover from '@/components/LazyCover.vue'
import NodeMoveDialog from '@/components/NodeMoveDialog.vue'
import TagPickerDialog from '@/components/TagPickerDialog.vue'
import {
  deleteCollection,
  fetchCollection,
  removeCollectionChapter,
  reorderCollectionChapters,
} from '@/api/collections'
import { apiErrorMessage } from '@/api/http'
import { coverThumbUrl, deleteNodes, fetchNodeImages, fetchNodesBatch, fetchProgress, moveNodes } from '@/api/nodes'
import { batchAddNodeTags, fetchNodesTags, fetchTags, removeNodeTag } from '@/api/tags'
import { collectionPageScrollId, hasPageScroll, restorePageScroll, savePageScroll } from '@/composables/usePageScroll'
import type { CollectionDetail } from '@/types/collection'
import { nodeLabel } from '@/utils/nodeLabel'
import type { ImageItem } from '@/types/node'
import type { TagItem } from '@/types/tag'

const PREVIEW_PAGE = 10

const route = useRoute()
const router = useRouter()
const detail = ref<CollectionDetail | null>(null)
const loading = ref(false)
const editOpen = ref(false)
const suggestOpen = ref(false)
const activeId = ref<number | null>(null)
const images = ref<ImageItem[]>([])
const visibleCount = ref(PREVIEW_PAGE)
const dragFrom = ref<number | null>(null)
const dragOver = ref<number | null>(null)
const chaptersRef = ref<HTMLElement | null>(null)
const selectMode = ref(false)
const selectedIds = ref<number[]>([])
const deleting = ref(false)
const allTags = ref<TagItem[]>([])
const nodeTagsMap = ref<Record<number, TagItem[]>>({})
const tagPickerOpen = ref(false)
const tagPickerNodeIds = ref<number[]>([])
const tagPickerSubmitting = ref(false)
const movePickerOpen = ref(false)
const moveNodeIds = ref<number[]>([])
const moveExcludePaths = ref<string[]>([])
const moving = ref(false)
const joinOpen = ref(false)
const joinNodeIds = ref<number[]>([])
let previewSeq = 0
let dragMoved = false
let dragOriginX = 0
let dragOriginY = 0

const collectionId = computed(() => Number(route.params.id))
const scrollId = () => collectionPageScrollId(collectionId.value)
const activeKey = () => `collection-active:${collectionId.value}`
const stripKey = () => `collection-strip:${collectionId.value}`
const orderedSelectedIds = computed(() => {
  const picked = new Set(selectedIds.value)
  return (detail.value?.chapters ?? []).filter((item) => picked.has(item.node_id)).map((item) => item.node_id)
})
const allSelected = computed(() => {
  const chapters = detail.value?.chapters ?? []
  return chapters.length > 0 && chapters.every((item) => selectedIds.value.includes(item.node_id))
})
const tagPickerTitle = computed(() =>
  tagPickerNodeIds.value.length > 1 ? `批量标签（${tagPickerNodeIds.value.length} 项）` : '标签',
)
const movePickerTitle = computed(() => (moveNodeIds.value.length > 1 ? `移动 ${moveNodeIds.value.length} 项到` : '移动到'))
const tagPickerExistingTags = computed(() => {
  const seen = new Map<number, TagItem>()
  for (const id of tagPickerNodeIds.value) {
    for (const tag of nodeTagsMap.value[id] ?? []) seen.set(tag.id, tag)
  }
  return [...seen.values()].sort((a, b) => a.name.localeCompare(b.name))
})
const tagPickerExcludeIds = computed(() => {
  const ids = tagPickerNodeIds.value
  if (!ids.length) return []
  if (ids.length === 1) return (nodeTagsMap.value[ids[0]] ?? []).map((tag) => tag.id)
  const tagSets = ids.map((id) => new Set((nodeTagsMap.value[id] ?? []).map((tag) => tag.id)))
  return [...tagSets[0]].filter((tagId) => tagSets.every((set) => set.has(tagId)))
})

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
  const ids = detail.value?.chapters.map((item) => item.node_id) ?? []
  selectedIds.value = allSelected.value ? [] : ids
}

const onChapterClick = (nodeId: number) => {
  if (selectMode.value) toggleSelect(nodeId)
}

const pruneSelection = () => {
  const ids = new Set(detail.value?.chapters.map((item) => item.node_id) ?? [])
  selectedIds.value = selectedIds.value.filter((id) => ids.has(id))
  if (!selectedIds.value.length) selectMode.value = false
}
const activeChapter = computed(() => detail.value?.chapters.find((item) => item.node_id === activeId.value))
const visibleImages = computed(() => images.value.slice(0, visibleCount.value))
const allVisible = computed(() => visibleCount.value >= images.value.length)

const goReader = (nodeId: number, page: number) => {
  activeId.value = nodeId
  router.push({ path: `/reader/${nodeId}`, query: { page: String(page), mode: 'scroll' } })
}

const openAlbum = (nodeId: number) => {
  router.push(`/browse/${nodeId}`)
}

const preferredChapter = (chapters: CollectionDetail['chapters']) => {
  if (activeId.value != null && chapters.some((item) => item.node_id === activeId.value)) return activeId.value
  const raw = sessionStorage.getItem(activeKey())
  sessionStorage.removeItem(activeKey())
  const saved = raw != null ? Number(raw) : null
  if (saved != null && chapters.some((item) => item.node_id === saved)) return saved
  return chapters[0]?.node_id ?? null
}

const restoreVisit = async (restoreScroll: boolean, stripLeft: number | null) => {
  if (restoreScroll) await restorePageScroll(scrollId())
  if (stripLeft == null) return
  await nextTick()
  if (chaptersRef.value) chaptersRef.value.scrollLeft = stripLeft
}

const load = async () => {
  const restoreScroll = hasPageScroll(scrollId())
  const stripRaw = sessionStorage.getItem(stripKey())
  sessionStorage.removeItem(stripKey())
  const stripLeft = stripRaw != null ? Number(stripRaw) : null
  loading.value = true
  try {
    detail.value = (await fetchCollection(collectionId.value)).data
    pruneSelection()
    const chapterId = preferredChapter(detail.value.chapters)
    if (chapterId == null) {
      activeId.value = null
      images.value = []
    } else {
      await selectChapter(chapterId)
    }
  } catch (err) {
    ElMessage.error(apiErrorMessage(err, '合集加载失败'))
  } finally {
    loading.value = false
  }
  await restoreVisit(restoreScroll, stripLeft)
}

onBeforeRouteLeave(() => {
  savePageScroll(scrollId())
  if (chaptersRef.value) sessionStorage.setItem(stripKey(), String(chaptersRef.value.scrollLeft))
  if (activeId.value != null) sessionStorage.setItem(activeKey(), String(activeId.value))
})

const selectChapter = async (nodeId: number) => {
  const seq = ++previewSeq
  activeId.value = nodeId
  visibleCount.value = PREVIEW_PAGE
  const { data } = await fetchNodeImages(nodeId)
  if (seq !== previewSeq) return
  images.value = data.items
}

const reorderTo = async (from: number, to: number) => {
  if (!detail.value || from === to) return
  const chapters = [...detail.value.chapters]
  const [moved] = chapters.splice(from, 1)
  chapters.splice(to, 0, moved)
  const previous = detail.value
  detail.value = { ...detail.value, chapters }
  try {
    detail.value = (await reorderCollectionChapters(previous.id, chapters.map((item) => item.node_id))).data
  } catch (err) {
    detail.value = previous
    ElMessage.error(apiErrorMessage(err, '排序失败'))
  }
}

const onChapterPointerDown = (index: number, event: PointerEvent) => {
  if (selectMode.value) return
  if ((event.target as HTMLElement).closest('button, .el-checkbox')) return
  dragFrom.value = index
  dragOver.value = index
  dragMoved = false
  dragOriginX = event.clientX
  dragOriginY = event.clientY
  ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
}

const onChapterPointerMove = (event: PointerEvent) => {
  if (dragFrom.value == null) return
  if (Math.abs(event.clientX - dragOriginX) > 4 || Math.abs(event.clientY - dragOriginY) > 4) {
    dragMoved = true
    event.preventDefault()
  }
  const card = (event.target as HTMLElement).ownerDocument
    .elementFromPoint(event.clientX, event.clientY)
    ?.closest<HTMLElement>('[data-chapter-index]')
  if (!card) return
  const index = Number(card.dataset.chapterIndex)
  if (!Number.isNaN(index)) dragOver.value = index
}

const onChapterPointerUp = async () => {
  const from = dragFrom.value
  const to = dragOver.value
  const moved = dragMoved
  dragFrom.value = null
  dragOver.value = null
  if (from == null || !detail.value) return
  if (!moved) {
    const chapter = detail.value.chapters[from]
    if (chapter) await selectChapter(chapter.node_id)
    return
  }
  if (to == null) return
  await reorderTo(from, to)
}

const deleteChapter = async (nodeId: number, name: string) => {
  if (!detail.value) return
  try {
    await ElMessageBox.confirm(
      `删除「${name}」？磁盘上的文件会被永久删除，并从合集中移除。`,
      '删除源文件',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  try {
    const { data } = await deleteNodes([nodeId])
    if (data.errors.length) {
      ElMessage.error(data.errors.join('; '))
      return
    }
    ElMessage.success('已删除')
    const wasActive = activeId.value === nodeId
    detail.value = (await fetchCollection(detail.value.id)).data
    if (!wasActive) return
    const first = detail.value.chapters[0]
    if (first) await selectChapter(first.node_id)
    else {
      activeId.value = null
      images.value = []
    }
  } catch (err) {
    ElMessage.error(apiErrorMessage(err, '删除失败'))
  }
}

const removeChapter = async (nodeId: number) => {
  if (!detail.value) return
  try {
    await ElMessageBox.confirm('从合集移出这一话？相册文件会保留。', '移出章节')
    detail.value = (await removeCollectionChapter(detail.value.id, nodeId)).data
    if (activeId.value === nodeId) {
      const first = detail.value.chapters[0]
      if (first) await selectChapter(first.node_id)
      else {
        activeId.value = null
        images.value = []
      }
    }
  } catch (err) {
    if (err === 'cancel' || err === 'close') return
    ElMessage.error(apiErrorMessage(err, '移出失败'))
  }
}

const openJoin = (ids: number[]) => {
  joinNodeIds.value = ids
  joinOpen.value = true
}

const openTagPicker = async (ids: number[]) => {
  tagPickerNodeIds.value = ids
  if (!allTags.value.length) allTags.value = (await fetchTags()).data
  const { data } = await fetchNodesTags(ids)
  const next = { ...nodeTagsMap.value }
  for (const group of data) next[group.node_id] = group.tags
  nodeTagsMap.value = next
  tagPickerOpen.value = true
}

const onTagCreated = (tag: TagItem) => {
  if (!allTags.value.some((item) => item.id === tag.id)) {
    allTags.value = [...allTags.value, tag].sort((a, b) => a.name.localeCompare(b.name))
  }
}

const refreshNodeTags = async (ids: number[]) => {
  if (!ids.length) return
  const { data } = await fetchNodesTags(ids)
  const next = { ...nodeTagsMap.value }
  for (const group of data) next[group.node_id] = group.tags
  nodeTagsMap.value = next
}

const onTagPickerConfirm = async (tagIds: number[]) => {
  if (!tagPickerNodeIds.value.length || !tagIds.length) return
  tagPickerSubmitting.value = true
  try {
    const { data } = await batchAddNodeTags(tagPickerNodeIds.value, tagIds)
    const count = tagPickerNodeIds.value.length
    ElMessage.success(count > 1 ? `已为 ${data.updated} 个相册添加标签` : '已添加标签')
    const ids = [...tagPickerNodeIds.value]
    tagPickerOpen.value = false
    tagPickerNodeIds.value = []
    await refreshNodeTags(ids)
  } catch {
    ElMessage.error('添加标签失败')
  } finally {
    tagPickerSubmitting.value = false
  }
}

const onTagPickerRemove = async (tagId: number) => {
  const nodeIds = tagPickerNodeIds.value.filter((id) => (nodeTagsMap.value[id] ?? []).some((tag) => tag.id === tagId))
  if (!nodeIds.length) return
  try {
    await Promise.all(nodeIds.map((id) => removeNodeTag(id, tagId)))
    await refreshNodeTags(nodeIds)
    ElMessage.success('已移除标签')
  } catch {
    ElMessage.error('移除标签失败')
  }
}

const openMovePicker = async (ids: number[]) => {
  moveNodeIds.value = ids
  moveExcludePaths.value = (await fetchNodesBatch(ids)).data.map((node) => node.path)
  movePickerOpen.value = true
}

const onMoveConfirm = async (targetParentId: number | null) => {
  if (!moveNodeIds.value.length) return
  moving.value = true
  try {
    const ids = [...moveNodeIds.value]
    const { data } = await moveNodes({ ids, target_parent_id: targetParentId })
    if (data.errors.length) {
      ElMessage.warning(data.moved > 0 ? `已移动 ${data.moved} 项，部分失败：${data.errors.join('; ')}` : data.errors.join('; '))
    } else {
      ElMessage.success(`已移动 ${data.moved} 项`)
    }
    movePickerOpen.value = false
    moveNodeIds.value = []
    if (data.moved > 0) {
      selectedIds.value = []
      selectMode.value = false
      await load()
    }
  } catch {
    ElMessage.error('移动失败')
  } finally {
    moving.value = false
  }
}

const onBatchRemove = async () => {
  if (!detail.value || !orderedSelectedIds.value.length) return
  const ids = [...orderedSelectedIds.value]
  try {
    await ElMessageBox.confirm(`从合集移出 ${ids.length} 话？相册文件会保留。`, '移出章节')
    let next = detail.value
    for (const nodeId of ids) next = (await removeCollectionChapter(next.id, nodeId)).data
    detail.value = next
    selectedIds.value = []
    selectMode.value = false
    const chapterId = preferredChapter(next.chapters)
    if (chapterId == null) {
      activeId.value = null
      images.value = []
      return
    }
    if (chapterId !== activeId.value) await selectChapter(chapterId)
  } catch (err) {
    if (err === 'cancel' || err === 'close') return
    ElMessage.error(apiErrorMessage(err, '移出失败'))
  }
}

const onBatchDelete = async () => {
  if (!orderedSelectedIds.value.length) return
  const ids = [...orderedSelectedIds.value]
  const names = (detail.value?.chapters ?? []).filter((item) => ids.includes(item.node_id)).map((item) => nodeLabel(item))
  try {
    await ElMessageBox.confirm(
      `确定删除 ${names.length} 个相册？\n\n${names.join('、')}\n\n磁盘上的文件夹将被永久删除。`,
      '删除确认',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  deleting.value = true
  try {
    const { data } = await deleteNodes(ids)
    if (data.errors.length) ElMessage.warning(`已删除 ${data.deleted} 项，部分失败：${data.errors.join('; ')}`)
    else ElMessage.success(`已删除 ${data.deleted} 项`)
    selectedIds.value = []
    selectMode.value = false
    await load()
  } catch {
    ElMessage.error('删除失败')
  } finally {
    deleting.value = false
  }
}

const readChapter = async (nodeId: number) => {
  const [{ data: progress }, { data: imageList }] = await Promise.all([
    fetchProgress(nodeId),
    fetchNodeImages(nodeId),
  ])
  const page = progress.page_index
  if (page <= 0 || page >= imageList.total) {
    goReader(nodeId, 0)
    return
  }
  try {
    await ElMessageBox.confirm(`上次阅读至第 ${page + 1} / ${imageList.total} 页`, '开始阅读', {
      confirmButtonText: `从进度继续（第 ${page + 1} 页）`,
      cancelButtonText: '从头开始',
      distinguishCancelAndClose: true,
    })
    goReader(nodeId, page)
  } catch (action) {
    if (action === 'cancel') goReader(nodeId, 0)
  }
}

const openAt = (page: number) => {
  if (activeId.value == null) return
  goReader(activeId.value, page)
}

const onDelete = async () => {
  if (!detail.value) return
  try {
    await ElMessageBox.confirm(`删除合集「${detail.value.name}」？相册文件会保留。`, '删除合集', {
      type: 'warning',
    })
    await deleteCollection(detail.value.id)
    router.push('/collections')
  } catch (err) {
    if (err === 'cancel' || err === 'close') return
    ElMessage.error(apiErrorMessage(err, '删除失败'))
  }
}

watch(collectionId, load, { immediate: true })
</script>

<style scoped>
.page {
  padding: 24px;
}
.head,
.head-actions,
.preview-bar,
.chapter-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.head {
  justify-content: space-between;
  margin-bottom: 20px;
}
.head h1,
.preview-bar h2 {
  margin: 0;
}
.head p {
  margin: 4px 0 0;
  color: var(--app-text-muted);
}
.batch-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  margin-bottom: 8px;
}
.drag-hint {
  margin: 0 0 8px;
  color: var(--app-text-muted);
  font-size: 12px;
}
.chapters {
  display: flex;
  gap: 12px;
  overflow-x: auto;
  padding-bottom: 8px;
}
.chapter {
  position: relative;
  display: flex;
  flex: 0 0 180px;
  flex-direction: column;
  overflow: hidden;
  cursor: grab;
  touch-action: pan-x;
  border: 1px solid var(--app-border);
  border-radius: 10px;
  background: var(--app-surface);
  box-shadow: var(--app-card-shadow);
  user-select: none;
}
.chapter.dragging {
  opacity: 0.45;
  touch-action: none;
}
.chapter.active,
.chapter.over,
.chapter.selected {
  border-color: var(--el-color-primary);
  box-shadow: 0 0 0 1px var(--el-color-primary);
}
.check {
  position: absolute;
  top: 10px;
  left: 10px;
  z-index: 2;
}
.chapter-cover {
  background: var(--app-cover-bg);
}
.chapter-cover :deep(.cover),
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
.chapter-meta {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 4px;
  padding: 10px 10px 0;
}
.chapter-meta strong {
  font-size: 13px;
}
.chapter-meta span,
.chapter-actions {
  color: var(--app-text-muted);
  font-size: 12px;
}
.chapter-actions {
  flex-wrap: wrap;
  justify-content: flex-end;
  margin-top: 8px;
  padding: 2px 4px;
  border-top: 1px solid var(--app-border);
}
.chapter-actions :deep(.el-button) {
  margin: 0;
  padding: 4px 6px;
}
.preview-bar h2 {
  flex: 1;
  min-width: 0;
}
.preview {
  margin-top: 20px;
}
.preview-bar {
  margin-bottom: 12px;
}
</style>
