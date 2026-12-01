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
          <el-button @click="editOpen = true">编辑</el-button>
          <el-button type="danger" plain @click="onDelete">删除合集</el-button>
        </div>
      </header>

      <el-empty v-if="!detail.chapters.length" description="合集里还没有章节" />
      <template v-else>
        <p class="drag-hint">按住章节拖动可调整顺序</p>
        <div class="chapters">
          <article
            v-for="(chapter, index) in detail.chapters"
            :key="chapter.node_id"
            class="chapter"
            :class="{
              active: chapter.node_id === activeId,
              dragging: dragFrom === index,
              over: dragOver === index && dragFrom !== index,
            }"
            :data-chapter-index="index"
            @pointerdown="onChapterPointerDown(index, $event)"
            @pointermove="onChapterPointerMove"
            @pointerup="onChapterPointerUp"
            @pointercancel="onChapterPointerUp"
          >
            <LazyCover
              v-if="chapter.cover_rel_path"
              :src="coverThumbUrl(chapter.node_id, chapter.cover_rel_path)"
            />
            <div v-else class="placeholder">无封面</div>
            <div class="chapter-meta">
              <strong>{{ chapter.name }}</strong>
              <span>{{ chapter.image_count }} 张</span>
            </div>
            <div class="chapter-actions" @click.stop>
              <el-button text size="small" @click="readChapter(chapter.node_id)">阅读</el-button>
              <el-button text size="small" type="danger" @click="removeChapter(chapter.node_id)">移出</el-button>
            </div>
          </article>
        </div>

        <section class="preview">
          <div class="preview-bar">
            <h2>{{ activeChapter?.name }}</h2>
            <el-button :disabled="allVisible" @click="visibleCount += PREVIEW_PAGE">更多</el-button>
            <el-button :disabled="allVisible" @click="visibleCount = images.length">全部预览</el-button>
            <el-button v-if="activeId != null" type="primary" @click="readChapter(activeId)">阅读此话</el-button>
          </div>
          <ImageGrid :node-id="activeId ?? 0" :images="visibleImages" @open="openAt" />
        </section>
      </template>
      <CollectionEditDialog v-model="editOpen" :detail="detail" @saved="load" />
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import CollectionEditDialog from '@/components/CollectionEditDialog.vue'
import ImageGrid from '@/components/ImageGrid.vue'
import LazyCover from '@/components/LazyCover.vue'
import {
  deleteCollection,
  fetchCollection,
  removeCollectionChapter,
  reorderCollectionChapters,
} from '@/api/collections'
import { apiErrorMessage } from '@/api/http'
import { coverThumbUrl, fetchNodeImages, fetchProgress } from '@/api/nodes'
import type { CollectionDetail } from '@/types/collection'
import type { ImageItem } from '@/types/node'

const PREVIEW_PAGE = 10

const route = useRoute()
const router = useRouter()
const detail = ref<CollectionDetail | null>(null)
const loading = ref(false)
const editOpen = ref(false)
const activeId = ref<number | null>(null)
const images = ref<ImageItem[]>([])
const visibleCount = ref(PREVIEW_PAGE)
const dragFrom = ref<number | null>(null)
const dragOver = ref<number | null>(null)
let previewSeq = 0
let dragMoved = false
let dragOriginX = 0
let dragOriginY = 0

const collectionId = computed(() => Number(route.params.id))
const activeChapter = computed(() => detail.value?.chapters.find((item) => item.node_id === activeId.value))
const visibleImages = computed(() => images.value.slice(0, visibleCount.value))
const allVisible = computed(() => visibleCount.value >= images.value.length)

const goReader = (nodeId: number, page: number) => {
  router.push({ path: `/reader/${nodeId}`, query: { page: String(page), mode: 'scroll' } })
}

const load = async () => {
  loading.value = true
  try {
    detail.value = (await fetchCollection(collectionId.value)).data
    const first = detail.value.chapters[0]
    if (!first) {
      activeId.value = null
      images.value = []
      return
    }
    const stillThere = detail.value.chapters.some((item) => item.node_id === activeId.value)
    await selectChapter(stillThere && activeId.value != null ? activeId.value : first.node_id)
  } catch (err) {
    ElMessage.error(apiErrorMessage(err, '合集加载失败'))
  } finally {
    loading.value = false
  }
}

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
  if ((event.target as HTMLElement).closest('button')) return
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
  flex: 0 0 160px;
  cursor: grab;
  touch-action: pan-x;
  border: 2px solid transparent;
  border-radius: 12px;
  padding: 8px;
  user-select: none;
}
.chapter.dragging {
  opacity: 0.45;
  touch-action: none;
}
.chapter.over {
  border-color: var(--el-color-primary);
}
.chapter.active {
  border-color: var(--el-color-primary);
}
.chapter :deep(.cover),
.placeholder {
  width: 100%;
  aspect-ratio: 3 / 4;
  border-radius: 8px;
  background: var(--app-cover-bg);
}
.placeholder {
  display: grid;
  place-items: center;
  color: var(--app-text-muted);
}
.chapter-meta {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin-top: 8px;
}
.chapter-meta span,
.chapter-actions {
  color: var(--app-text-muted);
  font-size: 12px;
}
.preview {
  margin-top: 20px;
}
.preview-bar {
  margin-bottom: 12px;
}
</style>
