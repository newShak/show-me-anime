<template>
  <el-dialog
    :model-value="modelValue"
    title="编辑合集"
    width="min(640px, 92vw)"
    @close="emit('update:modelValue', false)"
  >
    <el-form label-position="top">
      <el-form-item label="名称">
        <el-input v-model="name" maxlength="200" />
      </el-form-item>
      <el-form-item label="封面">
        <div class="covers">
          <button type="button" class="choice" :class="{ active: coverChoice === 'auto' }" @click="coverChoice = 'auto'">
            <LazyCover
              v-if="firstCover?.cover_rel_path"
              :src="coverThumbUrl(firstCover.node_id, firstCover.cover_rel_path)"
            />
            <div v-else class="placeholder">自动</div>
            <span>自动（第一话）</span>
          </button>
          <button
            v-for="chapter in detail?.chapters ?? []"
            :key="chapter.node_id"
            type="button"
            class="choice"
            :class="{ active: coverChoice === chapter.node_id }"
            @click="coverChoice = chapter.node_id"
          >
            <LazyCover
              v-if="chapter.cover_rel_path"
              :src="coverThumbUrl(chapter.node_id, chapter.cover_rel_path)"
            />
            <div v-else class="placeholder">无封面</div>
            <span>{{ nodeLabel(chapter) }}</span>
          </button>
        </div>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="emit('update:modelValue', false)">取消</el-button>
      <el-button type="primary" :loading="saving" @click="save">保存</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { updateCollection } from '@/api/collections'
import { apiErrorMessage } from '@/api/http'
import { coverThumbUrl } from '@/api/nodes'
import LazyCover from '@/components/LazyCover.vue'
import type { CollectionDetail } from '@/types/collection'
import { nodeLabel } from '@/utils/nodeLabel'

const props = defineProps<{ modelValue: boolean; detail: CollectionDetail | null }>()
const emit = defineEmits<{ 'update:modelValue': [boolean]; saved: [] }>()

const name = ref('')
const coverChoice = ref<number | 'auto'>('auto')
const saving = ref(false)
const firstCover = computed(() => props.detail?.chapters[0] ?? null)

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
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(96px, 1fr));
  gap: 10px;
  width: 100%;
  max-height: 380px;
  overflow: auto;
}

.choice {
  min-width: 0;
  padding: 6px;
  border: 2px solid var(--app-border);
  border-radius: 8px;
  background: var(--app-surface);
  color: var(--app-text);
  cursor: pointer;
}

.choice.active {
  border-color: var(--el-color-primary);
}

.choice :deep(.cover),
.placeholder {
  width: 100%;
  aspect-ratio: 3 / 4;
  border-radius: 6px;
  object-fit: cover;
  background: var(--app-cover-bg);
}

.placeholder {
  display: grid;
  place-items: center;
  color: var(--app-text-muted);
  font-size: 12px;
}

.choice span {
  display: block;
  margin-top: 6px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
}
</style>
