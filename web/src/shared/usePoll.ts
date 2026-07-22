/**
 * Mechanical infrastructure: poll an async source on an interval.
 *
 * Every island needs the same four things (data, error, loading, a timer that
 * cleans itself up) and getting the cleanup wrong leaks a timer per island, so
 * it lives here once rather than being retyped in each component.
 *
 * Polling rather than websockets is deliberate: the aggregator writes a row
 * every few seconds, so there is nothing to push between flushes, and polling
 * needs no connection state to get wrong.
 */
import { onScopeDispose, ref, shallowRef } from 'vue'

export function usePoll<T>(
  fetcher: (signal: AbortSignal) => Promise<T>,
  intervalMs: number,
) {
  const data = shallowRef<T | null>(null)
  const error = ref<string | null>(null)
  const loading = ref(true)
  const lastUpdated = ref<Date | null>(null)

  let timer: ReturnType<typeof setTimeout> | undefined
  let controller: AbortController | undefined
  let stopped = false

  async function tick() {
    controller?.abort()
    controller = new AbortController()
    try {
      data.value = await fetcher(controller.signal)
      error.value = null
      lastUpdated.value = new Date()
    } catch (cause) {
      if ((cause as Error).name === 'AbortError') return
      // Keep the last good data on screen. A blank panel is less useful than
      // stale numbers plus a visible warning.
      error.value = (cause as Error).message
    } finally {
      loading.value = false
      if (!stopped) timer = setTimeout(tick, intervalMs)
    }
  }

  void tick()

  onScopeDispose(() => {
    stopped = true
    clearTimeout(timer)
    controller?.abort()
  })

  return { data, error, loading, lastUpdated, refresh: tick }
}
