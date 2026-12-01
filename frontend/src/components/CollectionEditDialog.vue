<template>
  <el-dialog
    :model-value="modelValue"
    title="编辑合集"
    width="min(480px, 92vw)"
    @close="emit('update:modelValue', false)"
  >
    <el-form label-position="top">
      <el-form-item label="名称">
        <el-input v-model="name" maxlength="200" />
      </el-form-item>
      <el-form-item label="封面">
        <el-radio-group v-model="coverChoice" class="covers">
          <el-radio value="auto">自动（第一话）</el-radio>
          <el-radio v-for="chapter in detail?.chapters ?? []" :key="chapter.node_id" :value="chapter.node_id">
            {{ chapter.name }}
          </el-radio>
        </el-radio-group>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="emit('update:modelValue', false)">取消</el-button>
      <el-button type="primary" :loading="saving" @click="save">保存</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { updateCollection } from '@/api/collections'
import { apiErrorMessage } from '@/api/http'
import type { CollectionDetail } from '@/types/collection'

const props = defineProps<{ modelValue: boolean; detail: CollectionDetail | null }>()
const emit = defineEmits<{ 'update:modelValue': [boolean]; saved: [] }>()

const name = ref('')
const coverChoice = ref<number | 'auto'>('auto')
const saving = ref(false)

watch(
  () => [props.modelValue, props.detail] as const,
  ([open, detail]) => {
    if (!open || !detail) return
    name.value = detail.name
    coverChoice.value = detail.cover_choice_node_id ?? 'auto'
  },
  { immediate: true },
)

const save = async () => {
  if (!props.detail) return
  saving.value = true
  try {
    await updateCollection(props.detail.id, {
      name: name.value.trim(),
      cover_node_id: coverChoice.value === 'auto' ? null : coverChoice.value,
    })
    emit('saved')
    emit('update:modelValue', false)
  } catch (err) {
    ElMessage.error(apiErrorMessage(err, '保存失败'))
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.covers {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
}
</style>
