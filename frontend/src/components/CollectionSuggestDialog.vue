<template>
  <el-dialog
    :model-value="modelValue"
    :title="mode === 'gather' ? '搜集未分组' : '整理未分组'"
    width="min(720px, 92vw)"
    @close="emit('update:modelValue', false)"
  >
    <el-skeleton v-if="loading || !loaded" :rows="4" animated />
    <el-empty v-else-if="!groups.length" description="没有可整理的相册" />
    <div v-else class="groups">
      <section v-for="(group, index) in groups" :key="index" class="group">
        <el-checkbox
          :model-value="groupChecked(index)"
          :indeterminate="groupIndeterminate(index)"
          @change="(value: boolean | string | number) => setGroup(index, Boolean(value))"
        >
          {{ group.kind === 'assign' ? `加入「${group.name}」` : `新建「${group.name}」` }}
        </el-checkbox>
        <div v-for="album in group.albums" :key="album.node_id" class="album">
          <el-checkbox
            :model-value="picked.has(key(index, album.node_id))"
            @change="(value: boolean | string | number) => setAlbum(index, album.node_id, Boolean(value))"
          />
          <span class="name" :title="album.name">{{ album.name }}</span>
          <span class="path" :title="album.path">{{ album.path }}</span>
        </div>
      </section>
    </div>
    <template #footer>
      <el-button :disabled="!picked.size || writing" @click="submit(false)">写入勾选</el-button>
      <el-button type="primary" :disabled="!groups.length || writing" @click="submit(true)">全部写入</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { applyCollectionSuggestions, suggestCollections } from '@/api/collections'
import { apiErrorMessage } from '@/api/http'
import type { ApplyGroup, SuggestGroup } from '@/types/aiCollection'

const props = defineProps<{
  modelValue: boolean
  mode: 'organize' | 'gather'
  collectionId?: number
}>()

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  done: []
}>()

const loading = ref(false)
const loaded = ref(false)
const writing = ref(false)
const groups = ref<SuggestGroup[]>([])
const picked = ref(new Set<string>())

const key = (index: number, nodeId: number) => `${index}:${nodeId}`

const groupKeys = (index: number) => groups.value[index].albums.map((album) => key(index, album.node_id))

const groupChecked = (index: number) => {
  const keys = groupKeys(index)
  return keys.length > 0 && keys.every((item) => picked.value.has(item))
}

const groupIndeterminate = (index: number) => {
  const keys = groupKeys(index)
  const count = keys.filter((item) => picked.value.has(item)).length
  return count > 0 && count < keys.length
}

const replacePicked = (next: Set<string>) => {
  picked.value = next
}

const setGroup = (index: number, on: boolean) => {
  const next = new Set(picked.value)
  for (const item of groupKeys(index)) {
    if (on) next.add(item)
    else next.delete(item)
  }
  replacePicked(next)
}

const setAlbum = (index: number, nodeId: number, on: boolean) => {
  const next = new Set(picked.value)
  const item = key(index, nodeId)
  if (on) next.add(item)
  else next.delete(item)
  replacePicked(next)
}

const load = async () => {
  loading.value = true
  loaded.value = false
  groups.value = []
  picked.value = new Set()
  try {
    const { data } = await suggestCollections({
      mode: props.mode,
      collection_id: props.collectionId,
    })
    groups.value = data.groups
    loaded.value = true
  } catch (err) {
    ElMessage.error(apiErrorMessage(err, '模型请求失败'))
    emit('update:modelValue', false)
  } finally {
    loading.value = false
  }
}

const chosenGroups = (all: boolean): ApplyGroup[] => {
  const ready: ApplyGroup[] = []
  let skippedCreate = false
  for (const [index, group] of groups.value.entries()) {
    const ids = group.albums
      .map((album) => album.node_id)
      .filter((nodeId) => all || picked.value.has(key(index, nodeId)))
    if (!ids.length) continue
    if (group.kind === 'create' && ids.length < 2) {
      skippedCreate = true
      continue
    }
    ready.push({ kind: group.kind, collection_id: group.collection_id, name: group.name, node_ids: ids })
  }
  if (skippedCreate) ElMessage.warning('有新建组不足两本，已跳过')
  return ready
}

const submit = async (all: boolean) => {
  const payload = chosenGroups(all)
  if (!payload.length) return
  writing.value = true
  try {
    const { data } = await applyCollectionSuggestions(payload)
    if (data.message) ElMessage.warning(data.message)
    else ElMessage.success('已写入')
    emit('done')
    emit('update:modelValue', false)
  } catch (err) {
    ElMessage.error(apiErrorMessage(err, '写入失败'))
  } finally {
    writing.value = false
  }
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) load()
  },
)
</script>

<style scoped>
.groups {
  display: flex;
  flex-direction: column;
  gap: 16px;
  max-height: 60vh;
  overflow: auto;
}
.group {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.album {
  display: grid;
  grid-template-columns: 24px minmax(0, 1fr) minmax(0, 1fr);
  gap: 8px;
  align-items: center;
  margin-left: 24px;
}
.name,
.path {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.path {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
</style>
