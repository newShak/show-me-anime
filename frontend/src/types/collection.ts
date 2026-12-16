export type ChapterItem = {
  node_id: number
  name: string
  display_name?: string | null
  image_count: number
  cover_rel_path: string | null
  sort_order: number
}

export type CollectionSummary = {
  id: number
  name: string
  chapter_count: number
  image_count: number
  cover_node_id: number | null
  cover_rel_path: string | null
  updated_at: number
}

export type CollectionDetail = CollectionSummary & {
  cover_choice_node_id: number | null
  chapters: ChapterItem[]
}

export type ChapterAddResult = {
  added: number
  skipped: number
  chapters: ChapterItem[]
}
