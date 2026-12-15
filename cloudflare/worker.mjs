import { DurableObject } from 'cloudflare:workers'

// Only counts and timestamps, never credentials or portfolio data.
export class LoginLimit extends DurableObject {
  async allow() {
    const now = Date.now()
    return this.ctx.storage.transaction(async tx => {
      const recent = (await tx.get('attempts') || []).filter(t => t > now - 900000)
      if (recent.length >= 10) return false
      await tx.put('attempts', [...recent, now])
      return true
    })
  }
  async clear() { await this.ctx.storage.delete('attempts') }
}

export { default } from './gateway.mjs'
