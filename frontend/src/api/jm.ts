import { http } from './http'
import type { JmAlbum } from '@/types/jm'

export const fetchJmAlbum = (id: string) =>
  http.get<JmAlbum>('/jm/album', { params: { id }, timeout: 30000 })

export const jmPreviewUrl = (id: string, index: number) => `/api/jm/preview?id=${id}&n=${index}`
