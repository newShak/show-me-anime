<template>
  <div class="record-table" :class="{ fullscreen: isFullscreen }">
    <div class="toolbar">
      <el-radio-group
        :model-value="statusFilter"
        size="small"
        @change="(v: DownloadRecordStatusFilter) => emit('status-change', v)"
      >
        <el-radio-button v-for="opt in statusOptions" :key="opt.value" :value="opt.value">
          {{ opt.label }}
        </el-radio-button>
      </el-radio-group>
      <div class="toolbar-right">
        <el-button
          v-if="failedTotal > 0"
          type="primary"
          size="small"
          :loading="retryingAll"
          @click="emit('retry-all-failed')"
        >
          全部重试 ({{ failedTotal }})
        </el-button>
        <span v-if="pageTotalBytes > 0" class="size-summary">本页合计 {{ formatBytes(pageTotalBytes) }}</span>
      </div>
    </div>
    <el-table v-loading="loading" :data="items" :size="isFullscreen ? 'default' : 'small'" stripe empty-text="暂无记录">
      <el-table-column label="来源" :width="isFullscreen ? 88 : 72" align="center">
        <template #default="{ row }">
          <el-tag size="small" :type="row.source === 'jm' ? 'warning' : 'info'">{{ sourceLabel(row.source) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="标题" :min-width="isFullscreen ? 200 : 120" show-overflow-tooltip>
        <template #default="{ row }">{{ row.title }}</template>
      </el-table-column>
      <el-table-column label="状态" :width="isFullscreen ? 100 : 88" align="center">
        <template #default="{ row }">
          <el-tag :type="statusType(row.status)" size="small">{{ statusLabel(row.status) }}</el-tag>
          <el-tag v-if="row.target_existed" type="info" size="small" class="skip-tag">路径已存在</el-tag>
          <el-tag v-if="row.skipped_files > 0" type="warning" size="small" class="skip-tag">
            跳过 {{ row.skipped_files }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="进度" :min-width="isFullscreen ? 240 : 180">
        <template #default="{ row }">
          <el-progress
            :percentage="row.progress"
            :status="progressStatus(row)"
            :stroke-width="8"
            :striped="isActive(row)"
            :striped-flow="isActive(row)"
          />
          <p v-if="row.message" class="msg">{{ row.message }}</p>
        </template>
      </el-table-column>
      <el-table-column label="路径" :min-width="isFullscreen ? 180 : 100" show-overflow-tooltip>
        <template #default="{ row }">{{ row.target_rel_path }}</template>
      </el-table-column>
      <el-table-column label="大小" :width="isFullscreen ? 88 : 72" align="right">
        <template #default="{ row }">{{ formatBytes(row.size_bytes) }}</template>
      </el-table-column>
      <el-table-column label="时间" :width="isFullscreen ? 168 : 140">
        <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
      </el-table-column>
      <el-table-column label="操作" :width="isFullscreen ? 200 : 180" align="center" fixed="right">
        <template #default="{ row }">
          <el-button
            v-if="isActive(row)"
            type="warning"
            link
            size="small"
            :loading="cancellingId === row.id"
            @click="emit('cancel', row)"
          >
            中断
          </el-button>
          <el-button
            v-if="row.status === 'failed'"
            type="primary"
            link
            size="small"
            :loading="retryingId === row.id"
            @click="emit('retry', row)"
          >
            重试
          </el-button>
          <el-button
            v-if="row.can_overwrite"
            type="warning"
            link
            size="small"
            :loading="overwritingId === row.id"
            @click="emit('overwrite', row)"
          >
            强制覆盖
          </el-button>
          <el-button
            v-if="canDelete(row)"
            type="danger"
            link
            size="small"
            :loading="deletingId === row.id"
            @click="emit('delete', row)"
          >
            删除
          </el-button>
        </template>
      </el-table-column>
    </el-table>
    <el-pagination
      class="pager"
      layout="total, sizes, prev, pager, next"
      :small="!isFullscreen"
      :total="total"
      :current-page="page"
      :page-size="pageSize"
      :page-sizes="[10, 20, 50]"
      @current-change="(p: number) => emit('page-change', p)"
      @size-change="(s: number) => emit('page-size-change', s)"
    />
  </div>
</template>

<script setup lang="ts">
import type { DownloadRecordStatusFilter } from '@/composables/useDownloadRecords'
import type { DownloadRecord } from '@/types/download'
import { formatBytes } from '@/utils/formatBytes'

defineProps<{
  loading: boolean
  items: DownloadRecord[]
  total: number
  pageTotalBytes: number
  page: number
  pageSize: number
  statusFilter: DownloadRecordStatusFilter
  failedTotal: number
  retryingId: string | null
  retryingAll: boolean
  overwritingId: string | null
  cancellingId: string | null
  deletingId: string | null
  isFullscreen?: boolean
}>()

const emit = defineEmits<{
  'page-change': [page: number]
  'page-size-change': [size: number]
  'status-change': [status: DownloadRecordStatusFilter]
  retry: [row: DownloadRecord]
  'retry-all-failed': []
  overwrite: [row: DownloadRecord]
  cancel: [row: DownloadRecord]
  delete: [row: DownloadRecord]
}>()

const statusOptions: { value: DownloadRecordStatusFilter; label: string }[] = [
  { value: '', label: '全部' },
  { value: 'pending', label: '等待' },
  { value: 'running', label: '下载中' },
  { value: 'done', label: '完成' },
  { value: 'failed', label: '失败' },
]

const isActive = (row: DownloadRecord) => row.status === 'pending' || row.status === 'running'
const canDelete = (row: DownloadRecord) => row.status === 'done' || row.status === 'failed'

const statusType = (status: string) => {
  if (status === 'done') return 'success'
  if (status === 'failed') return 'danger'
  if (status === 'running') return 'warning'
  return 'info'
}

const progressStatus = (row: DownloadRecord) => {
  if (row.status === 'failed') return 'exception'
  if (row.status === 'done') return 'success'
  return undefined
}

const sourceLabel = (source: string) => ({ wnacg: 'wnacg', jm: 'JM' })[source] ?? source

const statusLabel = (status: string) => {
  const map: Record<string, string> = {
    pending: '等待',
    running: '下载中',
    done: '完成',
    failed: '失败',
  }
  return map[status] ?? status
}

const formatTime = (ts: number) => new Date(ts * 1000).toLocaleString()
</script>

<style scoped>
.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
  overflow-x: auto;
}

.toolbar-right {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-shrink: 0;
}

.size-summary {
  font-size: 12px;
  color: var(--app-text-muted);
}

.msg {
  margin: 4px 0 0;
  font-size: 11px;
  color: var(--app-text-muted);
  line-height: 1.3;
}

.skip-tag {
  margin-top: 4px;
}

.pager {
  margin-top: 16px;
  justify-content: center;
}

.record-table.fullscreen {
  padding: 0 8px 16px;
}
</style>
