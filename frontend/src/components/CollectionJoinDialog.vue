<template>
  <el-dialog
    :model-value="modelValue"
    title="加入合集"
    width="min(440px, 92vw)"
    @open="load"
    @close="emit('update:modelValue', false)"
  >
    <el-select v-model="selectedId" clearable placeholder="选择已有合集" style="width: 100%">
      <el-option v-for="item in items" :key="item.id" :label="item.name" :value="item.id" />
    </el-select>
    <el-input v-model="newName" maxlength="200" placeholder="或填写新合集名称" style="margin-top: 12px" />
    <template #footer>
      <el-button @click="emit('update:modelValue', false)">取消</el-button>
      <el-button type="primary" :disabled="!canSubmit" :loading="saving" @click="confirm">加入</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { addCollectionChapters, createCollection, fetchCollections } from '@/api/collections'
import { apiErrorMessage } from '@/api/http'
import type { CollectionSummary } from '@/types/collection'

const props = defineProps<{ modelValue: boolean; nodeIds: number[] }>()
const emit = defineEmits<{ 'update:modelValue': [boolean]; done: [] }>()

const items = ref<CollectionSummary[]>([])
const selectedId = ref<number | null>(null)
const newName = ref('')
const saving = ref(false)
const canSubmit = computed(() => Boolean(newName.value.trim() || selectedId.value))

const load = async () => {
  selectedId.value = null
  newName.value = ''
  items.value = (await fetchCollections()).data
}

const confirm = async () => {
  saving.value = true
  try {
    let id = selectedId.value
    const name = newName.value.trim()
    if (name) id = (await createCollection(name)).data.id
    if (id == null) return
    const { data } = await addCollectionChapters(id, props.nodeIds)
    ElMessage.success(data.skipped ? `已加入 ${data.added} 话，跳过 ${data.skipped}` : `已加入 ${data.added} 话`)
    emit('done')
    emit('update:modelValue', false)
  } catch (err) {
    ElMessage.error(apiErrorMessage(err, '加入失败'))
  } finally {
    saving.value = false
  }
}
</script>
