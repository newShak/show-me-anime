<template>
  <div class="browse" :class="{ mobile: isMobile }">
    <div class="layout" :class="{ collapsed: sidebarCollapsed || isMobile }">
      <aside v-if="!isMobile" class="sidebar" :class="{ collapsed: sidebarCollapsed }">
        <div class="sidebar-inner">
          <div class="sidebar-head">
            <span>目录</span>
            <el-button text class="toggle-btn" @click="toggleSidebar">×</el-button>
          </div>
          <div class="sidebar-tree">
            <NodeTree :key="treeKey" @select="onTreeSelect" />
          </div>
        </div>
      </aside>

      <el-drawer
        v-if="isMobile"
        v-model="treeDrawerOpen"
        direction="ltr"
        size="min(280px, 86vw)"
        title="目录"
      >
        <NodeTree :key="treeKey" @select="onTreeSelect" />
      </el-drawer>

      <main class="content">
        <div class="float-bar">
          <el-button text size="small" @click="toggleSidebar">
            {{ isMobile || sidebarCollapsed ? '目录' : '收起' }}
          </el-button>
          <span class="float-divider" />
          <el-select
            v-model="typeFilter"
            class="type-select"
            size="small"
            multiple
            collapse-tags
            clearable
            placeholder="类型"
          >
            <el-option
              v-for="opt in NODE_TYPE_OPTIONS"
              :key="opt.value"
              :label="opt.label"
              :value="opt.value"
            />
          </el-select>
          <el-select
            v-model="sortValue"
            class="sort-select"
            size="small"
            @change="onSortChange"
          >
            <el-option
              v-for="opt in SORT_OPTIONS"
              :key="opt.value"
              :label="opt.label"
              :value="opt.value"
            />
          </el-select>
          <span class="float-divider" />
          <el-select v-model="tagSearchScope" class="tag-scope-select" size="small">
            <el-option
              v-for="opt in TAG_SEARCH_SCOPE_OPTIONS"
              :key="opt.value"
              :label="opt.label"
              :value="opt.value"
            />
          </el-select>
          <span class="float-divider" />
          <el-button
            text
            size="small"
            :disabled="!canMkdir"
            :loading="mkdirLoading"
            @click="onMkdir"
          >
            新建目录
          </el-button>
          <el-button text size="small" @click="seriesSuggestOpen = true">扫描系列</el-button>
          <el-button
            text
            size="small"
            :disabled="nodeId === null || childrenMarkBusy"
            :loading="childrenMarkBusy"
            :title="
              nodeId === null
                ? '请先进入具体目录（如“长篇”）再使用，避免把分类和作者目录全部标为系列'
                : undefined
            "
            @click="onMarkCurrentChildren"
          >
            子文件夹标为系列
          </el-button>
          <template v-if="nodes.length">
            <span class="float-divider" />
            <el-button text size="small" @click="toggleSelectMode">{{ selectMode ? '取消' : '选择' }}</el-button>
            <template v-if="selectMode">
              <el-button text size="small" @click="toggleSelectAll">
                {{ allSelected ? '取消全选' : '全选' }}
              </el-button>
              <el-button
                text
                size="small"
                :disabled="!selectedIds.length"
                @click="openTagPicker(selectedIds)"
              >
                标签{{ selectedIds.length ? ` (${selectedIds.length})` : '' }}
              </el-button>
              <el-button
                text
                size="small"
                :disabled="!selectedIds.length"
                @click="openMovePicker(selectedIds)"
              >
                移动{{ selectedIds.length ? ` (${selectedIds.length})` : '' }}
              </el-button>
              <el-button
                text
                size="small"
                :disabled="!selectedIds.length"
                @click="openJoin(orderedSelectedIds)"
              >
                加入合集{{ selectedIds.length ? ` (${selectedIds.length})` : '' }}
              </el-button>
              <el-dropdown trigger="click" :disabled="!selectedFolderIds.length" @command="onSeriesCommand">
                <el-button text size="small" :disabled="!selectedFolderIds.length">
                  系列{{ selectedFolderIds.length ? ` (${selectedFolderIds.length})` : '' }}
                </el-button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item command="series">标为系列</el-dropdown-item>
                    <el-dropdown-item command="not_series">不是系列</el-dropdown-item>
                    <el-dropdown-item command="clear">清除标记</el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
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
          </template>
        </div>

        <div class="page">
          <header class="page-head">
            <div class="title-row">
              <div>
                <h1 :title="currentNode?.path">{{ pageTitle }}</h1>
                <p class="subtitle">{{ subtitle }}</p>
                <div v-if="currentNodeTags.length" class="node-tags">
                  <el-tag
                    v-for="tag in currentNodeTags"
                    :key="tag.id"
                    size="small"
                    class="node-tag"
                    @click="onCurrentTagClick(tag)"
                  >
                    {{ tag.name }}
                  </el-tag>
                </div>
              </div>
              <div class="head-actions">
                <el-button text @click="router.push('/recent-viewed')">
                  <el-icon><Clock /></el-icon>
                  历史记录
                </el-button>
                <el-button text @click="router.push('/favorites')">
                  <el-icon><Star /></el-icon>
                  收藏夹
                </el-button>
                <el-button
                  v-if="currentNode && canFavoriteCurrent"
                  text
                  :type="isCurrentFavorite ? 'warning' : undefined"
                  @click="onToggleCurrentFavorite"
                >
                  <el-icon><StarFilled v-if="isCurrentFavorite" /><Star v-else /></el-icon>
                  {{ isCurrentFavorite ? '已收藏' : '收藏' }}
                </el-button>
                <el-button v-if="currentNode" text @click="openEdit(currentNode)">编辑</el-button>
                <el-button v-if="currentNode && isAlbumView && images.length" type="primary" round @click="startRead">
                  阅读
                </el-button>
              </div>
            </div>

            <BreadcrumbNav v-if="showCrumbs" :items="crumbs" @navigate="goTo" />
            <div class="search-row">
              <SearchBar
                full
                show-history
                :tags="allTags"
                placeholder="搜索相册名、路径..."
                @search="onTextSearch"
                @pick="onSearchHistoryPick"
              />
              <TagSelect
                v-model="filterTagIds"
                :tags="allTags"
                clearable
                collapse-tags
                placeholder="按标签筛选"
                width="200px"
                @change="onTagFilterChange"
              />
              <el-segmented
                v-if="filterTagIds.length > 1"
                v-model="tagMode"
                :options="TAG_SEARCH_MODE_OPTIONS"
                size="small"
              />
            </div>
          </header>

          <section class="gallery" :key="String(nodeId ?? 'root')">
            <template v-if="currentNode && isAlbumView">
              <ImageGrid :node-id="currentNode.id" :images="images" @open="openReader" />
              <div v-if="nodes.length" class="section-label">子文件夹</div>
              <el-empty
                v-if="typeFilter.length && nodes.length && !visibleNodes.length"
                description="当前没有这种类型"
              />
              <AlbumGrid
                v-if="visibleNodes.length"
                :nodes="visibleNodes"
                :selectable="selectMode"
                :selected-ids="selectedIds"
                :node-tags="nodeTagsMap"
                :progress-map="progressPercentMap"
                :favorite-ids="favoriteIds"
                show-menu
                show-favorite
                series-actions
                @toggle="toggleSelect"
                @open="onOpenNode"
                @toggle-favorite="onToggleFavorite"
                @edit="openEdit"
                @add-tags="(node) => openTagPicker([node.id])"
                @tag-click="onGridTagClick"
                @move="(node) => openMovePicker([node.id])"
                @join-collection="(node) => openJoin([node.id])"
                @series-mark="onSeriesMark"
                @series-children="(node) => onMarkChildren(node.id, nodeLabel(node))"
                @delete="onDeleteNode"
              />
            </template>
            <template v-else>
              <KeepAlive :max="12">
                <el-empty
                  v-if="typeFilter.length && nodes.length && !visibleNodes.length"
                  description="当前没有这种类型"
                />
                <AlbumGrid
                  v-else
                  :key="`grid-${nodeId ?? 'root'}`"
                  :nodes="visibleNodes"
                  :selectable="selectMode"
                  :selected-ids="selectedIds"
                  :node-tags="nodeTagsMap"
                  :progress-map="progressPercentMap"
                  :favorite-ids="favoriteIds"
                  show-menu
                  show-favorite
                  series-actions
                  @toggle="toggleSelect"
                  @open="onOpenNode"
                  @toggle-favorite="onToggleFavorite"
                  @edit="openEdit"
                  @add-tags="(node) => openTagPicker([node.id])"
                  @tag-click="onGridTagClick"
                  @move="(node) => openMovePicker([node.id])"
                  @join-collection="(node) => openJoin([node.id])"
                  @series-mark="onSeriesMark"
                  @series-children="(node) => onMarkChildren(node.id, nodeLabel(node))"
                  @delete="onDeleteNode"
                />
              </KeepAlive>
            </template>
          </section>
        </div>
      </main>
    </div>

    <NodeEditDialog v-model="editOpen" :node="editNode" @saved="onEditSaved" @closed="editNode = null" />
    <CollectionJoinDialog v-model="joinOpen" :node-ids="joinNodeIds" />
    <SeriesSuggestDialog v-model="seriesSuggestOpen" @done="onSeriesDone" />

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
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useBreakpoint } from '@/composables/useBreakpoint'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Clock, Star, StarFilled } from '@element-plus/icons-vue'
import SearchBar from '@/components/SearchBar.vue'
import TagSelect from '@/components/TagSelect.vue'
import AlbumGrid from '@/components/AlbumGrid.vue'
import CollectionJoinDialog from '@/components/CollectionJoinDialog.vue'
import SeriesSuggestDialog from '@/components/SeriesSuggestDialog.vue'
import BreadcrumbNav from '@/components/BreadcrumbNav.vue'
import ImageGrid from '@/components/ImageGrid.vue'
import NodeTree from '@/components/NodeTree.vue'
import NodeEditDialog from '@/components/NodeEditDialog.vue'
import NodeMoveDialog from '@/components/NodeMoveDialog.vue'
import TagPickerDialog from '@/components/TagPickerDialog.vue'
import {
  fetchNode,
  fetchNodeAncestors,
  fetchNodeImages,
  fetchNodes,
  fetchNodesProgress,
  fetchProgress,
  applySeriesMarks,
  createNodeDir,
  deleteNodes,
  markSeriesChildren,
  moveNodes,
} from '@/api/nodes'
import { batchAddNodeTags, fetchNodesTags, fetchTags, removeNodeTag } from '@/api/tags'
import {
  getStoredSort,
  parseSortValue,
  saveSort,
  SORT_OPTIONS,
  type NodeSort,
} from '@/composables/useNodeSort'
import { saveBrowseScroll, getBrowseScroll, clearBrowseScroll } from '@/composables/useBrowseScroll'
import {
  clearBrowseViewCache,
  getBrowseViewCache,
  setBrowseViewCache,
} from '@/composables/useBrowseViewCache'
import { apiErrorMessage } from '@/api/http'
import { addSearchHistory, type SearchHistoryItem } from '@/composables/useSearchHistory'
import { fetchFavoriteIds, toggleFavorite } from '@/composables/useFavorites'
import { touchAlbumView } from '@/composables/useRecentView'
import {
  TAG_SEARCH_SCOPE_OPTIONS,
  useTagSearchNavigate,
} from '@/composables/useTagSearchNavigate'
import { parseTagSearchMode, TAG_SEARCH_MODE_OPTIONS, type TagSearchMode } from '@/types/search'
import type { ImageItem, NodeItem, SeriesMark } from '@/types/node'
import { nodeLabel } from '@/utils/nodeLabel'
import { NODE_TYPE_OPTIONS, filterByNodeType } from '@/utils/nodeTypes'
import type { TagItem } from '@/types/tag'

type Crumb = { id: number | null; name: string; path?: string }

const route = useRoute()
const router = useRouter()

const nodes = ref<NodeItem[]>([])
const typeFilter = ref<string[]>([])
const visibleNodes = computed(() => filterByNodeType(nodes.value, typeFilter.value))

watch(typeFilter, () => {
  const visible = new Set(visibleNodes.value.map((node) => node.id))
  selectedIds.value = selectedIds.value.filter((id) => visible.has(id))
})
const images = ref<ImageItem[]>([])
const currentNode = ref<NodeItem | null>(null)
const crumbs = ref<Crumb[]>([{ id: null, name: '画廊' }])
const editOpen = ref(false)
const editNode = ref<NodeItem | null>(null)
const selectMode = ref(false)
const selectedIds = ref<number[]>([])
const joinOpen = ref(false)
const seriesSuggestOpen = ref(false)
const childrenMarkBusy = ref(false)
const joinNodeIds = ref<number[]>([])
const orderedSelectedIds = computed(() => {
  const picked = new Set(selectedIds.value)
  return nodes.value.filter((node) => picked.has(node.id)).map((node) => node.id)
})
const openJoin = (ids: number[]) => {
  joinNodeIds.value = ids
  joinOpen.value = true
}
const deleting = ref(false)
const mkdirLoading = ref(false)
const treeKey = ref(0)
const allTags = ref<TagItem[]>([])
const nodeTagsMap = ref<Record<number, TagItem[]>>({})
const progressPercentMap = ref<Record<number, number>>({})
const tagPickerOpen = ref(false)
const tagPickerNodeIds = ref<number[]>([])
const tagPickerSubmitting = ref(false)
const movePickerOpen = ref(false)
const moveNodeIds = ref<number[]>([])
const moving = ref(false)
const filterTagIds = ref<number[]>([])
const tagMode = ref<TagSearchMode>('or')
const { scope: tagSearchScope, navigateByTag, navigateByTagIds } = useTagSearchNavigate()
const favoriteIds = ref<number[]>([])
const { isMobile } = useBreakpoint()
const treeDrawerOpen = ref(false)
const SIDEBAR_KEY = 'sidebar-collapsed'
const sidebarCollapsed = ref(localStorage.getItem(SIDEBAR_KEY) !== '0')
let loadSeq = 0
const stored = getStoredSort()
const sortValue = ref(`${stored.sortBy}:${stored.sortOrder}`)
const nodeSort = computed(() => parseSortValue(sortValue.value))

const toggleSidebar = () => {
  if (isMobile.value) {
    treeDrawerOpen.value = !treeDrawerOpen.value
    return
  }
  sidebarCollapsed.value = !sidebarCollapsed.value
  localStorage.setItem(SIDEBAR_KEY, sidebarCollapsed.value ? '1' : '0')
}

const onSortChange = () => {
  saveSort(nodeSort.value)
  loadView(nodeId.value)
}

const buildSearchQuery = (q: string, tagIds: number[], mode: TagSearchMode = 'or') => {
  const query: Record<string, string> = {}
  if (q) query.q = q
  if (tagIds.length) {
    query.tags = tagIds.join(',')
    if (tagIds.length > 1 && mode === 'and') query.tag_mode = 'and'
  }
  return query
}

const goSearch = (q: string, tagIds: number[] = [], mode: TagSearchMode = 'or') => {
  router.push({ path: '/search', query: buildSearchQuery(q, tagIds, mode) })
}

const onTextSearch = (q: string, commit?: boolean) => {
  const trimmed = q.trim()
  if (!trimmed && !filterTagIds.value.length) return
  if (trimmed || commit) addSearchHistory(q, filterTagIds.value, tagMode.value)
  goSearch(q, filterTagIds.value, tagMode.value)
}

const onSearchHistoryPick = (item: SearchHistoryItem) => {
  tagMode.value = parseTagSearchMode(item.tagMode)
  goSearch(item.q, item.tagIds, tagMode.value)
}

const tagNameById = (id: number) => allTags.value.find((t) => t.id === id)?.name

const onTagFilterChange = () => {
  if (!filterTagIds.value.length) return
  addSearchHistory('', filterTagIds.value, tagMode.value)
  if (tagSearchScope.value === 'remote') {
    navigateByTagIds(filterTagIds.value, tagNameById, tagMode.value)
    return
  }
  goSearch('', filterTagIds.value, tagMode.value)
}

const nodeId = computed(() => {
  const raw = route.params.nodeId
  return raw ? Number(raw) : null
})

const isAlbumView = computed(
  () => currentNode.value != null && currentNode.value.node_type !== 'container',
)

const canFavoriteCurrent = computed(
  () =>
    currentNode.value != null &&
    (currentNode.value.node_type !== 'container' || currentNode.value.image_count > 0),
)

const isCurrentFavorite = computed(
  () => currentNode.value != null && favoriteIds.value.includes(currentNode.value.id),
)

const currentNodeTags = computed(() => {
  const id = currentNode.value?.id
  return id != null ? (nodeTagsMap.value[id] ?? []) : []
})

const pageTitle = computed(() =>
  nodeId.value == null ? '画廊' : currentNode.value ? nodeLabel(currentNode.value) : '加载中...',
)

const subtitle = computed(() => {
  if (currentNode.value && isAlbumView.value) {
    return `${images.value.length} 张图片`
  }
  if (currentNode.value) {
    const parts: string[] = []
    if (currentNode.value.subdir_count > 0) parts.push(`${currentNode.value.subdir_count} 个文件夹`)
    if (currentNode.value.archive_count > 0) parts.push(`${currentNode.value.archive_count} 个压缩包`)
    if (parts.length) return parts.join(' · ')
  }
  const count = visibleNodes.value.length
  if (typeFilter.value.length && nodes.value.length !== count) {
    return count ? `显示 ${count} / ${nodes.value.length} 项` : '当前没有这种类型'
  }
  return count ? `${count} 项` : '暂无内容'
})

const showCrumbs = computed(() => crumbs.value.length > 1)

const mkdirParentId = computed((): number | null => {
  if (isAlbumView.value) return currentNode.value?.parent_id ?? null
  return nodeId.value
})

const canMkdir = computed(() => {
  if (currentNode.value?.source_type === 'zip') return false
  return true
})

const allSelected = computed(
  () => visibleNodes.value.length > 0 && visibleNodes.value.every((node) => selectedIds.value.includes(node.id)),
)

const isFolderNode = (node: NodeItem) => node.node_type === 'container' || node.node_type === 'both'

const selectedFolderIds = computed(() =>
  nodes.value.filter((node) => selectedIds.value.includes(node.id) && isFolderNode(node)).map((node) => node.id),
)

const refreshAfterSeries = async () => {
  clearBrowseViewCache()
  await loadView(nodeId.value)
}

const onSeriesMark = async (node: NodeItem, mark: SeriesMark) => {
  await writeSeriesMarks([node.id], mark)
}

const onSeriesCommand = (command: string) => {
  const mark: SeriesMark = command === 'series' ? 'series' : command === 'not_series' ? 'not_series' : null
  void writeSeriesMarks(selectedFolderIds.value, mark)
}

const writeSeriesMarks = async (ids: number[], mark: SeriesMark) => {
  if (!ids.length) {
    ElMessage.warning('请选择文件夹')
    return
  }
  try {
    const { data } = await applySeriesMarks(ids, mark)
    const label = mark === 'series' ? '已标为系列' : mark === 'not_series' ? '已标为不是系列' : '已清除标记'
    ElMessage.success(`${label} ${data.updated} 个`)
    await refreshAfterSeries()
  } catch (err) {
    ElMessage.error(apiErrorMessage(err, '标记失败'))
  }
}

const onMarkCurrentChildren = () => {
  void onMarkChildren(nodeId.value, currentNode.value ? nodeLabel(currentNode.value) : undefined)
}

const onMarkChildren = async (parentId: number | null, name?: string) => {
  if (childrenMarkBusy.value) return
  if (parentId === null) {
    ElMessage.warning('请先进入具体目录（如“长篇”）再使用「子文件夹标为系列」')
    return
  }
  const target = name ? `「${name}」` : '当前目录'
  childrenMarkBusy.value = true
  try {
    let folders: NodeItem[]
    try {
      const { data } = await fetchNodes(parentId)
      folders = data.filter((node) => isFolderNode(node))
    } catch (err) {
      ElMessage.error(apiErrorMessage(err, '读取子文件夹失败'))
      return
    }
    if (!folders.length) {
      ElMessage.info('没有可标的子文件夹')
      return
    }
    const notSeriesCount = folders.filter((node) => node.series_mark === 'not_series').length
    const overwriteHint = notSeriesCount
      ? `其中 ${notSeriesCount} 个当前标为「不是系列」，也会被改回系列。`
      : ''
    try {
      await ElMessageBox.confirm(
        `把${target}的直接子文件夹中的 ${folders.length} 个文件夹标为系列？相册不会被标记。${overwriteHint}`,
        '标为系列',
        { type: 'warning' },
      )
    } catch {
      return
    }
    const { data } = await markSeriesChildren(parentId, 'series')
    if (!data.updated) {
      ElMessage.info('没有可标的子文件夹')
      return
    }
    ElMessage.success(`已标为系列 ${data.updated} 个文件夹`)
    await refreshAfterSeries()
  } catch (err) {
    ElMessage.error(apiErrorMessage(err, '标记失败'))
  } finally {
    childrenMarkBusy.value = false
  }
}

const onSeriesDone = () => {
  void refreshAfterSeries()
}

const clearSelection = () => {
  selectMode.value = false
  selectedIds.value = []
}

const openEdit = (node: NodeItem) => {
  editNode.value = node
  editOpen.value = true
}

const onEditSaved = async (node?: NodeItem) => {
  if (node) {
    if (currentNode.value?.id === node.id) currentNode.value = node
    nodes.value = nodes.value.map((n) => (n.id === node.id ? node : n))
  }
  await loadView(nodeId.value)
}

const toggleSelectMode = () => {
  if (selectMode.value) clearSelection()
  else selectMode.value = true
}

const onMkdir = async () => {
  if (!canMkdir.value) return
  let name = ''
  try {
    const { value } = await ElMessageBox.prompt('在当前目录下创建文件夹', '新建目录', {
      confirmButtonText: '创建',
      cancelButtonText: '取消',
      inputPlaceholder: '文件夹名称',
      inputValidator: (v) => !!v?.trim() || '请输入名称',
    })
    name = value.trim()
  } catch {
    return
  }

  mkdirLoading.value = true
  try {
    const { data } = await createNodeDir({ parent_id: mkdirParentId.value, name })
    treeKey.value += 1
    clearBrowseViewCache()
    ElMessage.success(`已创建 ${data.path}`)
    await loadView(nodeId.value)
  } catch (e) {
    ElMessage.error(apiErrorMessage(e, '创建目录失败'))
  } finally {
    mkdirLoading.value = false
  }
}

const toggleSelect = (id: number) => {
  const set = new Set(selectedIds.value)
  if (set.has(id)) set.delete(id)
  else set.add(id)
  selectedIds.value = [...set]
}

const toggleSelectAll = () => {
  selectedIds.value = allSelected.value ? [] : visibleNodes.value.map((n) => n.id)
}

const loadNodeTags = async (ids: number[]) => {
  if (!ids.length) {
    nodeTagsMap.value = {}
    return
  }
  const { data } = await fetchNodesTags(ids)
  nodeTagsMap.value = Object.fromEntries(data.map((g) => [g.node_id, g.tags]))
}

const refreshTags = () => {
  const ids = nodes.value.map((n) => n.id)
  if (currentNode.value) ids.push(currentNode.value.id)
  return loadNodeTags([...new Set(ids)])
}

const onCurrentTagClick = (tag: TagItem) => {
  addSearchHistory('', [tag.id], tagMode.value)
  navigateByTag(tag, tagMode.value)
}

const onGridTagClick = (tag: TagItem) => {
  addSearchHistory('', [tag.id], tagMode.value)
  navigateByTag(tag, tagMode.value)
}

const loadProgress = async () => {
  const albums = nodes.value.filter((n) => n.node_type !== 'container' && n.image_count > 0)
  if (!albums.length) {
    progressPercentMap.value = {}
    return
  }
  const { data } = await fetchNodesProgress(albums.map((n) => n.id))
  const next: Record<number, number> = {}
  for (const row of data) {
    if (row.updated_at == null) continue
    const node = albums.find((n) => n.id === row.node_id)
    if (!node) continue
    const pct = Math.min(100, Math.round(((row.page_index + 1) / node.image_count) * 100))
    if (pct > 0) next[row.node_id] = pct
  }
  progressPercentMap.value = next
}

const tagPickerTitle = computed(() =>
  tagPickerNodeIds.value.length > 1
    ? `批量标签（${tagPickerNodeIds.value.length} 项）`
    : '标签',
)

const movePickerTitle = computed(() =>
  moveNodeIds.value.length > 1
    ? `移动 ${moveNodeIds.value.length} 项到`
    : '移动到',
)

const moveExcludePaths = computed(() =>
  nodes.value.filter((n) => moveNodeIds.value.includes(n.id)).map((n) => n.path),
)

const openMovePicker = (nodeIds: number[]) => {
  moveNodeIds.value = nodeIds
  movePickerOpen.value = true
}

const onMoveConfirm = async (targetParentId: number | null) => {
  if (!moveNodeIds.value.length) return
  moving.value = true
  try {
    const { data } = await moveNodes({ ids: moveNodeIds.value, target_parent_id: targetParentId })
    if (data.errors.length) {
      ElMessage.warning(
        data.moved > 0
          ? `已移动 ${data.moved} 项，部分失败：${data.errors.join('; ')}`
          : data.errors.join('; '),
      )
    } else {
      ElMessage.success(`已移动 ${data.moved} 项`)
    }
    movePickerOpen.value = false
    moveNodeIds.value = []
    clearSelection()
    clearBrowseViewCache()
    await loadView(nodeId.value)
  } catch {
    ElMessage.error('移动失败')
  } finally {
    moving.value = false
  }
}

const tagPickerExistingTags = computed(() => {
  const ids = tagPickerNodeIds.value
  if (!ids.length) return []
  const seen = new Map<number, TagItem>()
  for (const id of ids) {
    for (const tag of nodeTagsMap.value[id] ?? []) {
      seen.set(tag.id, tag)
    }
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

const openTagPicker = (nodeIds: number[]) => {
  tagPickerNodeIds.value = nodeIds
  tagPickerOpen.value = true
}

const onTagCreated = (tag: TagItem) => {
  if (!allTags.value.some((t) => t.id === tag.id)) {
    allTags.value = [...allTags.value, tag].sort((a, b) => a.name.localeCompare(b.name))
  }
}

const onTagPickerConfirm = async (tagIds: number[]) => {
  if (!tagPickerNodeIds.value.length || !tagIds.length) return
  tagPickerSubmitting.value = true
  try {
    const { data } = await batchAddNodeTags(tagPickerNodeIds.value, tagIds)
    const n = tagPickerNodeIds.value.length
    ElMessage.success(n > 1 ? `已为 ${data.updated} 个相册添加标签` : '已添加标签')
    tagPickerOpen.value = false
    tagPickerNodeIds.value = []
    clearSelection()
    await refreshTags()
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
    await refreshTags()
    ElMessage.success('已移除标签')
  } catch {
    ElMessage.error('移除标签失败')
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

  deleting.value = true
  try {
    const { data } = await deleteNodes([node.id])
    if (data.errors.length) {
      ElMessage.error(data.errors.join('; '))
    } else {
      ElMessage.success('已删除')
    }
    clearBrowseViewCache()
    await loadView(nodeId.value)
  } catch {
    ElMessage.error('删除失败')
  } finally {
    deleting.value = false
  }
}

const onBatchDelete = async () => {
  if (!selectedIds.value.length) return
  const names = nodes.value.filter((n) => selectedIds.value.includes(n.id)).map((n) => nodeLabel(n))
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
    const { data } = await deleteNodes(selectedIds.value)
    if (data.errors.length) {
      ElMessage.warning(`已删除 ${data.deleted} 项，部分失败：${data.errors.join('; ')}`)
    } else {
      ElMessage.success(`已删除 ${data.deleted} 项`)
    }
    clearSelection()
    clearBrowseViewCache()
    await loadView(nodeId.value)
  } catch {
    ElMessage.error('删除失败')
  } finally {
    deleting.value = false
  }
}

const loadCrumbs = async (node: NodeItem | null) => {
  const chain: Crumb[] = [{ id: null, name: '画廊' }]
  if (node == null) {
    crumbs.value = chain
    return
  }
  const ancestors =
    node.parent_id == null ? [] : (await fetchNodeAncestors(node.id)).data
  crumbs.value = [
    ...chain,
    ...ancestors.map((a) => ({ id: a.id, name: nodeLabel(a), path: a.path })),
    { id: node.id, name: nodeLabel(node), path: node.path },
  ]
}

const applyScrollY = async (top: number) => {
  await nextTick()
  await new Promise<void>((r) => requestAnimationFrame(() => r()))
  window.scrollTo(0, top)
}

const finishScrollRestore = async (id: number | null, scrollTarget: number | null) => {
  if (scrollTarget == null) return
  await applyScrollY(scrollTarget)
  clearBrowseScroll(id)
}

const cacheCurrentView = () => {
  const sort = nodeSort.value
  setBrowseViewCache(nodeId.value, sort, {
    nodes: nodes.value,
    images: images.value,
    currentNode: currentNode.value,
    scrollY: window.scrollY,
    sort,
  })
  saveBrowseScroll(nodeId.value)
}

const BATCH_SIZE = 36

const nodeListSame = (a: NodeItem[], b: NodeItem[]) =>
  a.length === b.length && a.every((item, i) => item.id === b[i]?.id)

const applyNodes = async (items: NodeItem[], seq: number) => {
  if (items.length <= BATCH_SIZE) {
    nodes.value = items
    return
  }
  nodes.value = items.slice(0, BATCH_SIZE)
  for (let i = BATCH_SIZE; i < items.length; i += BATCH_SIZE) {
    await new Promise<void>((r) => requestAnimationFrame(() => r()))
    if (seq !== loadSeq) return
    nodes.value = items.slice(0, i + BATCH_SIZE)
  }
}

const refreshTagsIfNeeded = () => {
  const ids = nodes.value.map((n) => n.id)
  if (currentNode.value) ids.push(currentNode.value.id)
  const unique = [...new Set(ids)]
  if (unique.length && unique.every((id) => id in nodeTagsMap.value)) return
  return loadNodeTags(unique)
}

const loadProgressIfNeeded = () => {
  const albums = nodes.value.filter((n) => n.node_type !== 'container' && n.image_count > 0)
  if (!albums.length) return
  if (albums.every((a) => a.id in progressPercentMap.value)) return
  return loadProgress()
}

const loadViewMeta = (node: NodeItem | null, fromCache = false) => {
  const run = () => {
    void loadCrumbs(node)
    if (fromCache) {
      void refreshTagsIfNeeded()
      void loadProgressIfNeeded()
    } else {
      void refreshTags()
      void loadProgress()
    }
  }
  if (typeof requestIdleCallback === 'function') requestIdleCallback(run)
  else setTimeout(run, 0)
}

const revalidateView = async (
  id: number,
  seq: number,
  sort: NodeSort,
  scrollTarget: number | null,
) => {
  try {
    const [nodeRes, childrenRes] = await Promise.all([fetchNode(id), fetchNodes(id, sort)])
    if (seq !== loadSeq) return
    const node = nodeRes.data
    currentNode.value = node

    if (node.node_type === 'container') {
      if (!nodeListSame(nodes.value, childrenRes.data)) {
        await applyNodes(childrenRes.data, seq)
        if (scrollTarget != null) await applyScrollY(scrollTarget)
      }
      return
    }

    const imagesRes = await fetchNodeImages(id)
    if (seq !== loadSeq) return
    images.value = imagesRes.data.items
    const sub = node.node_type === 'both' ? childrenRes.data : []
    if (!nodeListSame(nodes.value, sub)) {
      await applyNodes(sub, seq)
      if (scrollTarget != null) await applyScrollY(scrollTarget)
    }
  } catch {
    /* 后台刷新失败不影响已展示的缓存 */
  }
}

const loadView = async (id: number | null) => {
  const seq = ++loadSeq
  const sort = nodeSort.value
  const cached = getBrowseViewCache(id, sort)
  const scrollTarget = getBrowseScroll(id) ?? cached?.scrollY ?? null
  const restoreScroll = scrollTarget != null

  if (cached) {
    nodes.value = cached.nodes
    images.value = cached.images
    currentNode.value = cached.currentNode
  } else {
    nodes.value = []
    images.value = []
    if (id == null) currentNode.value = null
    else if (currentNode.value?.id !== id) currentNode.value = null
  }

  if (!restoreScroll) window.scrollTo(0, 0)
  else if (cached) await applyScrollY(scrollTarget!)

  if (cached && id != null) {
    if (currentNode.value) touchAlbumView(currentNode.value)
    loadViewMeta(currentNode.value, true)
    if (scrollTarget != null) await finishScrollRestore(id, scrollTarget)
    void revalidateView(id, seq, sort, scrollTarget)
    return
  }

  if (id == null) {
    const { data } = await fetchNodes(undefined, sort)
    if (seq !== loadSeq) return
    currentNode.value = null
    await applyNodes(data, seq)
    if (seq !== loadSeq) return
    crumbs.value = [{ id: null, name: '画廊' }]
    loadViewMeta(null)
    await finishScrollRestore(id, scrollTarget)
    return
  }

  const [nodeRes, childrenRes] = await Promise.all([fetchNode(id), fetchNodes(id, sort)])
  if (seq !== loadSeq) return

  const node = nodeRes.data
  currentNode.value = node
  touchAlbumView(node)

  if (node.node_type === 'container') {
    await applyNodes(childrenRes.data, seq)
    if (seq !== loadSeq) return
    loadViewMeta(node)
    await finishScrollRestore(id, scrollTarget)
    return
  }

  const imagesRes = await fetchNodeImages(id)
  if (seq !== loadSeq) return

  images.value = imagesRes.data.items
  await applyNodes(node.node_type === 'both' ? childrenRes.data : [], seq)
  if (seq !== loadSeq) return
  loadViewMeta(node)
  await finishScrollRestore(id, scrollTarget)
}

const goTo = (id: number | null) => {
  clearSelection()
  cacheCurrentView()
  router.push(id == null ? '/browse' : `/browse/${id}`)
}

const onTreeSelect = (id: number | null) => {
  treeDrawerOpen.value = false
  goTo(id)
}

const onOpenNode = (node: NodeItem) => {
  goTo(node.id)
}

const onToggleFavorite = async (node: NodeItem) => {
  const { data } = await toggleFavorite(node.id)
  favoriteIds.value = data.favorited
    ? [...new Set([...favoriteIds.value, node.id])]
    : favoriteIds.value.filter((id) => id !== node.id)
}

const onToggleCurrentFavorite = async () => {
  if (!currentNode.value) return
  await onToggleFavorite(currentNode.value)
}

const openReader = (page = 0) => {
  if (!currentNode.value) return
  cacheCurrentView()
  router.push({
    path: `/reader/${currentNode.value.id}`,
    query: { page, mode: 'scroll' },
  })
}

const startRead = async () => {
  if (!currentNode.value) return
  const { data } = await fetchProgress(currentNode.value.id)
  const progress = data.page_index

  if (progress <= 0) {
    openReader(0)
    return
  }

  try {
    await ElMessageBox.confirm(
      `上次阅读至第 ${progress + 1} / ${images.value.length} 页`,
      '开始阅读',
      {
        confirmButtonText: `从进度继续（第 ${progress + 1} 页）`,
        cancelButtonText: '从头开始',
        distinguishCancelAndClose: true,
      },
    )
    openReader(progress)
  } catch (action) {
    if (action === 'cancel') openReader(0)
  }
}

watch(nodeId, (id) => {
  void loadView(id)
}, { immediate: true })

onMounted(async () => {
  const [tagsRes, favIdsRes] = await Promise.all([fetchTags(), fetchFavoriteIds()])
  allTags.value = tagsRes.data
  favoriteIds.value = favIdsRes.data
})
</script>

<style scoped>
.browse {
  --dock-size: 160px;
  min-height: calc(100vh - var(--app-nav-height));
  min-height: calc(100dvh - var(--app-nav-height));
}

.layout {
  display: flex;
  min-height: calc(100vh - var(--app-nav-height));
  min-height: calc(100dvh - var(--app-nav-height));
}

.sidebar {
  width: 240px;
  flex-shrink: 0;
  overflow: hidden;
  border-right: 1px solid var(--app-border);
  background: var(--app-surface);
  transition: width 0.28s ease, border-color 0.28s ease;
}

.sidebar.collapsed {
  width: 0;
  border-right-color: transparent;
}

.sidebar-inner {
  width: 240px;
  height: 100%;
  min-height: calc(100dvh - var(--app-nav-height));
  padding: 16px 12px;
  display: flex;
  flex-direction: column;
  opacity: 1;
  transition: opacity 0.2s ease;
}

.sidebar.collapsed .sidebar-inner {
  opacity: 0;
  pointer-events: none;
}

.sidebar-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
  font-size: 13px;
  font-weight: 600;
  color: var(--app-text-secondary);
}

.toggle-btn {
  padding: 4px;
  font-size: 18px;
  min-width: auto;
}

.sidebar-tree {
  flex: 1;
  overflow: auto;
  min-height: 0;
}

.content {
  flex: 1;
  overflow: auto;
  padding: 40px calc(var(--app-page-padding) + var(--dock-size)) 60px var(--app-page-padding);
  position: relative;
}

.float-bar {
  position: fixed;
  top: calc(var(--app-nav-height) + 16px);
  right: 12px;
  z-index: 200;
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 2px;
  width: 136px;
  max-height: calc(100dvh - var(--app-nav-height) - 32px);
  overflow: auto;
  padding: 8px;
  background: color-mix(in srgb, var(--app-surface) 92%, transparent);
  border: 1px solid var(--app-border);
  border-radius: 16px;
  box-shadow: var(--app-card-shadow-hover);
  backdrop-filter: blur(12px);
}

.float-bar :deep(.el-button) {
  width: 100%;
  margin: 0;
  justify-content: center;
}

.float-bar :deep(.el-button + .el-button) {
  margin-left: 0;
}

.type-select {
  width: 100%;
}

.float-divider {
  width: auto;
  height: 1px;
  margin: 4px 2px;
  background: var(--app-border);
  flex-shrink: 0;
}

.sort-select,
.tag-scope-select {
  width: 100%;
}

.tag-scope-select :deep(.el-select__wrapper) {
  box-shadow: none;
  background: transparent;
  padding: 0 8px;
}

.sort-select :deep(.el-select__wrapper) {
  box-shadow: none;
  background: transparent;
  padding: 0 8px;
}

.page {
  max-width: var(--app-page-width);
  margin: 0 auto;
}

.page-head {
  margin-bottom: 32px;
}

.title-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
}

h1 {
  margin: 0;
  font-size: 32px;
  font-weight: 700;
  letter-spacing: -0.02em;
}

.subtitle {
  margin: 6px 0 0;
  font-size: 14px;
  color: var(--app-text-muted);
}

.node-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 10px;
}

.node-tag {
  cursor: pointer;
}

.head-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 4px;
  flex-shrink: 0;
  flex-wrap: wrap;
}

.page-head :deep(.crumb) {
  margin-bottom: 16px;
}

.search-row {
  display: flex;
  gap: 12px;
  align-items: center;
}

.search-row :deep(.search-bar.full) {
  flex: 1;
  width: auto;
  max-width: none;
}

.tag-filter {
  width: 200px;
  flex-shrink: 0;
}

.gallery {
  margin-top: 8px;
}

.section-label {
  margin: 32px 0 16px;
  font-size: 13px;
  font-weight: 600;
  color: var(--app-text-muted);
  text-transform: uppercase;
  letter-spacing: 0.06em;
}

.browse.mobile .content {
  padding-top: 24px;
  padding-right: calc(var(--app-page-padding) + var(--dock-size));
  padding-bottom: calc(24px + env(safe-area-inset-bottom, 0px));
}

@media (max-width: 767px) {
  h1 {
    font-size: 24px;
  }

  .title-row {
    flex-direction: column;
    align-items: stretch;
  }

  .head-actions {
    flex-wrap: wrap;
    justify-content: flex-start;
  }

  .search-row {
    flex-wrap: wrap;
    align-items: stretch;
  }

  .search-row :deep(.el-select) {
    width: 100% !important;
  }

}
</style>
