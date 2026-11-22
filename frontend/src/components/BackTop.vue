<template>
  <Transition name="fade">
    <button
      v-show="visible"
      type="button"
      class="back-top"
      aria-label="回到顶部"
      @click="scrollToTop"
    >
      ↑
    </button>
  </Transition>
</template>

<script setup lang="ts">
import { nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

const THRESHOLD = 400
const MIN_VIEW = 320

const route = useRoute()
const visible = ref(false)
const target = ref<HTMLElement | Window | null>(null)

const asScroller = (node: EventTarget | null): HTMLElement | Window | null => {
  if (node === document || node === document.documentElement || node === document.body) return window
  if (!(node instanceof HTMLElement)) return null
  const overflowY = getComputedStyle(node).overflowY
  if (overflowY !== 'auto' && overflowY !== 'scroll' && overflowY !== 'overlay') return null
  if (node.clientHeight < MIN_VIEW) return null
  return node
}

const scrollTopOf = (node: HTMLElement | Window) =>
  node instanceof HTMLElement ? node.scrollTop : window.scrollY

const sync = (node: EventTarget | null) => {
  const scroller = asScroller(node)
  if (!scroller) return
  const scrolled = scrollTopOf(scroller) > THRESHOLD
  if (scrolled) {
    target.value = scroller
    visible.value = true
    return
  }
  if (target.value === scroller) visible.value = false
}

const onScroll = (event: Event) => sync(event.target)

const scrollToTop = () => {
  const current = target.value ?? window
  current.scrollTo({ top: 0, behavior: 'smooth' })
}

const resetIfStale = () => {
  const current = target.value
  if (current instanceof HTMLElement && !current.isConnected) {
    target.value = null
    visible.value = false
  }
  sync(document)
}

watch(() => route.fullPath, () => nextTick(resetIfStale))

onMounted(() => {
  document.addEventListener('scroll', onScroll, { capture: true, passive: true })
  sync(document)
})

onUnmounted(() => {
  document.removeEventListener('scroll', onScroll, { capture: true })
})
</script>

<style scoped>
.back-top {
  position: fixed;
  right: 28px;
  bottom: 32px;
  z-index: 3000;
  width: 44px;
  height: 44px;
  border: 1px solid var(--app-border);
  border-radius: 50%;
  background: color-mix(in srgb, var(--app-surface) 92%, transparent);
  color: var(--app-text-secondary);
  font-size: 18px;
  line-height: 1;
  cursor: pointer;
  box-shadow: var(--app-card-shadow-hover);
  backdrop-filter: blur(12px);
  transition: transform 0.2s ease, color 0.2s ease;
}

.back-top:hover {
  color: var(--app-text);
  transform: translateY(-2px);
}

.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.2s ease, transform 0.2s ease;
}

.fade-enter-from,
.fade-leave-to {
  opacity: 0;
  transform: translateY(8px);
}

@media (max-width: 767px) {
  .back-top {
    right: 16px;
    bottom: calc(76px + env(safe-area-inset-bottom, 0px));
  }
}
</style>
