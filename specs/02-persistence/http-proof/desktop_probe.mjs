// Exercise the unchanged TypeScript wrapper. Replace only the native Tauri IPC boundary.
import assert from 'node:assert/strict'
import { registerHooks } from 'node:module'
import { pathToFileURL } from 'node:url'

const [source, endpoint] = process.argv.slice(2)
const url = new URL(endpoint)
assert.equal(url.hostname, '127.0.0.1')
assert.equal(url.protocol, 'http:')

globalThis.fixtureInvoke = async (command, args) => {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ command, args }),
    signal: AbortSignal.timeout(5000),
    redirect: 'error',
  })
  assert.equal(response.status, 200)
  const result = await response.json()
  if ('rejection' in result) throw new Error(result.rejection)
  return result.value
}

const hook = registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier === '@tauri-apps/api/core') {
      return { shortCircuit: true, url: 'data:text/javascript,export const invoke = globalThis.fixtureInvoke' }
    }
    if (specifier.startsWith('@tauri-apps/')) {
      const exports = 'export const open=null,save=null,check=null,relaunch=null,getVersion=null,listen=null'
      return { shortCircuit: true, url: `data:text/javascript,${exports}` }
    }
    return nextResolve(specifier, context)
  },
})
try {
  const client = await import(pathToFileURL(source))
  const session = await client.fetchSessionFromApi('P4')
  assert.equal(session.data.threadId, '9007199254740993')
  assert.equal(session.data.maps[0].mapCode, '@123456')

  const auth = await client.validateAuthToken('fixture-user')
  assert.equal(auth.data.user.roles[0].id, '17')
  assert.equal(auth.data.record.guildId, '11')
  assert.deepEqual(await client.validateAuthToken('invalid'),
    { ok: false, status: 404, error: 'invalid_response' })
  assert.deepEqual(await client.validateAuthToken('fixture-no-avatar'),
    { ok: false, status: 200, error: 'invalid_response' })

  const review = await client.submitSessionReview('P4', { schemaVersion: 1, items: [] },
    'fixture-user', false, true)
  assert.equal(review.ok, true)
  assert.equal(JSON.parse(review.body).sessionNo, 9)

  const discussion = await client.createDiscussion('fixture-user', '@123456', 'P4')
  assert.deepEqual(discussion, { ok: false, status: 200, error: 'invalid_response' })
  assert.equal((await client.fetchLiveMapInfo('@123456')).content.category, 'P4')
  await assert.rejects(client.fetchLiveMapInfo('@123457'), /invalid live map JSON/)
  assert.equal(await client.fetchLiveMapImageUrl('@123456'), 'https://example.invalid/render.png')
  console.log('PASS unchanged TypeScript wrapper through synthetic IPC')
} finally {
  hook.deregister()
}
