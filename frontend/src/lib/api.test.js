import test from 'node:test'
import assert from 'node:assert/strict'
import { requestJson, connectionMessage } from './api.js'

test('Unavailable service and non-JSON proxy errors explain how to restart', async t => {
  t.mock.method(globalThis, 'fetch', async () => { throw new TypeError('Failed to fetch') })
  await assert.rejects(requestJson('/api/jobs/id'), { message: connectionMessage })
  globalThis.fetch = async () => new Response('Bad gateway', { status: 502 })
  await assert.rejects(requestJson('/api/jobs/id'), { message: connectionMessage })
})
test('Server errors retain the actual processing failure', async t => {
  t.mock.method(globalThis, 'fetch', async () => Response.json({error:'No speech found.'}, {status:400}))
  await assert.rejects(requestJson('/api/select'), {message:'No speech found.'})
})
test('Cancelling a request does not become a connection error', async t => {
  t.mock.method(globalThis, 'fetch', async () => { throw new DOMException('Cancelled', 'AbortError') })
  await assert.rejects(requestJson('/api/jobs/id'), {name:'AbortError'})
})

 test('Polling can distinguish a temporary disconnect from a missing project', async t => {
  t.mock.method(globalThis, 'fetch', async () => Response.json({error:'Unavailable'}, {status:503}))
  await assert.rejects(requestJson('/api/jobs/id'), {retryable:true, status:503})
  globalThis.fetch = async () => Response.json({error:'Project deleted'}, {status:404})
  await assert.rejects(requestJson('/api/jobs/id'), {retryable:false, status:404})
})
test('A broken response body is recoverable and caller cancellation is preserved', async t => {
  t.mock.method(globalThis, 'fetch', async () => ({ok:true, json:async () => {throw new TypeError('Connection lost')}}))
  await assert.rejects(requestJson('/api/jobs/id'), {retryable:true})
  const controller = new AbortController()
  globalThis.fetch = async (_path, options) => {
    controller.abort()
    assert.equal(options.signal.aborted, true)
    throw new DOMException('Cancelled', 'AbortError')
  }
  await assert.rejects(requestJson('/api/jobs/id', {signal:controller.signal}), {name:'AbortError'})
})
