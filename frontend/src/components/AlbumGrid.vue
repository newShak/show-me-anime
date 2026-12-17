<template>
  <div v-if="nodes.length" class="grid">
    <article
      v-for="node in nodes"
      :key="node.id"
      class="card"
      :class="{ selected: selectable && isSelected(node.id) }"
      @click="onCardClick(node)"
    >
      <el-checkbox
        v-if="selectable"
        class="check"
        :model-value="isSelected(node.id)"
        @click.stop
        @change="emit('toggle', node.id)"
      />
      <div class="cover-wrap">
        <div v-if="node.series_mark === 'series' || progressText(node)" class="left-badges">
          <span v-if="node.series_mark === 'series'" class="series-badge">系列</span>
          <span v-if="progressText(node)" class="progress-badge">{{ progressText(node) }}</span>
        </div>
        <span v-if="cornerText(node)" class="corner-badge">{{ cornerText(node) }}</span>
        <LazyCover
          v-if="node.cover_rel_path"
          :src="coverThumbUrl(node.id, node.cover_rel_path)"
        />
        <div v-else class="cover placeholder">📁</div>
        <button
          v-if="showFavorite"
          type="button"
          class="fav-btn"
          :class="{ active: isFavorite(node.id) }"
          aria-label="收藏"
          title="收藏"
          @click.stop="emit('toggle-favorite', node)"
        >
          <svg class="fav-icon" viewBox="0 0 24 24" aria-hidden="true">
            <path
              v-if="isFavorite(node.id)"
              fill="currentColor"
              d="M12 17.27 18.18 21l-1.64-7.03L22 9.24l-7.19-.61L12 2 9.19 8.63 2 9.24l5.46 4.73L5.82 21z"
            />
            <path
              v-else
              fill="none"
              stroke="currentColor"
              stroke-width="1.6"
              d="M12 17.27 18.18 21l-1.64-7.03L22 9.24l-7.19-.61L12 2 9.19 8.63 2 9.24l5.46 4.73L5.82 21z"
            />
          </svg>
        </button>
      </div>
      <div class="meta">
        <div class="info">
          <div class="name card-title" :title="node.path">{{ nodeLabel(node) }}</div>
          <div class="sub">{{ subText(node) }}</div>
          <div v-if="captionOf(node.id)" class="caption">{{ captionOf(node.id) }}</div>
        </div>
        <div v-if="tagsOf(node.id).length" class="tags">
          <el-tag
            v-for="tag in tagsOf(node.id)"
            :key="tag.id"
            size="small"
            class="tag-chip"
            @click.stop="emit('tag-click', tag)"
          >
            {{ tag.name }}
          </el-tag>
        </div>
      </div>
      <button
        v-if="showMenu"
        type="button"
        class="card-menu more-btn"
        aria-label="更多操作"
        @click.stop="openMenu(node, $event)"
      >
        <el-icon><MoreFilled /></el-icon>
      </button>
    </article>
  </div>
  <el-empty v-else description="暂无内容，请先扫描或添加文件夹" class="empty" />

  <Teleport to="body">
    <div
      v-if="menu"
      ref="menuPop"
      class="menu-pop"
      :style="menuStyle"
      @click.stop
    >
      <button type="button" @click="pickMenu('edit')">编辑</button>
      <button type="button" @click="pickMenu('add-tags')">标签</button>
      <button type="button" @click="pickMenu('join-collection')">加入合集</button>
      <template v-if="seriesActions && menu && isFolder(menu.node)">
        <button v-if="menu.node.series_mark !== 'series'" type="button" @click="pickMenu('mark-series')">标为系列</button>
        <button v-if="menu.node.series_mark !== 'not_series'" type="button" @click="pickMenu('mark-not-series')">不是系列</button>
        <button v-if="menu.node.series_mark" type="button" @click="pickMenu('clear-series')">清除标记</button>
        <button type="button" @click="pickMenu('mark-children')">子文件夹标为系列</button>
      </template>
      <button type="button" @click="pickMenu('move')">移动到…</button>
      <button type="button" class="danger" @click="pickMenu('delete')">删除</button>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { MoreFilled } from '@element-plus/icons-vue'
import LazyCover from '@/components/LazyCover.vue'
import type { NodeItem } from '@/types/node'
import { nodeLabel } from '@/utils/nodeLabel'
import type { TagItem } from '@/types/tag'
import { coverThumbUrl } from '@/api/nodes'

const props = withDefaults(
  defineProps<{
    nodes: NodeItem[]
    selectable?: boolean
    selectedIds?: number[]
    nodeTags?: Record<number, TagItem[]>
    progressMap?: Record<number, number>
    cornerMap?: Record<number, string>
    captionMap?: Record<number, string>
    showMenu?: boolean
    showFavorite?: boolean
    favoriteIds?: number[]
    seriesActions?: boolean
  }>(),
  { showMenu: true, showFavorite: true, seriesActions: false },
)

const emit = defineEmits<{
  open: [node: NodeItem]
  toggle: [id: number]
  edit: [node: NodeItem]
  'add-tags': [node: NodeItem]
  'join-collection': [node: NodeItem]
  move: [node: NodeItem]
  delete: [node: NodeItem]
  'series-mark': [node: NodeItem, mark: 'series' | 'not_series' | null]
  'series-children': [node: NodeItem]
  'toggle-favorite': [node: NodeItem]
  'tag-click': [tag: TagItem]
}>()

const favoriteSet = computed(() => new Set(props.favoriteIds ?? []))
const selectedSet = computed(() => new Set(props.selectedIds ?? []))

const isSelected = (id: number) => selectedSet.value.has(id)
const isFavorite = (id: number) => favoriteSet.value.has(id)
const tagsOf = (nodeId: number) => props.nodeTags?.[nodeId] ?? []

const MENU_GAP = 4
const VIEW_PAD = 8
const MENU_EST_W = 120
const MENU_EST_H = 192
const MENU_EST_H_SERIES = 320

const menu = ref<{ node: NodeItem } | null>(null)
const menuAnchor = ref<HTMLElement | null>(null)
const menuPop = ref<HTMLElement | null>(null)
const menuStyle = ref({ top: '0px', left: '0px' })

const viewportBox = () => {
  const vv = window.visualViewport
  return {
    width: vv?.width ?? window.innerWidth,
    height: vv?.height ?? window.innerHeight,
    offsetTop: vv?.offsetTop ?? 0,
    offsetLeft: vv?.offsetLeft ?? 0,
  }
}

/** 空间不足时改向上展开，并夹在当前可视区内，避免被视口下沿挡住 */
const layoutMenu = (rect: DOMRect, width: number, height: number) => {
  const vp = viewportBox()
  const anchorTop = rect.top + vp.offsetTop
  const anchorBottom = rect.bottom + vp.offsetTop
  const anchorRight = rect.right + vp.offsetLeft
  const viewTop = vp.offsetTop
  const viewBottom = vp.offsetTop + vp.height
  const viewLeft = vp.offsetLeft
  const viewRight = vp.offsetLeft + vp.width
  const spaceBelow = viewBottom - VIEW_PAD - (anchorBottom + MENU_GAP)
  const spaceAbove = anchorTop - MENU_GAP - (viewTop + VIEW_PAD)
  let top = spaceBelow >= height || spaceBelow >= spaceAbove
    ? anchorBottom + MENU_GAP
    : anchorTop - MENU_GAP - height
  const minTop = viewTop + VIEW_PAD
  const maxTop = viewBottom - VIEW_PAD - height
  top = Math.min(Math.max(minTop, top), Math.max(minTop, maxTop))
  let left = anchorRight - width
  const minLeft = viewLeft + VIEW_PAD
  const maxLeft = viewRight - VIEW_PAD - width
  left = Math.min(Math.max(minLeft, left), Math.max(minLeft, maxLeft))
  menuStyle.value = { top: `${top}px`, left: `${left}px` }
}

const placeMenu = () => {
  const anchor = menuAnchor.value
  const pop = menuPop.value
  if (!menu.value || !anchor || !pop) return
  const rect = anchor.getBoundingClientRect()
  const vp = viewportBox()
  const offscreen = rect.bottom <= 0 || rect.top >= vp.height || rect.right <= 0 || rect.left >= vp.width
  if (offscreen) {
    closeMenu()
    return
  }
  layoutMenu(rect, pop.offsetWidth, pop.offsetHeight)
}

const openMenu = (node: NodeItem, e: MouseEvent) => {
  const el = e.currentTarget as HTMLElement
  menuAnchor.value = el
  const estimate = props.seriesActions && isFolder(node) ? MENU_EST_H_SERIES : MENU_EST_H
  layoutMenu(el.getBoundingClientRect(), MENU_EST_W, estimate)
  menu.value = { node }
  nextTick(placeMenu)
}

const closeMenu = () => {
  menu.value = null
  menuAnchor.value = null
}

const onScroll = (e: Event) => {
  if (!menu.value) return
  const target = e.target
  if (target instanceof Node && menuPop.value?.contains(target)) return
  placeMenu()
}

const pickMenu = (cmd: string) => {
  const node = menu.value?.node
  if (!node) return
  onMenu(node, cmd)
  closeMenu()
}

const onDocClick = () => closeMenu()

onMounted(() => {
  document.addEventListener('click', onDocClick)
  document.addEventListener('scroll', onScroll, true)
  window.addEventListener('resize', placeMenu)
  window.visualViewport?.addEventListener('resize', placeMenu)
  window.visualViewport?.addEventListener('scroll', placeMenu)
})
onUnmounted(() => {
  document.removeEventListener('click', onDocClick)
  document.removeEventListener('scroll', onScroll, true)
  window.removeEventListener('resize', placeMenu)
  window.visualViewport?.removeEventListener('resize', placeMenu)
  window.visualViewport?.removeEventListener('scroll', placeMenu)
})

const progressText = (node: NodeItem) => {
  if (node.node_type === 'container' || node.image_count <= 0) return ''
  const pct = props.progressMap?.[node.id]
  return pct != null && pct > 0 ? `${pct}%` : ''
}

const cornerText = (node: NodeItem) => props.cornerMap?.[node.id] ?? ''
const captionOf = (id: number) => props.captionMap?.[id] ?? ''

const onMenu = (node: NodeItem, cmd: string) => {
  if (cmd === 'delete') emit('delete', node)
  else if (cmd === 'edit') emit('edit', node)
  else if (cmd === 'add-tags') emit('add-tags', node)
  else if (cmd === 'join-collection') emit('join-collection', node)
  else if (cmd === 'move') emit('move', node)
  else if (cmd === 'mark-series') emit('series-mark', node, 'series')
  else if (cmd === 'mark-not-series') emit('series-mark', node, 'not_series')
  else if (cmd === 'clear-series') emit('series-mark', node, null)
  else if (cmd === 'mark-children') emit('series-children', node)
}

const isFolder = (node: NodeItem) => node.node_type === 'container' || node.node_type === 'both'

const onCardClick = (node: NodeItem) => {
  if (props.selectable) emit('toggle', node.id)
  else emit('open', node)
}

const subText = (node: NodeItem) => {
  const parts: string[] = []
  if (node.series_mark === 'series') parts.push('系列')
  if (node.node_type !== 'container' && node.image_count > 0) parts.push(`${node.image_count} 张`)
  if (node.subdir_count > 0) parts.push(`${node.subdir_count} 个文件夹`)
  if (node.archive_count > 0) parts.push(`${node.archive_count} 个压缩包`)
  if (parts.length) return parts.join(' · ')
  if (node.node_type === 'container') return '空文件夹'
  if (node.source_type === 'zip') return `${node.image_count} 张`
  return '空相册'
}
</script>

<style scoped>
.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(var(--grid-card-min), 1fr));
  gap: 16px;
}

@media (min-width: 768px) {
.grid {
  gap: 24px;
}
}

.card {
  position: relative;
  cursor: pointer;
  background: var(--app-surface);
  border-radius: 10px;
  overflow: hidden;
  box-shadow: var(--app-card-shadow);
  transition: transform 0.2s ease, box-shadow 0.2s ease;
  border: 2px solid transparent;
  content-visibility: auto;
  contain-intrinsic-size: 200px 280px;
}

.card:hover {
  transform: translateY(-3px);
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
  z-index: 5;
}

.cover-wrap {
  position: relative;
  overflow: hidden;
  background: var(--app-cover-bg);
}

.fav-btn {
  position: absolute;
  top: 6px;
  right: 6px;
  z-index: 5;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  padding: 0;
  border: none;
  background: transparent;
  color: rgb(255 255 255 / 92%);
  cursor: pointer;
  filter: drop-shadow(0 1px 3px rgb(0 0 0 / 55%));
  transition: transform 0.15s ease, color 0.15s ease;
}

.fav-btn:hover {
  transform: scale(1.1);
  color: #ffd04b;
}

.fav-btn.active {
  color: #ffc107;
}

.fav-icon {
  width: 22px;
  height: 22px;
  display: block;
  pointer-events: none;
}

.left-badges {
  position: absolute;
  top: 8px;
  left: 8px;
  z-index: 4;
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  max-width: calc(100% - 40px);
  pointer-events: none;
}

.card:has(.check) .left-badges {
  left: 34px;
}

.series-badge,
.progress-badge,
.corner-badge {
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.4;
  color: #fff;
  pointer-events: none;
}

.series-badge {
  background: var(--el-color-primary);
}

.progress-badge {
  background: rgb(0 0 0 / 55%);
  backdrop-filter: blur(4px);
}

.corner-badge {
  position: absolute;
  top: 8px;
  right: 8px;
  z-index: 4;
  background: rgb(0 0 0 / 55%);
  backdrop-filter: blur(4px);
}

.cover-wrap:has(.corner-badge) .fav-btn {
  top: auto;
  bottom: 6px;
}

.cover-wrap :deep(.cover) {
  transition: transform 0.3s ease;
}

.cover {
  width: 100%;
  aspect-ratio: 3 / 4;
  object-fit: cover;
  display: block;
  transition: transform 0.3s ease;
}

.card:hover .cover-wrap :deep(.cover) {
  transform: scale(1.03);
}

.placeholder {
  display: flex;
  align-items: center;
  justify-content: center;
  aspect-ratio: 3 / 4;
  font-size: 48px;
}

.meta {
  padding: 12px 44px 12px 12px;
  min-height: 56px;
}

.info {
  min-width: 0;
}

.name {
  font-weight: 600;
  font-size: 15px;
}

.sub,
.caption {
  color: var(--app-text-muted);
  font-size: 13px;
  margin-top: 4px;
}

.tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 8px;
}

.tag-chip {
  cursor: pointer;
}

.card-menu {
  position: absolute;
  right: 8px;
  bottom: 8px;
  z-index: 5;
}

.more-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  padding: 0;
  margin: 0;
  border: none;
  background: transparent;
  color: var(--app-text-muted);
  font-size: 18px;
  line-height: 1;
  cursor: pointer;
  transition: color 0.15s ease;
}

.more-btn:hover {
  color: var(--app-text);
}

.menu-pop {
  position: fixed;
  z-index: 3000;
  min-width: 120px;
  max-height: calc(100dvh - 16px);
  padding: 4px;
  border: 1px solid var(--app-border);
  border-radius: 8px;
  background: var(--app-surface);
  box-shadow: var(--app-card-shadow-hover);
  overflow-y: auto;
  overscroll-behavior: contain;
}

.menu-pop button {
  display: block;
  width: 100%;
  padding: 8px 12px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--app-text);
  font-size: 14px;
  text-align: left;
  cursor: pointer;
}

.menu-pop button:hover {
  background: color-mix(in srgb, var(--el-color-primary) 10%, transparent);
}

.menu-pop button.danger {
  color: var(--el-color-danger);
}

.danger {
  color: var(--el-color-danger);
}

.empty {
  margin: 60px auto;
}
</style>
