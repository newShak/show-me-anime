import { http } from './http'
import type { ApplyGroup, ApplyResult, SuggestGroup } from '@/types/aiCollection'
import type { ChapterAddResult, CollectionDetail, CollectionSummary } from '@/types/collection'

export const fetchCollections = () => http.get<CollectionSummary[]>('/collections')

export const fetchCollection = (id: number) => http.get<CollectionDetail>(`/collections/${id}`)

export const createCollection = (name: string) =>
  http.post<CollectionDetail>('/collections', { name })

export const updateCollection = (
  id: number,
  body: { name?: string; cover_node_id?: number | null },
) => http.patch<CollectionDetail>(`/collections/${id}`, body)

export const deleteCollection = (id: number) => http.delete(`/collections/${id}`)

export const deleteAllCollections = () => http.delete<{ ok: boolean; deleted: number }>('/collections')

export const addCollectionChapters = (id: number, nodeIds: number[]) =>
  http.post<ChapterAddResult>(`/collections/${id}/chapters`, { node_ids: nodeIds })

export const removeCollectionChapter = (id: number, nodeId: number) =>
  http.delete<CollectionDetail>(`/collections/${id}/chapters/${nodeId}`)

export const reorderCollectionChapters = (id: number, nodeIds: number[]) =>
  http.put<CollectionDetail>(`/collections/${id}/chapters/order`, { node_ids: nodeIds })

export const suggestCollections = (body: { mode: 'organize' | 'gather'; collection_id?: number }) =>
  http.post<{ groups: SuggestGroup[] }>('/collections/suggest', body, { timeout: 180000 })

export const applyCollectionSuggestions = (groups: ApplyGroup[]) =>
  http.post<ApplyResult>('/collections/suggest/apply', { groups })
