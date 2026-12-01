<template>
  <div class="ai-settings">
    <el-card shadow="never" class="panel">
      <template #header><span class="panel-title">AI 配置</span></template>
      <el-form v-if="ready" label-width="96px" class="settings-form">
        <el-form-item label="接口地址">
          <el-input v-model="baseUrl" placeholder="https://api.deepseek.com" />
          <span class="hint">OpenAI 兼容地址，不要带 /chat/completions</span>
        </el-form-item>
        <el-form-item label="密钥">
          <el-input v-model="apiKey" type="password" show-password />
        </el-form-item>
        <el-form-item label="模型">
          <el-input v-model="model" placeholder="deepseek-flash" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="saving" @click="onSave">保存配置</el-button>
          <el-button :loading="testing" @click="onTest">测试连接</el-button>
        </el-form-item>
      </el-form>
      <el-skeleton v-else :rows="4" animated />
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { testAi } from '@/api/ai'
import { apiErrorMessage } from '@/api/http'
import { fetchSettings, saveSettings } from '@/api/settings'

const ready = ref(false)
const saving = ref(false)
const testing = ref(false)
const baseUrl = ref('')
const apiKey = ref('')
const model = ref('')

const load = async () => {
  const { data } = await fetchSettings()
  baseUrl.value = data.ai_base_url
  apiKey.value = data.ai_api_key
  model.value = data.ai_model
  ready.value = true
}

const onSave = async () => {
  saving.value = true
  try {
    const { data } = await saveSettings({
      ai_base_url: baseUrl.value,
      ai_api_key: apiKey.value,
      ai_model: model.value,
    })
    baseUrl.value = data.ai_base_url
    apiKey.value = data.ai_api_key
    model.value = data.ai_model
    ElMessage.success(data.message ?? '配置已保存')
  } catch (err) {
    ElMessage.error(apiErrorMessage(err, '保存失败'))
  } finally {
    saving.value = false
  }
}

const onTest = async () => {
  testing.value = true
  try {
    await testAi({ ai_base_url: baseUrl.value, ai_api_key: apiKey.value, ai_model: model.value })
    ElMessage.success('连接成功')
  } catch (err) {
    ElMessage.error(apiErrorMessage(err, '模型请求失败'))
  } finally {
    testing.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.ai-settings {
  max-width: 760px;
}
.panel-title {
  font-weight: 600;
}
.hint {
  display: block;
  margin-top: 4px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.4;
}
</style>
