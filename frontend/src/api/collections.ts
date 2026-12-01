import { http } from './http'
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

export const addCollectionChapters = (id: number, nodeIds: number[]) =>
  http.post<ChapterAddResult>(`/collections/${id}/chapters`, { node_ids: nodeIds })

export const removeCollectionChapter = (id: number, nodeId: number) =>
  http.delete<CollectionDetail>(`/collections/${id}/chapters/${nodeId}`)

export const reorderCollectionChapters = (id: number, nodeIds: number[]) =>
  http.put<CollectionDetail>(`/collections/${id}/chapters/order`, { node_ids: nodeIds })
