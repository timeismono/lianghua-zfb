import { test } from 'node:test'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import gateway from './gateway.mjs'

const origin = 'https://pfm.tomijiro.fyi'
const hash = v => createHash('sha256').update(v).digest('hex')
const code = 'test-only'
const token = hash('device:' + code)
const device = '__Host-pfm_device=' + token
const env = {
  DEVICE_DIGEST: hash(token),
  LIMITS: {getByName: () => ({allow: async () => true, clear: async () => {}})}
}
function call(path, opts = {}, extras = {}) {
  return gateway.fetch(new Request(origin + path, opts), {...env, ...extras})
}

test('empty configuration and unverified devices fail closed', async () => {
  assert.equal((await call('/', {}, {DEVICE_DIGEST:undefined})).status,503)
  for (const path of ['/api/v1/portfolio', '/assets/app.js']) {
    assert.equal((await call(path)).status,403)
  }
  const unlock = body => call('/unlock',{method:'POST',body,headers:{
    'Content-Type':'application/x-www-form-urlencoded', 'Content-Length':String(body.length),origin
  }})
  assert.equal((await unlock('code=wrong')).status,403)
  const response = await unlock('code=' + code)
  assert.equal(response.status,303)
  assert.ok(response.headers.get('Set-Cookie').startsWith(device+';'))
  assert.match(response.headers.get('Set-Cookie'), /Secure; HttpOnly; SameSite=Strict/)
})

test('unlisted and cross-site requests never hit the origin', async () => {
  const headers = {cookie:device}
  for (const path of ['/docs','/api/v1/anything','/openapi.json','/ready']) {
    assert.equal((await call(path,{headers})).status,404)
  }
  assert.equal((await call('/api/v1/accounts',{method:'POST',headers})).status,403)
  const limits = {getByName:()=>({allow:async()=>false})}
  assert.equal((await call('/api/v1/auth/login',{method:'POST',headers:{...headers,origin}},{LIMITS:limits})).status,429)
})

test('session and CSRF cookies stay host-only; logout clears the gate', async () => {
  const headers = {origin, cookie:device+'; __Host-pfm_session=abc; __Host-pfm_csrf=def; unrelated=x',
    'X-CSRF-Token':'def'}
  const API = {fetch: async (url,opts)=>{
    assert.equal(opts.headers.get('Cookie'),'pfm_session=abc; pfm_csrf=def')
    assert.equal(opts.headers.get('X-CSRF-Token'),'def')
    assert.equal(url,'http://localhost/api/v1/auth/logout')
    return new Response(null,{status:204,headers:[
      ['Set-Cookie','pfm_session=""; HttpOnly; Path=/; Max-Age=0'],
      ['Set-Cookie','pfm_csrf=""; Path=/; Max-Age=0']
    ]})
  }}
  const res = await call('/api/v1/auth/logout',{method:'POST',headers},{API})
  assert.equal(res.status,204)
  assert.equal(res.headers.getSetCookie().length,3)
  for (const cookie of res.headers.getSetCookie()) {
    assert.match(cookie,/^__Host-pfm_/)
    assert.match(cookie,/; Secure/)
  }
})
