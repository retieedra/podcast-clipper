import test from 'node:test'
import assert from 'node:assert/strict'
import { jobUpdates } from './jobs.js'

test('A lost connection recovers the same running job through completion', async t => {
  const responses = [new TypeError('Offline'), {status:'processing'}, {status:'complete', clips:[{title:'Saved clip'}]}]
  const paths = []
  t.mock.method(globalThis, 'fetch', async path => {
    paths.push(path)
    const next = responses.shift()
    if (next instanceof Error) throw next
    return Response.json(next)
  })
  const connections = [], jobs = []
  for await (const job of jobUpdates('saved-job', {signal:new AbortController().signal, onConnectionChange:v => connections.push(v), interval:0, retryDelay:0})) jobs.push(job)
  assert.deepEqual(connections, [true, false, false])
  assert.deepEqual(jobs.map(j => j.status), ['processing', 'complete'])
  assert.deepEqual(paths, Array(3).fill('/api/jobs/saved-job'))
})

test('Leaving the page stops polling without cancelling the server job', async t => {
  const requests = []
  t.mock.method(globalThis, 'fetch', async (path, options) => {
    requests.push({path, method:options.method})
    return Response.json({status:'processing'})
  })
  const controller = new AbortController()
  for await (const _job of jobUpdates('running', {signal:controller.signal, onConnectionChange:() => {}})) controller.abort()
  assert.equal(requests.length, 1)
  assert.equal(requests[0].method, undefined)
})

test('Missing projects stop polling and processing failures are preserved', async t => {
  t.mock.method(globalThis, 'fetch', async () => Response.json({error:'Project deleted'}, {status:404}))
  const options = {signal:new AbortController().signal, onConnectionChange:() => {throw Error('Should not reconnect')}}
  await assert.rejects(jobUpdates('missing', options).next(), {message:'Project deleted'})
  globalThis.fetch = async () => Response.json({status:'error', error:'No speech found'})
  const items = []
  for await (const job of jobUpdates('failed', {...options, onConnectionChange:() => {}})) items.push(job)
  assert.deepEqual(items, [{status:'error', error:'No speech found'}])
})
