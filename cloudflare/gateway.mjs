const gate = '__Host-pfm_device'
const security = {
  'Cache-Control': 'private, no-store',
  'X-Content-Type-Options': 'nosniff',
  'X-Frame-Options': 'DENY',
  'Referrer-Policy': 'same-origin',
  'Strict-Transport-Security': 'max-age=31536000',
  'X-Robots-Tag': 'noindex, nofollow',
  'Content-Security-Policy': "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
}
function fail(status, detail) {
  return Response.json({detail}, {status,headers:security})
}
function promptPage(invalid=false) {
  return new Response(`<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>设备验证 · 私人基金管理</title>
<style>*{box-sizing:border-box}body{margin:0;background:#f1f6fa;color:#183551;font:16px/1.6 system-ui;display:grid;place-items:center;min-height:100svh;padding:20px}main{background:white;border-radius:24px;padding:clamp(22px,5vw,44px);width:min(100%,420px);box-shadow:0 18px 60px #142e4810}b{color:#157671;font-size:13px;letter-spacing:2px}h1{font-size:26px;margin:20px 0 6px}p{color:#587083;font-size:14px;margin:0 0 24px}input,button{padding:14px;font:inherit;width:100%;border-radius:10px;margin-top:8px;border:1px solid #bdcddd}button{margin-top:20px;color:white;background:#106760;cursor:pointer;border:none}</style>
<main><b>PF　私人基金管理</b><h1>验证这台设备</h1><p>输入本机生成的访问码，验证后再登录个人账户。</p>
<form method="post" action="/unlock"><label>设备访问码<input name="code" type="password" maxlength="64" autocomplete="off" required></label>
${invalid ? '<div role="alert">访问码无效，请重新输入。</div>' : ''}<button>继续登录</button></form></main></html>`,
    {status:invalid?403:200, headers:{...security,'Content-Type':'text/html; charset=utf-8'}})
}
async function digest(value) {
  const hash = await crypto.subtle.digest('SHA-256',new TextEncoder().encode(value))
  return Array.from(new Uint8Array(hash),x=>x.toString(16).padStart(2,'0')).join('')
}

const routes = [
  ['GET', /^auth\/me$|^(accounts|funds|local-quotes|daily-quotes|portfolio)$/],
  ['POST', /^(auth\/(login|logout)|accounts|funds|daily-quotes\/(sync|csv)|portfolio\/entries)$/],
  ['PUT', /^funds\/[a-f0-9-]{36}$/],
  ['PATCH', /^accounts\/[a-f0-9-]{36}$/],
  ['DELETE', /^(accounts|funds|portfolio\/entries)\/[a-f0-9-]{36}$/]
]
export default {
  async fetch(req, env) {
    const url = new URL(req.url)
    const path = url.pathname
    const method = req.method
    if (url.origin !== 'https://pfm.tomijiro.fyi') return fail(403,'域名不匹配')
    if (!env.DEVICE_DIGEST) return fail(503,'设备验证尚未配置')
    const write = !['GET','HEAD'].includes(method)
    if (write && req.headers.get('origin') !== url.origin) return fail(403,'请求来源无效')
    const length = Number(req.headers.get('content-length') || 0)
    if (length > 8*1024*1024) return fail(413,'请求过大')
    if (path === '/unlock' && method === 'POST') {
      if (!length || length > 256 || !req.headers.get('content-type')?.startsWith('application/x-www-form-urlencoded')) return fail(400,'请求格式错误')
      const code = new URLSearchParams(await req.text()).get('code')?.trim() || ''
      const token = await digest('device:' + code)
      if (await digest(token) !== env.DEVICE_DIGEST) return promptPage(true)
      return new Response(null,{status:303,headers:{...security,Location:'/',
        'Set-Cookie':gate+'='+token+'; Max-Age=604800; Path=/; Secure; HttpOnly; SameSite=Strict'}})
    }
    const cookies = Object.fromEntries((req.headers.get('cookie')||'').split(';').map(x=>x.trim().split('=')))
    if (!cookies[gate] || await digest(cookies[gate]) !== env.DEVICE_DIGEST) {
      return path === '/' && method === 'GET' ? promptPage() : fail(403,'请重新验证设备')
    }
    if ((path === '/' || path.startsWith('/assets/')) && !write) {
      const asset = await env.ASSETS.fetch(new Request(url,{method}))
      const headers = new Headers(asset.headers)
      for (const [k,v] of Object.entries(security)) headers.set(k,v)
      return new Response(asset.body,{status:asset.status,headers})
    }
    const endpoint = path.slice(8)
    if (!path.startsWith('/api/v1/') || !routes.some(([verb,re])=>verb===method && re.test(endpoint))) {
      return fail(404,'接口不存在')
    }
    const login = endpoint === 'auth/login'
    const limiter = env.LIMITS.getByName('private-login')
    if (login && !await limiter.allow()) return fail(429,'登录次数过多，请 15 分钟后重试')
    const headers = new Headers({'Accept':'application/json'})
    if (req.body) {
      if (!req.headers.get('content-type')?.startsWith('application/json')) return fail(415,'仅接受 JSON')
      headers.set('Content-Type','application/json')
    }
    const csrf = req.headers.get('X-CSRF-Token')
    if (csrf) headers.set('X-CSRF-Token',csrf)
    const names = ['pfm_session','pfm_csrf']
    headers.set('Cookie',names.map(name=>name+'='+(cookies['__Host-'+name]||'')).join('; '))
    try {
      const result = await env.API.fetch('http://localhost'+path,{
        method, headers, body:req.body, redirect:'manual', signal:AbortSignal.timeout(30000)
      })
      if (result.status >= 500 || (result.status >= 300 && result.status < 400)) return fail(503,'本机服务暂时不可用')
      const out = new Headers({...security,'Content-Type':'application/json'})
      for (const cookie of result.headers.getSetCookie ? result.headers.getSetCookie() : result.headers.getAll('Set-Cookie')) {
        if (names.includes(cookie.split('=')[0])) out.append('Set-Cookie','__Host-'+cookie+'; Secure')
      }
      if (login && result.ok) await limiter.clear()
      if (endpoint==='auth/logout' && result.ok) out.append('Set-Cookie',gate+'=; Max-Age=0; Path=/; Secure; HttpOnly; SameSite=Strict')
      return new Response(result.body,{status:result.status,headers:out})
    } catch {
      return fail(503,'请检查本机电源、Docker 和隧道连接')
    }
  }
}
