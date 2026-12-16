export type DownloadSource = {
  id: string
  name: string
  mock: boolean
}

export type RemoteAlbum = {
  source: string
  id: string
  title: string
  cover_url: string
  page_count: number | null
  category: string | null
  language: string | null
  tags: string[]
}

export type RemoteSearchResult = {
  items: RemoteAlbum[]
  total: number
  page: number
  page_size: number
}

export type BrowseNavItem = {
  label: string
  cate_id: number | null
  children: BrowseNavItem[]
}

export type RemoteBrowseResult = {
  items: RemoteAlbum[]
  total: number
  page: number
  page_size: number
  cate_id: number | null
  title: string
  nav: BrowseNavItem[]
}

export type RemoteChapter = {
  id: string
  index: number
  name: string
  page_count: number
}

export type RemoteDetail = {
  source: string
  id: string
  title: string
  page_count: number
  cover_url: string
  preview_urls: string[]
  preview_has_more: boolean
  preview_total: number
  category: string | null
  language: string | null
  tags: string[]
  is_series: boolean
  chapter_count: number
  chapters: RemoteChapter[]
  default_target_rel_path: string
  default_parent_rel_path: string
}

export type RemotePreviewBatch = {
  preview_urls: string[]
  offset: number
  count: number
  total: number
  has_more: boolean
}

export type DownloadJob = {
  id: string
  source: string
  album_id: string
  title: string
  target_rel_path: string
  status: string
  progress: number
  message: string | null
  saved_files: number
  skipped_files: number
  target_existed: boolean
  spawned_jobs?: DownloadJob[]
}

export type DownloadJobCreate = {
  source: string
  album_id: string
  title: string
  target_rel_path: string
  tag_ids?: number[]
  import_remote_tags?: string[]
}

export type DownloadJobBatchCreate = {
  parent_rel_path: string
  tag_ids?: number[]
  /** 列表无 tags 时由后端按相册详情拉取外站标签，默认 true */
  auto_import_remote_tags?: boolean
  /** 详情里已经选好章节时传 false */
  expand_series?: boolean
  items: Pick<DownloadJobCreate, 'source' | 'album_id' | 'title' | 'tag_ids' | 'import_remote_tags'>[]
}

export type DownloadJobBatchResult = {
  jobs: DownloadJob[]
}

export type DownloadJobRetryResult = {
  job: DownloadJob
  spawned_jobs: DownloadJob[]
}

export type DownloadOptions = {
  preview_batch_size: number
  concurrency: number
}

export type DownloadRecord = {
  id: string
  source: string
  album_id: string
  title: string
  target_rel_path: string
  status: string
  progress: number
  message: string | null
  saved_files: number
  skipped_files: number
  target_existed: boolean
  size_bytes: number
  created_at: number
  finished_at: number | null
  resumable: boolean
  can_overwrite: boolean
}

export type DownloadRecordList = {
  items: DownloadRecord[]
  total: number
  page: number
  page_size: number
  page_total_bytes: number
  failed_total: number
}

export type DownloadJobRetryAllResult = {
  retried: number
  spawned: number
  skipped: number
  errors: string[]
}

export type DownloadCacheClearResult = {
  deleted: number
  message: string
}

export type ProxyTestResult = {
  ok: boolean
  message: string
}

export type SeriesPathMatch = {
  node_id: number
  name: string
  display_name?: string | null
  path: string
}
