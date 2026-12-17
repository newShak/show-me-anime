import type { NodeItem } from '@/types/node'
import type { TagItem } from '@/types/tag'

export type SearchViewSnapshot = {
  items: NodeItem[]
  total: number
  offset: number
  nodeTags: Record<number, TagItem[]>
  progress: Record<number, number>
}

const store = new Map<string, SearchViewSnapshot>()

/** 同一关键词和标签才恢复同一份结果。 */
export const searchViewKey = (
  q: string,
  tagIds: number[],
  tagMode: string,
  sort = 'name:asc',
  nodeTypes: string[] = [],
) =>
  `${q.trim()}\n${[...tagIds].sort((a, b) => a - b).join(',')}\n${tagMode}\n${sort}\n${[...nodeTypes].sort().join(',')}`

/** 取出离开搜索页时的结果。 */
export const getSearchViewCache = (key: string): SearchViewSnapshot | null => {
  const hit = store.get(key)
  if (!hit) return null
  return {
    ...hit,
    items: [...hit.items],
    nodeTags: { ...hit.nodeTags },
    progress: { ...hit.progress },
  }
}

/** 记住当前已加载的搜索结果，返回后不必从第一页重来。 */
export const setSearchViewCache = (key: string, snapshot: SearchViewSnapshot) => {
  store.set(key, {
    ...snapshot,
    items: [...snapshot.items],
    nodeTags: { ...snapshot.nodeTags },
    progress: { ...snapshot.progress },
  })
}
