import {
  createDiscussion, fetchLiveMapImageUrl, fetchLiveMapInfo, fetchSessionFromApi, submitSessionReview, validateAuthToken,
} from './app/tauri'
import { buildExportPayloadV1 } from './app/export'
import { freshState } from './app/storage'

const fixtureOrigin = '__FIXTURE_ORIGIN__'
const checks: Record<string, boolean> = {}

async function smoke() {
  checks.frontendMounted = Boolean(document.querySelector('#app')?.firstElementChild)
  const mode = await (await fetch(fixtureOrigin + '/smoke-mode')).json()
  const compatible = mode.reviewerCompat === true
  checks.reviewerCompat = compatible
  const auth = await validateAuthToken('fixture-user')
  checks.auth = auth.ok && auth.data?.user.roles[0]?.id === '17'
  const invalid = await validateAuthToken('fixture-invalid')
  checks.invalidToken = !invalid.ok && invalid.status === 404
    && invalid.error === (compatible ? 'invalid_token' : 'invalid_response')
  const missingAvatar = await validateAuthToken('fixture-no-avatar')
  checks.missingAvatar = compatible
    ? missingAvatar.ok && missingAvatar.data?.user.avatar === ''
    : !missingAvatar.ok && missingAvatar.error === 'invalid_response'
  const session = await fetchSessionFromApi('P4')
  checks.session = session.ok && session.data?.threadId === '31'
  if (mode.sessionIdentity === true && session.data) {
    const state = freshState()
    state.session = { ...session.data, inputMethod: 'session_api', startedAt: '2026-01-01T00:00:00Z' }
    const payload = buildExportPayloadV1(state, '2026-01-01T00:00:00Z')
    checks.exportedSessionIdentity = (payload.session as { sessionNo?: number })?.sessionNo === 30
      && payload.session?.threadId === '31'
    const missingIdentity = { ...state.session } as typeof state.session & { sessionNo?: number }
    delete missingIdentity.sessionNo
    const oldPayload = buildExportPayloadV1({ ...state, session: missingIdentity })
    checks.legacyExportOmitsIdentity = !Object.hasOwn(oldPayload.session ?? {}, 'sessionNo')
    const first = await submitSessionReview('P4', payload, 'fixture-user')
    const retry = await submitSessionReview('P4', payload, 'fixture-user')
    checks.reviewReplay = first.ok && retry.ok && first.body === retry.body
      && JSON.parse(first.body ?? '{}').sessionNo === 30
    const current = await fetchSessionFromApi('P4')
    checks.sessionAdvancedOnSameThread = (current.data as { sessionNo?: number })?.sessionNo === 31
      && current.data?.threadId === '31'
    checks.mapsMatchSessionSnapshots = session.data.maps.length === 1
      && session.data.maps[0]?.mapCode === '@123456' && current.data?.maps.length === 1
      && current.data.maps[0]?.mapCode === '@654321'
  }
  const discussion = await createDiscussion('fixture-user', '@123456', 'P4')
  checks.discussion = compatible
    ? discussion.ok && discussion.data?.threadId === '31'
    : !discussion.ok && discussion.status === 200 && discussion.error === 'invalid_response'
  try {
    checks.uncategorizedMap = compatible && (await fetchLiveMapInfo('@123456')).content.category === ''
    // Always exercise native decoding in baseline mode as well.
    if (!compatible) await fetchLiveMapInfo('@123456')
  } catch (error) {
    checks.uncategorizedMap = !compatible && String(error).includes('invalid live map JSON')
  }
  checks.mapImage = (await fetchLiveMapImageUrl('@123456')) === fixtureOrigin + '/asset.png'
}

void smoke().then(
  () => fetch(fixtureOrigin + '/smoke-result', { method: 'POST', body: JSON.stringify(checks) }),
  () => fetch(fixtureOrigin + '/smoke-result', {
    method: 'POST', body: JSON.stringify({ ...checks, invocationFailed: true }),
  }),
)
