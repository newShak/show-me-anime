import { http } from './http'
import type { SearchResponse, TagSearchMode } from '@/types/search'
export type SearchParams = {
  q?: string
  tagIds?: number[]
  tagMode?: TagSearchMode
  nodeTypes?: string[]
  limit?: number
  offset?: number
}

export const searchNodes = ({
  q,
  tagIds,
  tagMode = 'or',
  nodeTypes,
  limit = 20,
  offset = 0,
}: SearchParams) =>
  http.get<SearchResponse>('/search', {
    params: {
      ...(q ? { q } : {}),
      ...(tagIds?.length ? { tags: tagIds.join(','), tag_mode: tagMode } : {}),
      ...(nodeTypes?.length ? { node_types: nodeTypes.join(',') } : {}),
      limit,
      offset,
    },
  })
