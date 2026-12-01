export type SuggestAlbum = { node_id: number; name: string; path: string }

export type SuggestGroup = {
  kind: 'assign' | 'create'
  collection_id: number | null
  name: string
  albums: SuggestAlbum[]
}

export type ApplyGroup = {
  kind: string
  collection_id: number | null
  name: string
  node_ids: number[]
}

export type ApplyResult = {
  written_groups: number
  added: number
  skipped: number
  stopped: boolean
  message: string
}
