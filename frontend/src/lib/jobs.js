import { requestJson } from './api.js'

function pause(ms, signal) {
  return new Promise(resolve => {
    if (signal.aborted) return resolve()
    const done = () => {
      clearTimeout(timer)
      signal.removeEventListener('abort', done)
      resolve()
    }
    const timer = setTimeout(done, ms)
    signal.addEventListener('abort', done, { once: true })
  })
}

// Losing the page's connection does not mean the server's work has failed.
export async function* jobUpdates(id, { signal, onConnectionChange, interval = 1000, retryDelay = 3000 }) {
  while (!signal.aborted) {
    let job
    try {
      job = await requestJson('/api/jobs/' + id, { signal })
    } catch (error) {
      if (signal.aborted) return
      if (!error.retryable) throw error
      onConnectionChange(true)
      await pause(retryDelay, signal)
      continue
    }
    if (signal.aborted) return
    onConnectionChange(false)
    yield job
    if (['complete', 'error', 'cancelled'].includes(job.status)) return
    await pause(interval, signal)
  }
}
