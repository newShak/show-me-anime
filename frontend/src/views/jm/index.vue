<template>
  <div class="jm-page">
    <header class="head">
      <div>
        <h1>JM 查询</h1>
        <p class="sub">输入数字号，查询 18comic.vip 上的标题、封面、页数和预览</p>
      </div>
      <div class="head-actions">
        <el-button @click="recordsOpen = true">下载记录</el-button>
        <el-button :icon="FullScreen" title="全屏查看下载记录" @click="openRecordsFullscreen" />
      </div>
    </header>

    <div class="search-row">
      <el-input v-model="number" clearable placeholder="621947" @keyup.enter="onSearch">
        <template #prepend>jm</template>
      </el-input>
      <el-button type="primary" :loading="loading" @click="onSearch">查询</el-button>
    </div>

    <el-skeleton v-if="loading" :rows="6" animated />
    <el-empty v-else-if="!album" description="输入 JM 号后查询" />
    <section v-else class="result">
      <div class="summary">
        <img :src="album.cover_url" class="cover" alt="" />
        <div class="info">
          <h2>{{ album.title }}</h2>
          <div class="meta-row">
            <el-tag>{{ album.page_count }}P</el-tag>
            <el-tag v-for="tag in album.tags" :key="tag" size="small" type="info">{{ tag }}</el-tag>
          </div>
          <div>
            <el-button @click="goWnacg">按名称搜索wnacg</el-button>
            <el-button type="primary" @click="downloadOpen = true">下载到画廊</el-button>
          </div>
        </div>
      </div>

      <img v-if="activeUrl" :src="activeUrl" class="preview-large" alt="" />
      <div v-if="previewUrls.length" class="grid">
        <button
          v-for="(url, index) in previewUrls"
          :key="url"
          type="button"
          class="thumb"
          :class="{ active: index === active }"
          @click="active = index"
        >
          <img :src="url" alt="" loading="lazy" />
        </button>
      </div>
      <el-empty v-else description="没有预览图" />
    </section>
    <DownloadDetailDialog v-model="downloadOpen" :item="downloadItem" />
    <DownloadRecordDrawer ref="recordsRef" v-model="recordsOpen" />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { FullScreen } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { fetchJmAlbum, jmPreviewUrl } from '@/api/jm'
import DownloadRecordDrawer from '@/components/DownloadRecordDrawer.vue'
import { apiErrorMessage } from '@/api/http'
import DownloadDetailDialog from '@/components/DownloadDetailDialog.vue'
import type { JmAlbum } from '@/types/jm'
import type { RemoteAlbum } from '@/types/download'

const route = useRoute()
const router = useRouter()
const number = ref('')
const loading = ref(false)
const album = ref<JmAlbum | null>(null)
const active = ref(0)
const downloadOpen = ref(false)
const recordsOpen = ref(false)
const recordsRef = ref<{ openFullscreen: () => void } | null>(null)
const openRecordsFullscreen = () => recordsRef.value?.openFullscreen()

const downloadItem = computed<RemoteAlbum | null>(() => {
  if (!album.value) return null
  return {
    source: 'jm',
    id: album.value.id,
    title: album.value.title,
    cover_url: album.value.cover_url,
    page_count: album.value.page_count,
    category: null,
    language: null,
    tags: album.value.tags,
  }
})

const previewUrls = computed(() => {
  if (!album.value) return []
  return Array.from({ length: album.value.page_count }, (_, index) => jmPreviewUrl(album.value!.id, index))
})
const activeUrl = computed(() => previewUrls.value[active.value] ?? '')

const albumId = (raw: string) => raw.trim().replace(/^jm/i, '')

const load = async (id: string) => {
  loading.value = true
  active.value = 0
  try {
    const { data } = await fetchJmAlbum(id)
    album.value = data
  } catch (err) {
    album.value = null
    ElMessage.error(apiErrorMessage(err, '查询失败'))
  } finally {
    loading.value = false
  }
}

const onSearch = async () => {
  const id = albumId(number.value)
  if (!/^\d+$/.test(id)) {
    ElMessage.warning('请输入数字 JM 号')
    return
  }
  number.value = id
  if (route.query.id === id) {
    await load(id)
    return
  }
  await router.replace({ path: '/jm', query: { id } })
}

const goWnacg = () => {
  if (!album.value) return
  router.push({ path: '/download', query: { q: album.value.title } })
}

const syncFromRoute = (value: unknown) => {
  const id = typeof value === 'string' ? albumId(value) : ''
  if (!/^\d+$/.test(id)) return
  number.value = id
  if (album.value?.id === id) return
  load(id)
}

onMounted(() => syncFromRoute(route.query.id))
watch(() => route.query.id, syncFromRoute)
</script>

<style scoped>
.jm-page {
  max-width: var(--app-page-width);
  margin: 0 auto;
  padding: 24px var(--app-page-padding) 48px;
}

.head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 20px;
}

.head-actions {
  display: flex;
  gap: 8px;
  flex-shrink: 0;
}

h1,
h2 {
  margin: 0;
}

h1 {
  font-size: 28px;
}

.sub {
  margin: 8px 0 0;
  font-size: 14px;
  color: var(--app-text-muted);
}

.search-row {
  display: flex;
  gap: 12px;
  margin-bottom: 24px;
}

.search-row .el-input {
  flex: 1;
  max-width: 420px;
}

.summary {
  display: flex;
  gap: 20px;
  margin-bottom: 24px;
}

.cover {
  width: 180px;
  border-radius: 8px;
  object-fit: cover;
  background: var(--app-border);
}

.info {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 12px;
}

.meta-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.preview-large {
  display: block;
  max-width: 100%;
  max-height: 72vh;
  margin: 0 auto 16px;
  border-radius: 8px;
}

.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(96px, 1fr));
  gap: 8px;
}

.thumb {
  padding: 0;
  border: 2px solid transparent;
  border-radius: 6px;
  background: transparent;
  cursor: pointer;
  overflow: hidden;
}

.thumb.active {
  border-color: var(--el-color-primary);
}

.thumb img {
  display: block;
  width: 100%;
  aspect-ratio: 3 / 4;
  object-fit: cover;
}

@media (max-width: 767px) {
  .summary {
    flex-direction: column;
  }

  .cover {
    width: min(180px, 46vw);
  }

  .search-row .el-input {
    max-width: none;
  }
}
</style>
