<template>
  <div class="search-page">
    <header class="toolbar">
      <SearchBar
        :model-value="query"
        show-history
        :tags="allTags"
        @search="onTextSearch"
        @clear="onSearchClear"
        @pick="onHistoryPick"
      />
      <TagSelect
        v-model="selectedTagIds"
        :tags="allTags"
        clearable
        collapse-tags
        placeholder="按标签筛选"
        width="220px"
        @change="onTagChange"
      />
      <el-segmented
        v-if="selectedTagIds.length > 1"
        v-model="tagMode"
        :options="TAG_SEARCH_MODE_OPTIONS"
        size="small"
        @change="onTagModeChange"
      />
      <el-select
        v-model="nodeTypes"
        class="type-select"
        multiple
        collapse-tags
        clearable
        placeholder="类型"
        @change="onNodeTypeChange"
      >
        <el-option v-for="opt in NODE_TYPE_OPTIONS" :key="opt.value" :label="opt.label" :value="opt.value" />
      </el-select>
      <el-select v-model="sortValue" class="sort-select" @change="onSortChange">
        <el-option v-for="opt in SORT_OPTIONS" :key="opt.value" :label="opt.label" :value="opt.value" />
      </el-select>
      <el-button @click="$router.push('/browse')">返回顶层</el-button>
      <div v-if="items.length" class="batch-bar">
        <el-button @click="toggleSelectMode">{{ selectMode ? '取消多选' : '多选' }}</el-button>
        <template v-if="selectMode">
          <el-button @click="toggleSelectAll">{{ allSelected ? '取消全选' : '全选' }}</el-button>
          <el-button :disabled="!selectedNodeIds.length" @click="openTagPicker(selectedNodeIds)">
            标签{{ selectedNodeIds.length ? ` (${selectedNodeIds.length})` : '' }}
          </el-button>
          <el-button :disabled="!selectedNodeIds.length" @click="openMovePicker(selectedNodeIds)">
            移动{{ selectedNodeIds.length ? ` (${selectedNodeIds.length})` : '' }}
          </el-button>
          <el-button :disabled="!selectedNodeIds.length" @click="openJoin(orderedSelectedIds)">
            加入合集{{ selectedNodeIds.length ? ` (${selectedNodeIds.length})` : '' }}
          </el-button>
          <el-button type="danger" :disabled="!selectedNodeIds.length" :loading="deleting" @click="onBatchDelete">
            删除{{ selectedNodeIds.length ? ` (${selectedNodeIds.length})` : '' }}
          </el-button>
        </template>
      </div>
    </header>

    <main class="content">
      <section v-if="!hasFilter && historyItems.length" class="history-panel">
        <div class="history-head">
          <span>搜索历史</span>
          <el-button text size="small" @click="onClearHistory">清空</el-button>
        </div>
        <div class="history-list">
          <button
            v-for="item in historyItems"
            :key="`${item.q}|${item.tagIds.join(',')}|${item.tagMode ?? 'or'}`"
            type="button"
            class="history-item"
            @click="onHistoryPick(item)"
          >
            <span>{{ historyLabel(item) }}</span>
            <el-icon class="remove" @click.stop="onRemoveHistory(item)"><Close /></el-icon>
          </button>
        </div>
      </section>
      <p v-if="hasFilter" class="summary">{{ summaryText }} · 共 {{ total }} 个结果</p>

      <el-skeleton v-if="loading && !items.length" :rows="4" animated />

      <template v-else-if="items.length">
        <AlbumGrid
          :nodes="items"
          :selectable="selectMode"
          :selected-ids="selectedNodeIds"
          :node-tags="nodeTagsMap"
          :progress-map="progressPercentMap"
          :favorite-ids="favoriteIds"
          show-menu
          @toggle="toggleSelect"
          @open="openNode"
          @toggle-favorite="onToggleFavorite"
          @edit="openEdit"
          @add-tags="(node) => openTagPicker([node.id])"
          @tag-click="onGridTagClick"
          @move="(node) => openMovePicker([node.id])"
          @join-collection="(node) => openJoin([node.id])"
          @delete="onDeleteNode"
        />
        <div ref="sentinelRef" class="sentinel">
          <el-skeleton v-if="loadingMore" :rows="2" animated />
          <p v-else-if="hasMore" class="load-hint">继续下拉加载更多</p>
          <p v-else class="load-hint end">已加载全部 {{ total }} 个结果</p>
        </div>
      </template>

      <el-empty v-else-if="hasFilter" description="未找到匹配的结果" />
      <el-empty v-else description="输入关键词或选择标签搜索相册" />
    </main>

    <NodeEditDialog v-model="editOpen" :node="editNode" @saved="onEditSaved" @closed="editNode = null" />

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
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { Close } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import SearchBar from '@/components/SearchBar.vue'
import TagSelect from '@/components/TagSelect.vue'
import AlbumGrid from '@/components/AlbumGrid.vue'
import CollectionJoinDialog from '@/components/CollectionJoinDialog.vue'
import NodeEditDialog from '@/components/NodeEditDialog.vue'
import NodeMoveDialog from '@/components/NodeMoveDialog.vue'
import TagPickerDialog from '@/components/TagPickerDialog.vue'
import { searchNodes } from '@/api/search'
import { deleteNodes, fetchNodesProgress, moveNodes } from '@/api/nodes'
import { batchAddNodeTags, fetchNodesTags, fetchTags, removeNodeTag } from '@/api/tags'
import { fetchFavoriteIds, toggleFavorite } from '@/composables/useFavorites'
import { touchAlbumView } from '@/composables/useRecentView'
import {
  addSearchHistory,
  clearSearchHistory,
  formatHistoryLabel,
  getSearchHistory,
  removeSearchHistory,
  type SearchHistoryItem,
} from '@/composables/useSearchHistory'
import type { NodeItem } from '@/types/node'
import { nodeLabel } from '@/utils/nodeLabel'
import type { TagItem } from '@/types/tag'
import { useTagSearchNavigate } from '@/composables/useTagSearchNavigate'
import { parseTagSearchMode, TAG_SEARCH_MODE_OPTIONS, type TagSearchMode } from '@/types/search'
import { clearPageScroll, hasPageScroll, restorePageScroll, savePageScroll } from '@/composables/usePageScroll'
import { getSearchViewCache, searchViewKey, setSearchViewCache } from '@/composables/useSearchViewCache'
import { NODE_TYPE_OPTIONS, nodeTypeLabel, parseNodeTypes } from '@/utils/nodeTypes'
import { getStoredSort, parseSortValue, saveSort, SEARCH_SORT_KEY, SORT_OPTIONS } from '@/composables/useNodeSort'

const PAGE_SIZE = 20

const route = useRoute()
const router = useRouter()
const { navigateByTag } = useTagSearchNavigate()

const query = ref('')
const selectedTagIds = ref<number[]>([])
const nodeTypes = ref<string[]>([])
const tagMode = ref<TagSearchMode>('or')
const allTags = ref<TagItem[]>([])
const items = ref<NodeItem[]>([])
const total = ref(0)
const offset = ref(0)
const loading = ref(false)
const loadingMore = ref(false)
const nodeTagsMap = ref<Record<number, TagItem[]>>({})
const progressPercentMap = ref<Record<number, number>>({})
const sentinelRef = ref<HTMLElement | null>(null)
const favoriteIds = ref<number[]>([])
const historyItems = ref<SearchHistoryItem[]>(getSearchHistory())
const storedSort = getStoredSort(SEARCH_SORT_KEY)
const sortValue = ref(`${storedSort.sortBy}:${storedSort.sortOrder}`)
const nodeSort = computed(() => parseSortValue(sortValue.value))
const editOpen = ref(false)
const editNode = ref<NodeItem | null>(null)
const tagPickerOpen = ref(false)
const tagPickerNodeIds = ref<number[]>([])
const tagPickerSubmitting = ref(false)
const movePickerOpen = ref(false)
const moveNodeIds = ref<number[]>([])
const moving = ref(false)
const selectMode = ref(false)
const selectedNodeIds = ref<number[]>([])
const deleting = ref(false)
const joinOpen = ref(false)
const joinNodeIds = ref<number[]>([])
const orderedSelectedIds = computed(() => {
  const picked = new Set(selectedNodeIds.value)
  return items.value.filter((node) => picked.has(node.id)).map((node) => node.id)
})
const openJoin = (ids: number[]) => {
  joinNodeIds.value = ids
  joinOpen.value = true
}

const allSelected = computed(
  () => items.value.length > 0 && selectedNodeIds.value.length === items.value.length,
)

const clearNodeSelection = () => {
  selectMode.value = false
  selectedNodeIds.value = []
}

const toggleSelectMode = () => {
  if (selectMode.value) clearNodeSelection()
  else selectMode.value = true
}

const toggleSelect = (id: number) => {
  const set = new Set(selectedNodeIds.value)
  if (set.has(id)) set.delete(id)
  else set.add(id)
  selectedNodeIds.value = [...set]
}

const toggleSelectAll = () => {
  selectedNodeIds.value = allSelected.value ? [] : items.value.map((n) => n.id)
}

const refreshHistory = () => {
  historyItems.value = getSearchHistory()
}

const persistHistory = () => {
  const q = query.value.trim()
  const tagIds = selectedTagIds.value
  if (!q && !tagIds.length) return
  addSearchHistory(q, tagIds, tagMode.value)
  refreshHistory()
}

const tagNameOf = (id: number) => allTags.value.find((t) => t.id === id)?.name

const historyLabel = (item: SearchHistoryItem) => formatHistoryLabel(item, tagNameOf)

const hasFilter = computed(() => !!query.value.trim() || selectedTagIds.value.length > 0)
const hasMore = computed(() => items.value.length < total.value)

const summaryText = computed(() => {
  const parts: string[] = []
  if (query.value.trim()) parts.push(`关键词「${query.value.trim()}」`)
  if (selectedTagIds.value.length) {
    const names = allTags.value
      .filter((t) => selectedTagIds.value.includes(t.id))
      .map((t) => t.name)
    const joiner = selectedTagIds.value.length > 1 && tagMode.value === 'and' ? ' 且 ' : ' / '
    parts.push(`标签${selectedTagIds.value.length > 1 && tagMode.value === 'and' ? '（全部）' : ''}「${names.join(joiner)}」`)
  }
  if (nodeTypes.value.length) {
    parts.push(`类型「${nodeTypes.value.map(nodeTypeLabel).join(' / ')}」`)
  }
  return parts.join('，')
})

const tagPickerTitle = computed(() =>
  tagPickerNodeIds.value.length > 1
    ? `批量标签（${tagPickerNodeIds.value.length} 项）`
    : '标签',
)

const movePickerTitle = computed(() =>
  moveNodeIds.value.length > 1 ? `移动 ${moveNodeIds.value.length} 项到` : '移动到',
)

const moveExcludePaths = computed(() =>
  items.value.filter((n) => moveNodeIds.value.includes(n.id)).map((n) => n.path),
)

const tagPickerExistingTags = computed(() => {
  const ids = tagPickerNodeIds.value
  if (!ids.length) return []
  const seen = new Map<number, TagItem>()
  for (const id of ids) {
    for (const tag of nodeTagsMap.value[id] ?? []) seen.set(tag.id, tag)
  }
  return [...seen.values()].sort((a, b) => a.name.localeCompare(b.name))
})

const tagPickerExcludeIds = computed(() => {
  const ids = tagPickerNodeIds.value
  if (!ids.length) return []
  if (ids.length === 1) return (nodeTagsMap.value[ids[0]] ?? []).map((t) => t.id)
  const tagSets = ids.map((id) => new Set((nodeTagsMap.value[id] ?? []).map((t) => t.id)))
  return [...tagSets[0]].filter((tagId) => tagSets.every((s) => s.has(tagId)))
})

const syncRoute = () => {
  const next: Record<string, string> = {}
  if (query.value.trim()) next.q = query.value.trim()
  if (selectedTagIds.value.length) {
    next.tags = selectedTagIds.value.join(',')
    if (selectedTagIds.value.length > 1 && tagMode.value === 'and') next.tag_mode = 'and'
  }
  if (nodeTypes.value.length) next.types = nodeTypes.value.join(',')
  router.replace({ path: '/search', query: next })
}

const mergeNodeTags = (nodes: NodeItem[]) => {
  const ids = nodes.map((n) => n.id)
  if (!ids.length) return
  fetchNodesTags(ids).then(({ data }) => {
    const next = { ...nodeTagsMap.value }
    for (const g of data) next[g.node_id] = g.tags
    nodeTagsMap.value = next
  })
}

const mergeProgress = (nodes: NodeItem[]) => {
  const albums = nodes.filter((n) => n.node_type !== 'container' && n.image_count > 0)
  if (!albums.length) return
  fetchNodesProgress(albums.map((n) => n.id)).then(({ data }) => {
    const next = { ...progressPercentMap.value }
    for (const row of data) {
      if (row.updated_at == null) continue
      const node = albums.find((n) => n.id === row.node_id)
      if (!node) continue
      const pct = Math.min(100, Math.round(((row.page_index + 1) / node.image_count) * 100))
      if (pct > 0) next[row.node_id] = pct
    }
    progressPercentMap.value = next
  })
}

const loadMeta = (nodes: NodeItem[]) => {
  mergeNodeTags(nodes)
  mergeProgress(nodes)
}

const runSearch = async (append = false) => {
  const q = query.value.trim()
  const tagIds = selectedTagIds.value
  if (!q && !tagIds.length) {
    items.value = []
    total.value = 0
    offset.value = 0
    nodeTagsMap.value = {}
    progressPercentMap.value = {}
    clearNodeSelection()
    return
  }

  if (append) loadingMore.value = true
  else {
    loading.value = true
    offset.value = 0
    items.value = []
    nodeTagsMap.value = {}
    progressPercentMap.value = {}
    selectedNodeIds.value = []
  }

  try {
    const { data } = await searchNodes({
      q: q || undefined,
      tagIds,
      tagMode: tagMode.value,
      nodeTypes: nodeTypes.value,
      sortBy: nodeSort.value.sortBy,
      sortOrder: nodeSort.value.sortOrder,
      limit: PAGE_SIZE,
      offset: offset.value,
    })
    const batch = data.items
    items.value = append ? [...items.value, ...batch] : batch
    total.value = data.total
    offset.value = items.value.length
    loadMeta(batch)
  } finally {
    loading.value = false
    loadingMore.value = false
  }
}

const loadMore = () => {
  if (loading.value || loadingMore.value || !hasMore.value || !hasFilter.value) return
  runSearch(true)
}

const onTextSearch = (q: string, commit?: boolean) => {
  const trimmed = q.trim()
  if (!trimmed) return
  query.value = trimmed
  syncRoute()
  if (commit) persistHistory()
}

const onSearchClear = () => {
  query.value = ''
  syncRoute()
}

const onGridTagClick = (tag: TagItem) => {
  addSearchHistory('', [tag.id], tagMode.value)
  navigateByTag(tag, tagMode.value)
}

const onTagChange = () => {
  syncRoute()
  persistHistory()
}

const onNodeTypeChange = () => {
  syncRoute()
}

const onTagModeChange = () => {
  if (selectedTagIds.value.length <= 1) return
  syncRoute()
  persistHistory()
}

const onHistoryPick = (item: SearchHistoryItem) => {
  query.value = item.q
  selectedTagIds.value = [...item.tagIds]
  tagMode.value = parseTagSearchMode(item.tagMode)
  syncRoute()
  persistHistory()
}

const onRemoveHistory = (item: SearchHistoryItem) => {
  removeSearchHistory(item)
  refreshHistory()
}

const onClearHistory = () => {
  clearSearchHistory()
  refreshHistory()
}

const currentSearchKey = () =>
  searchViewKey(query.value, selectedTagIds.value, tagMode.value, sortValue.value, nodeTypes.value)

const onSortChange = () => {
  saveSort(nodeSort.value, SEARCH_SORT_KEY)
  if (!query.value.trim() && !selectedTagIds.value.length) return
  window.scrollTo(0, 0)
  runSearch()
}

const rememberSearchView = () => {
  setSearchViewCache(currentSearchKey(), {
    items: items.value,
    total: total.value,
    offset: offset.value,
    nodeTags: nodeTagsMap.value,
    progress: progressPercentMap.value,
  })
  savePageScroll('search')
}

const restoreSearchView = () => {
  if (!hasPageScroll('search')) return false
  const cached = getSearchViewCache(currentSearchKey())
  if (!cached) {
    clearPageScroll('search')
    return false
  }
  items.value = cached.items
  total.value = cached.total
  offset.value = cached.offset
  nodeTagsMap.value = cached.nodeTags
  progressPercentMap.value = cached.progress
  void restorePageScroll('search')
  return true
}

onBeforeRouteLeave(() => {
  rememberSearchView()
})

const openNode = (node: NodeItem) => {
  touchAlbumView(node)
  router.push(`/browse/${node.id}`)
}

const onToggleFavorite = async (node: NodeItem) => {
  const { data } = await toggleFavorite(node.id)
  favoriteIds.value = data.favorited
    ? [...new Set([...favoriteIds.value, node.id])]
    : favoriteIds.value.filter((id) => id !== node.id)
}

const openEdit = (node: NodeItem) => {
  editNode.value = node
  editOpen.value = true
}

const onEditSaved = (node?: NodeItem) => {
  if (node) items.value = items.value.map((n) => (n.id === node.id ? node : n))
}

const openTagPicker = (nodeIds: number[]) => {
  tagPickerNodeIds.value = nodeIds
  tagPickerOpen.value = true
}

const onTagCreated = (tag: TagItem) => {
  if (!allTags.value.some((t) => t.id === tag.id)) {
    allTags.value = [...allTags.value, tag].sort((a, b) => a.name.localeCompare(b.name))
  }
}

const refreshNodeTags = async (ids: number[]) => {
  if (!ids.length) return
  const { data } = await fetchNodesTags(ids)
  const next = { ...nodeTagsMap.value }
  for (const g of data) next[g.node_id] = g.tags
  nodeTagsMap.value = next
}

const onTagPickerConfirm = async (tagIds: number[]) => {
  if (!tagPickerNodeIds.value.length || !tagIds.length) return
  tagPickerSubmitting.value = true
  try {
    const { data } = await batchAddNodeTags(tagPickerNodeIds.value, tagIds)
    const n = tagPickerNodeIds.value.length
    ElMessage.success(n > 1 ? `已为 ${data.updated} 个相册添加标签` : '已添加标签')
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
  const nodeIds = tagPickerNodeIds.value.filter((id) =>
    (nodeTagsMap.value[id] ?? []).some((t) => t.id === tagId),
  )
  if (!nodeIds.length) return
  try {
    await Promise.all(nodeIds.map((id) => removeNodeTag(id, tagId)))
    await refreshNodeTags(nodeIds)
    ElMessage.success('已移除标签')
  } catch {
    ElMessage.error('移除标签失败')
  }
}

const openMovePicker = (nodeIds: number[]) => {
  moveNodeIds.value = nodeIds
  movePickerOpen.value = true
}

const onMoveConfirm = async (targetParentId: number | null) => {
  if (!moveNodeIds.value.length) return
  moving.value = true
  try {
    const ids = [...moveNodeIds.value]
    const { data } = await moveNodes({ ids, target_parent_id: targetParentId })
    if (data.errors.length) {
      ElMessage.warning(
        data.moved > 0
          ? `已移动 ${data.moved} 项，部分失败：${data.errors.join('; ')}`
          : data.errors.join('; '),
      )
    } else {
      ElMessage.success(`已移动 ${data.moved} 项`)
    }
    if (data.moved > 0) {
      if (data.errors.length) await runSearch()
      else {
        const moved = new Set(ids)
        items.value = items.value.filter((n) => !moved.has(n.id))
        total.value = Math.max(0, total.value - data.moved)
        selectedNodeIds.value = selectedNodeIds.value.filter((id) => !moved.has(id))
      }
    }
    movePickerOpen.value = false
    moveNodeIds.value = []
    if (!selectedNodeIds.value.length) selectMode.value = false
  } catch {
    ElMessage.error('移动失败')
  } finally {
    moving.value = false
  }
}

const deleteHint = (node: NodeItem) =>
  node.source_type === 'zip' ? '磁盘上的压缩包将被永久删除。' : '磁盘上的文件夹将被永久删除。'

const onDeleteNode = async (node: NodeItem) => {
  try {
    await ElMessageBox.confirm(
      `确定删除「${nodeLabel(node)}」？\n\n${deleteHint(node)}`,
      '删除确认',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  try {
    const { data } = await deleteNodes([node.id])
    if (data.errors.length) {
      ElMessage.error(data.errors.join('; '))
      return
    }
    items.value = items.value.filter((n) => n.id !== node.id)
    total.value = Math.max(0, total.value - 1)
    selectedNodeIds.value = selectedNodeIds.value.filter((id) => id !== node.id)
    if (!selectedNodeIds.value.length) selectMode.value = false
    ElMessage.success('已删除')
  } catch {
    ElMessage.error('删除失败')
  }
}

const onBatchDelete = async () => {
  if (!selectedNodeIds.value.length) return
  const names = items.value.filter((n) => selectedNodeIds.value.includes(n.id)).map((n) => nodeLabel(n))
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
    const ids = [...selectedNodeIds.value]
    const { data } = await deleteNodes(ids)
    if (data.errors.length) {
      ElMessage.warning(`已删除 ${data.deleted} 项，部分失败：${data.errors.join('; ')}`)
      await runSearch()
    } else {
      const removed = new Set(ids)
      items.value = items.value.filter((n) => !removed.has(n.id))
      total.value = Math.max(0, total.value - data.deleted)
      ElMessage.success(`已删除 ${data.deleted} 项`)
    }
    clearNodeSelection()
  } catch {
    ElMessage.error('删除失败')
  } finally {
    deleting.value = false
  }
}

const parseTagIds = (raw: unknown) => {
  const text = typeof raw === 'string' ? raw : ''
  return text.split(',').flatMap((part) => {
    const n = Number(part.trim())
    return Number.isInteger(n) && n > 0 ? [n] : []
  })
}

let observer: IntersectionObserver | undefined

watch(
  () => [route.query.q, route.query.tags, route.query.tag_mode, route.query.types] as const,
  ([q, tags, mode, types]) => {
    query.value = typeof q === 'string' ? q : ''
    selectedTagIds.value = parseTagIds(tags)
    tagMode.value = parseTagSearchMode(mode)
    nodeTypes.value = parseNodeTypes(types)
    if (restoreSearchView()) return
    window.scrollTo(0, 0)
    runSearch()
  },
  { immediate: true },
)

watch(sentinelRef, (el, _, onCleanup) => {
  observer?.disconnect()
  if (!el) return
  observer = new IntersectionObserver(
    ([entry]) => {
      if (entry?.isIntersecting) loadMore()
    },
    { rootMargin: '240px' },
  )
  observer.observe(el)
  onCleanup(() => observer?.disconnect())
})

onMounted(async () => {
  const [tagsRes, favIdsRes] = await Promise.all([fetchTags(), fetchFavoriteIds()])
  allTags.value = tagsRes.data
  favoriteIds.value = favIdsRes.data
})

onUnmounted(() => {
  observer?.disconnect()
})
</script>

<style scoped>
.search-page {
  min-height: 100vh;
  background: var(--app-bg);
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  padding: 16px var(--app-page-padding);
  background: var(--app-surface);
  border-bottom: 1px solid var(--app-border);
}

.content {
  max-width: var(--app-page-width);
  margin: 0 auto;
  padding: 24px var(--app-page-padding) 80px;
}

@media (max-width: 767px) {
  .toolbar :deep(.search-bar) {
    flex: 1 1 100%;
    min-width: 0;
  }

  .toolbar :deep(.el-select) {
    flex: 1 1 100%;
    width: 100% !important;
  }

  .toolbar .el-button {
    flex: 1 1 auto;
  }
}

.sort-select,
.type-select {
  width: 148px;
}

.history-panel {
  margin-bottom: 28px;
}

.history-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
  font-size: 13px;
  font-weight: 600;
  color: var(--app-text-muted);
}

.history-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.history-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 10px;
  border: 1px solid var(--app-border);
  border-radius: 999px;
  background: var(--app-surface);
  color: var(--app-text-secondary);
  font-size: 13px;
  cursor: pointer;
  transition: border-color 0.2s ease, color 0.2s ease;
}

.history-item:hover {
  border-color: var(--el-color-primary);
  color: var(--app-text);
}

.history-item .remove {
  font-size: 12px;
  color: var(--app-text-muted);
}

.history-item .remove:hover {
  color: var(--el-color-danger);
}

.summary {
  margin: 0 0 8px;
  color: var(--app-text-secondary);
  font-size: 14px;
}

.batch-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin-left: auto;
}

.sentinel {
  margin-top: 24px;
  min-height: 48px;
}

.load-hint {
  margin: 0;
  text-align: center;
  font-size: 13px;
  color: var(--app-text-muted);
  padding: 16px 0;
}

.load-hint.end {
  color: var(--app-text-secondary);
}
</style>
