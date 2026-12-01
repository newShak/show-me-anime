import { http } from './http'

export const testAi = (body: { ai_base_url: string; ai_api_key: string; ai_model: string }) =>
  http.post<{ ok: boolean }>('/ai/test', body, { timeout: 35000 })
