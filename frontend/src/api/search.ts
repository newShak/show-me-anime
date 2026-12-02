import { http } from './http'
import type { SearchResponse, TagSearchMode } from '@/types/search'
export type SearchParams = {
  q?: string
  tagIds?: number[]
  tagMode?: TagSearchMode
  nodeTypes?: string[]
  match?: 'title'
  sortBy?: 'name' | 'mtime'
  sortOrder?: 'asc' | 'desc'
  limit?: number
  offset?: number
}

export const searchNodes = ({
  q,
  tagIds,
  tagMode = 'or',
  nodeTypes,
  match,
  sortBy,
  sortOrder,
  limit = 20,
  offset = 0,
}: SearchParams) =>
  http.get<SearchResponse>('/search', {
    params: {
      ...(q ? { q } : {}),
      ...(tagIds?.length ? { tags: tagIds.join(','), tag_mode: tagMode } : {}),
      ...(nodeTypes?.length ? { node_types: nodeTypes.join(',') } : {}),
      ...(match ? { match } : {}),
      ...(sortBy ? { sort_by: sortBy, sort_order: sortOrder ?? 'asc' } : {}),
      limit,
      offset,
    },
  })
