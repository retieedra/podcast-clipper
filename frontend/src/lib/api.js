export const connectionMessage = 'Moment cannot reach its processing service. Open “Open Moment.command” on your Desktop, then try again.'

export async function requestJson(path, options) {
  const controller = new AbortController()
  const callerSignal = options?.signal
  const abort = () => controller.abort()
  if (callerSignal?.aborted) controller.abort()
  callerSignal?.addEventListener('abort', abort, { once: true })
  const timeout = setTimeout(abort, 15000)
  try {
    const response = await fetch(path, { ...options, signal: controller.signal })
    let data
    try { data = await response.json() }
    catch (error) {
      if (callerSignal?.aborted) throw error
      throw Object.assign(Error(connectionMessage), { retryable: true })
    }
    if (!response.ok) throw Object.assign(Error(data.error || 'This project could not be loaded. Please try again.'), { retryable: [502, 503, 504].includes(response.status), status: response.status })
    return data
  } catch (error) {
    if (callerSignal?.aborted || (error?.name === 'AbortError' && !controller.signal.aborted)) throw error
    if (error?.status || error?.retryable !== undefined) throw error
    throw Object.assign(Error(connectionMessage), { retryable: true })
  } finally {
    clearTimeout(timeout)
    callerSignal?.removeEventListener('abort', abort)
  }
}
