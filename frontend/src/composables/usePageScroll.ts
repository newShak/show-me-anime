import { nextTick } from 'vue'

const prefix = 'page-scroll:'

const key = (id: string) => `${prefix}${id}`

/** 合集详情页的滚动记录，按合集 id 分开。 */
export const collectionPageScrollId = (id: number | string) => `collection:${id}`

/** 离开页面前记下窗口滚动位置。 */
export const savePageScroll = (id: string) => {
  sessionStorage.setItem(key(id), String(window.scrollY))
}

/** 路由是否应跳过自动滚到顶部。 */
export const hasPageScroll = (id: string) => sessionStorage.getItem(key(id)) != null

/** 读取已保存的滚动位置。 */
export const getPageScroll = (id: string): number | null => {
  const raw = sessionStorage.getItem(key(id))
  return raw != null ? Number(raw) : null
}

/** 用过一次后清掉，避免下次从菜单进入又跳回旧位置。 */
export const clearPageScroll = (id: string) => {
  sessionStorage.removeItem(key(id))
}

/** 等内容渲染后再滚动，并清掉这次记录。 */
export const restorePageScroll = async (id: string) => {
  const top = getPageScroll(id)
  if (top == null) return
  await nextTick()
  await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()))
  window.scrollTo(0, top)
  clearPageScroll(id)
}
