<template>
  <div class="history-page">
    <header class="head">
      <el-button text class="back" @click="router.back()">← 返回</el-button>
      <h1>历史记录</h1>
      <span v-if="total" class="count">共 {{ total }} 条</span>
    </header>

    <el-skeleton v-if="loading" :rows="4" animated />

    <el-collapse v-else-if="groups.length" v-model="opened" class="days">
      <el-collapse-item v-for="group in groups" :key="group.date" :name="group.date">
        <template #title>
          <span class="day-title">{{ group.label }}</span>
          <span class="day-count">{{ group.items.length }} 条</span>
        </template>
        <AlbumGrid
          :nodes="visibleItems(group)"
          :node-tags="nodeTagsMap"
          :favorite-ids="favoriteIds"
          :corner-map="cornerMap"
          :caption-map="captionMap"
          :show-menu="false"
          @open="openNode"
          @toggle-favorite="onToggleFavorite"
        />
        <div v-if="group.visibleCount < group.items.length" class="more">
          <el-button text @click="showMore(group)">
            展开更多
            <el-icon class="more-icon"><ArrowDown /></el-icon>
          </el-button>
        </div>
      </el-collapse-item>
    </el-collapse>

    <el-empty v-else description="还没有观看记录" />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ArrowDown } from '@element-plus/icons-vue'
import AlbumGrid from '@/components/AlbumGrid.vue'
import { fetchRecentViewed, touchAlbumView, toggleFavorite as apiToggleFavorite } from '@/api/library'
import { useNodeGridMeta } from '@/composables/useNodeGridMeta'
import { recentAddedDayKey, recentAddedDayLabel } from '@/composables/useRecentAddedRange'
import type { NodeItem, RecentViewItem } from '@/types/node'

const PREVIEW = 8

type DayGroup = {
  date: string
  label: string
  items: RecentViewItem[]
  visibleCount: number
}

const router = useRouter()
const loading = ref(true)
const items = ref<RecentViewItem[]>([])
const groups = ref<DayGroup[]>([])
const opened = ref<string[]>([])

const { nodeTagsMap, favoriteIds, loadFavoriteIds, loadMeta } = useNodeGridMeta()

const total = computed(() => items.value.length)

const formatClock = (ts: number) => {
  const d = new Date(ts * 1000)
  const hh = String(d.getHours()).padStart(2, '0')
  const mm = String(d.getMinutes()).padStart(2, '0')
  return `观看 ${hh}:${mm}`
}

const pageLabel = (item: RecentViewItem) => {
  if (item.page_index == null || item.image_count <= 0) return ''
  const page = Math.min(item.page_index + 1, item.image_count)
  return `${page}/${item.image_count}`
}

const cornerMap = computed(() => {
  const map: Record<number, string> = {}
  for (const item of items.value) {
    const label = pageLabel(item)
    if (label) map[item.id] = label
  }
  return map
})

const captionMap = computed(() => {
  const map: Record<number, string> = {}
  for (const item of items.value) map[item.id] = formatClock(item.viewed_at)
  return map
})

const buildGroups = (list: RecentViewItem[]) => {
  const map = new Map<string, RecentViewItem[]>()
  for (const item of list) {
    const key = recentAddedDayKey(item.viewed_at)
    const bucket = map.get(key) ?? []
    bucket.push(item)
    map.set(key, bucket)
  }
  return [...map.entries()]
    .sort(([a], [b]) => b.localeCompare(a))
    .map(([date, nodes]) => ({
      date,
      label: recentAddedDayLabel(date),
      items: nodes,
      visibleCount: Math.min(PREVIEW, nodes.length),
    }))
}

const visibleItems = (group: DayGroup) => group.items.slice(0, group.visibleCount)

const showMore = (group: DayGroup) => {
  group.visibleCount = Math.min(group.visibleCount + PREVIEW, group.items.length)
}

const load = async () => {
  loading.value = true
  try {
    const { data } = await fetchRecentViewed(100)
    items.value = data
    groups.value = buildGroups(data)
    opened.value = groups.value[0] ? [groups.value[0].date] : []
    await loadMeta(data)
  } finally {
    loading.value = false
  }
}

const openNode = (node: NodeItem) => {
  touchAlbumView(node)
  router.push(`/browse/${node.id}`)
}

const onToggleFavorite = async (node: NodeItem) => {
  const { data } = await apiToggleFavorite(node.id)
  favoriteIds.value = data.favorited
    ? [...new Set([...favoriteIds.value, node.id])]
    : favoriteIds.value.filter((id) => id !== node.id)
}

onMounted(async () => {
  await loadFavoriteIds()
  await load()
})
</script>

<style scoped>
.history-page {
  max-width: var(--app-page-width);
  margin: 0 auto;
  padding: 32px var(--app-page-padding) 60px;
}

.head {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 24px;
}

.back {
  padding-left: 0;
}

h1 {
  margin: 0;
  font-size: 22px;
  font-weight: 700;
  letter-spacing: -0.02em;
}

.count {
  font-size: 13px;
  color: var(--app-text-muted);
}

.days {
  border: none;
}

.days :deep(.el-collapse-item__header) {
  height: auto;
  min-height: 48px;
  line-height: 1.4;
  padding: 8px 0;
  background: transparent;
  border-bottom: 1px solid var(--app-border);
  font-size: 16px;
  font-weight: 600;
}

.days :deep(.el-collapse-item__wrap) {
  background: transparent;
  border-bottom: none;
}

.days :deep(.el-collapse-item__content) {
  padding: 16px 0 8px;
}

.day-title {
  margin-right: 10px;
}

.day-count {
  font-size: 13px;
  font-weight: 400;
  color: var(--app-text-muted);
}

.more {
  margin-top: 8px;
  text-align: center;
}

.more-icon {
  margin-left: 4px;
}
</style>
