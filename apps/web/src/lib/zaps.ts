/** NIP-57 Zap helpers + WebLN + relay 9735 listening for vozonda. */

import { getActiveIdentity, hasNip07Extension, signWithExtension, type NostrEventTemplate, type NostrSignedEvent } from './nostr'

export const PRESET_SATS = [21, 100, 500, 1000, 5000, 21000] as const
export const DEFAULT_RELAYS = ['wss://relay.damus.io', 'wss://nos.lol']
export const ZAP_REQUEST_KIND = 9734
export const ZAP_RECEIPT_KIND = 9735
export const MAX_COMMENT = 300

export interface LnurlPayParams {
  callback: string
  minSendable: number
  maxSendable: number
  metadata: string
  tag: string
  allowsNostr?: boolean
  nostrPubkey?: string
  commentAllowed?: number
  // raw
  [k: string]: unknown
}

export function isValidLightningAddress(addr: string): boolean {
  const parts = addr.trim().split('@')
  if (parts.length !== 2) return false
  const [user, host] = parts
  return !!user && user !== '.' && user !== '..' && !/[\s/?#\\]/.test(user) && !!host &&
    host.includes('.') && host.split('.').every(label => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/i.test(label))
}

export function lnAddressToUrl(address: string): string {
  const trimmed = address.trim()
  if (!isValidLightningAddress(trimmed)) throw new Error(`invalid lightning address: ${trimmed}`)
  const [user, domain] = trimmed.split('@') as [string, string]
  return `https://${domain.toLowerCase()}/.well-known/lnurlp/${encodeURIComponent(user)}`
}

export async function fetchLnurlPayParams(addressOrUrl: string): Promise<LnurlPayParams> {
  const url = addressOrUrl.includes('@') ? lnAddressToUrl(addressOrUrl) : addressOrUrl
  const r = await fetch(url, { headers: { Accept: 'application/json' }, credentials: 'omit', referrerPolicy: 'no-referrer' })
  if (!r.ok) throw new Error(`lnurl fetch failed: HTTP ${r.status}`)
  const j = (await r.json()) as LnurlPayParams
  if (j.tag !== 'payRequest') throw new Error(`unexpected tag ${j.tag}`)
  if (!j.callback || !j.callback.startsWith('https://')) throw new Error('invalid callback')
  const callback = new URL(j.callback)
  if (callback.username || callback.password || callback.hash) throw new Error('invalid callback')
  if (!Number.isSafeInteger(j.minSendable) || !Number.isSafeInteger(j.maxSendable) ||
      j.minSendable < 0 || j.maxSendable < j.minSendable) throw new Error('invalid invoice limits')
  if (j.commentAllowed !== undefined && (!Number.isSafeInteger(j.commentAllowed) || j.commentAllowed < 0)) {
    throw new Error('invalid comment limit')
  }
  return j
}

export function validateLnurlForZap(params: LnurlPayParams): string | null {
  if (!params.allowsNostr) return 'LNURL does not support Nostr zaps (allowsNostr false)'
  if (!params.nostrPubkey || !/^[0-9a-f]{64}$/i.test(params.nostrPubkey)) return 'missing nostrPubkey in LNURL params'
  return null
}

export function satsToMsats(sats: number): number { return Math.round(sats * 1000) }
export function msatsToSats(msats: number): number { return Math.round(msats / 1000) }

export interface BuildZapRequestOpts {
  senderPubkey: string
  recipientPubkey: string
  amountMsats: number
  relays: string[]
  content?: string
  lnurl?: string
  eventId?: string
}

export function buildZapRequest(opts: BuildZapRequestOpts): NostrEventTemplate {
  const { senderPubkey: _sender, recipientPubkey, amountMsats, relays, content = '', lnurl, eventId } = opts
  if (!/^[0-9a-f]{64}$/i.test(recipientPubkey)) throw new Error('invalid recipient pubkey')
  if (amountMsats <= 0) throw new Error('amount must be > 0')
  if (content.length > MAX_COMMENT) throw new Error(`comment too long (max ${MAX_COMMENT})`)
  const useRelays = relays.length ? relays : DEFAULT_RELAYS
  const tags: string[][] = [
    ['p', recipientPubkey.toLowerCase()],
    ['amount', String(amountMsats)],
    ['relays', ...useRelays]
  ]
  if (lnurl) tags.push(['lnurl', lnurl])
  if (eventId) {
    if (!/^[0-9a-f]{64}$/i.test(eventId)) throw new Error('invalid event id')
    tags.push(['e', eventId.toLowerCase()])
  }
  return {
    kind: ZAP_REQUEST_KIND,
    created_at: Math.floor(Date.now() / 1000),
    tags,
    content
  }
}

export async function signZapRequest(template: NostrEventTemplate): Promise<NostrSignedEvent> {
  if (!hasNip07Extension()) throw new Error('no NIP-07 signer found (install Alby / Amber / nos2x)')
  return await signWithExtension(template)
}

export function buildCallbackUrl(callback: string, amountMsats: number, zapRequestJson: string, comment?: string): string {
  const u = new URL(callback)
  u.searchParams.set('amount', String(amountMsats))
  if (zapRequestJson) u.searchParams.set('nostr', zapRequestJson)
  else u.searchParams.delete('nostr')
  if (comment) u.searchParams.set('comment', comment)
  else u.searchParams.delete('comment')
  return u.toString()
}

export interface InvoiceResult {
  pr: string
  verify?: string
  successAction?: unknown
}

export async function fetchInvoice(callbackUrl: string): Promise<InvoiceResult> {
  const r = await fetch(callbackUrl, { headers: { Accept: 'application/json' }, credentials: 'omit', referrerPolicy: 'no-referrer', cache: 'no-store', redirect: 'error' })
  if (!r.ok) throw new Error(`invoice fetch failed: HTTP ${r.status}`)
  const j = (await r.json()) as Record<string, unknown>
  if (j['status'] === 'ERROR') throw new Error(String(j['reason'] ?? 'lnurl error'))
  const pr = j['pr']
  if (typeof pr !== 'string' || !pr) throw new Error('missing pr in response')
  if (!isValidBolt11(pr)) throw new Error('invalid bolt11 in pr')
  return { pr, verify: j['verify'] as string | undefined, successAction: j['successAction'] }
}

export function isValidBolt11(pr: string): boolean {
  const s = pr.trim().toLowerCase()
  if (!/^ln(bc|tb|bcrt)[0-9a-z]+$/i.test(s)) return false
  const sep = s.indexOf('1', 4)
  return sep >= 4 && s.length - sep > 10
}

// Check the exact amount before handing off to the wallet for full invoice validation.
export function requireInvoiceAmount(pr: string, msats: number): void {
  const match = /^ln(?:bc|tb|bcrt)([1-9]\d{0,17})([munp]?)1[02-9ac-hj-np-z]{11,}$/i.exec(pr)
  const units: Record<string, bigint> = { '': 1000000000000n, m: 1000000000n, u: 1000000n, n: 1000n, p: 1n }
  if (!match || !Number.isSafeInteger(msats) || msats <= 0 ||
      BigInt(match[1]!) * units[match[2]!.toLowerCase()]! !== BigInt(msats) * 10n) {
    throw new Error('invoice amount does not match request')
  }
}

// --- WebLN ---

export interface WeblnProvider {
  enable(): Promise<void>
  sendPayment(pr: string): Promise<{ preimage?: string }>
  // optional
  isEnabled?: boolean
}

declare global {
  interface Window { webln?: WeblnProvider }
}

export function hasWebLN(): boolean {
  return typeof window !== 'undefined' && typeof window.webln?.enable === 'function' && typeof window.webln.sendPayment === 'function'
}

let walletBusy = false
export async function payWithWebLN(pr: string, active = () => true): Promise<void> {
  const wallet = window.webln
  if (!wallet || walletBusy || !active()) throw new Error('wallet unavailable')
  walletBusy = true
  try {
    await wallet.enable()
    if (!active() || wallet !== window.webln) throw new Error('payment cancelled')
    const result = await wallet.sendPayment(pr)
    if (!/^[a-f0-9]{64}$/i.test(result?.preimage ?? '')) throw new Error('unknown wallet result')
  } finally {
    walletBusy = false
  }
}

// Fallback: copy invoice + open lightning: URI
export async function copyInvoice(pr: string): Promise<void> {
  if (navigator.clipboard) await navigator.clipboard.writeText(pr)
  else throw new Error('clipboard not available')
}

export function openLightningUri(pr: string): void {
  window.location.href = `lightning:${pr}`
}

// --- Relay listening for 9735 receipts ---

export type ZapReceipt = {
  id: string
  pubkey: string
  content: string
  tags: string[][]
  bolt11?: string
  amountMsats?: number
  zapRequest?: Record<string, unknown>
}

function parseReceiptEvent(raw: unknown): ZapReceipt | null {
  if (!raw || typeof raw !== 'object') return null
  const ev = raw as Record<string, unknown>
  if (ev['kind'] !== ZAP_RECEIPT_KIND) return null
  const tags = ev['tags']
  if (!Array.isArray(tags)) return null
  const bolt11Tag = (tags as string[][]).find((t) => t[0] === 'bolt11')
  const amountTag = (tags as string[][]).find((t) => t[0] === 'amount')
  const descTag = (tags as string[][]).find((t) => t[0] === 'description')
  let zapRequest: Record<string, unknown> | undefined
  if (descTag && typeof descTag[1] === 'string') {
    try { zapRequest = JSON.parse(descTag[1]) as Record<string, unknown> } catch { void 0 }
  }
  let amountMsats: number | undefined
  if (amountTag && amountTag[1]) {
    const n = Number(amountTag[1])
    if (!Number.isNaN(n)) amountMsats = n
  }
  return {
    id: String(ev['id'] ?? ''),
    pubkey: String(ev['pubkey'] ?? ''),
    content: String(ev['content'] ?? ''),
    tags: tags as string[][],
    bolt11: bolt11Tag?.[1],
    amountMsats,
    zapRequest
  }
}

export function listenForZapReceipts(
  relays: string[],
  filters: { recipientPubkey?: string; eventId?: string },
  onReceipt: (r: ZapReceipt) => void,
  onStatus?: (msg: string) => void
): () => void {
  const subs: WebSocket[] = []
  const subId = `vozonda-zap-${Math.random().toString(36).slice(2, 8)}`
  const filter: Record<string, unknown> = { kinds: [ZAP_RECEIPT_KIND], limit: 10 }
  if (filters.recipientPubkey) (filter['#p'] as unknown as string[]) = [filters.recipientPubkey.toLowerCase()]
  if (filters.eventId) (filter['#e'] as unknown as string[]) = [filters.eventId]

  const req = JSON.stringify(['REQ', subId, filter])
  const closeMsg = JSON.stringify(['CLOSE', subId])

  for (const relay of relays) {
    try {
      const ws = new WebSocket(relay)
      subs.push(ws)
      ws.onopen = () => {
        try { ws.send(req); onStatus?.(`listening ${relay}`) } catch { void 0 }
      }
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data as string)
          if (Array.isArray(msg) && msg[0] === 'EVENT' && msg[1] === subId) {
            const receipt = parseReceiptEvent(msg[2])
            if (receipt) onReceipt(receipt)
          }
        } catch { void 0 }
      }
      ws.onerror = () => onStatus?.(`relay error ${relay}`)
    } catch { onStatus?.(`relay connect failed ${relay}`) }
  }

  return () => {
    for (const ws of subs) {
      try { ws.send(closeMsg); ws.close() } catch { try { ws.close() } catch { void 0 } }
    }
  }
}

// Convenience: full zap flow (LNURL -> 9734 -> invoice) without paying
export async function createZapInvoice(
  lightningAddress: string,
  senderPubkey: string,
  recipientPubkey: string,
  sats: number,
  comment: string,
  relays: string[]
): Promise<{ pr: string; callbackUrl: string; zapRequest: NostrSignedEvent; params: LnurlPayParams }> {
  const params = await fetchLnurlPayParams(lightningAddress)
  const zapErr = validateLnurlForZap(params)
  if (zapErr) throw new Error(zapErr)
  const msats = satsToMsats(sats)
  if (msats < params.minSendable || msats > params.maxSendable) {
    throw new Error(`amount ${msats} outside LNURL range [${params.minSendable}, ${params.maxSendable}]`)
  }
  if (comment.length > (params.commentAllowed ?? MAX_COMMENT)) {
    throw new Error(`comment too long (allowed ${params.commentAllowed})`)
  }
  const template = buildZapRequest({
    senderPubkey,
    recipientPubkey,
    amountMsats: msats,
    relays,
    content: comment
  })
  const signed = await signZapRequest(template)
  const zapJson = JSON.stringify(signed)
  const callbackUrl = buildCallbackUrl(params.callback, msats, zapJson)
  const invoice = await fetchInvoice(callbackUrl)
  requireInvoiceAmount(invoice.pr, msats)
  return { pr: invoice.pr, callbackUrl, zapRequest: signed, params }
}

export function getEpisodeZappedSats(episodeId: string): number {
  if (typeof localStorage === 'undefined' || !episodeId) return 0
  try {
    const raw = localStorage.getItem(`vozonda_zaps_${episodeId}`)
    return raw ? parseInt(raw, 10) || 0 : 0
  } catch {
    return 0
  }
}

export function getEpisodeZapCount(episodeId: string): number {
  if (typeof localStorage === 'undefined' || !episodeId) return 0
  try {
    const raw = localStorage.getItem(`vozonda_zap_count_${episodeId}`)
    return raw ? parseInt(raw, 10) || 0 : 0
  } catch {
    return 0
  }
}

export function recordEpisodeZap(episodeId: string, sats: number): void {
  if (typeof localStorage === 'undefined' || !episodeId || sats <= 0) return
  try {
    const current = getEpisodeZappedSats(episodeId)
    localStorage.setItem(`vozonda_zaps_${episodeId}`, String(current + sats))
    const currentCount = getEpisodeZapCount(episodeId)
    localStorage.setItem(`vozonda_zap_count_${episodeId}`, String(currentCount + 1))
  } catch {}
}

export function getEpisodePlayCount(episodeId: string): number {
  if (typeof localStorage === 'undefined' || !episodeId) return 0
  try {
    const raw = localStorage.getItem(`vozonda_plays_${episodeId}`)
    return raw ? parseInt(raw, 10) || 0 : 0
  } catch {
    return 0
  }
}

export function incrementEpisodePlayCount(episodeId: string): void {
  if (typeof localStorage === 'undefined' || !episodeId) return
  try {
    const current = getEpisodePlayCount(episodeId)
    localStorage.setItem(`vozonda_plays_${episodeId}`, String(current + 1))
  } catch {}
}

export interface EpisodeBoost {
  id: string
  episodeId: string
  sats: number
  comment: string
  timestampSeconds?: number
  createdAt: number
}

export function getEpisodeBoosts(episodeId: string): EpisodeBoost[] {
  if (typeof localStorage === 'undefined' || !episodeId) return []
  try {
    const raw = localStorage.getItem(`vozonda_boosts_${episodeId}`)
    const entries: unknown = raw ? JSON.parse(raw) : []
    if (!Array.isArray(entries)) return []
    return entries.flatMap((value: unknown, idx): EpisodeBoost[] => {
      if (!value || typeof value !== 'object') return []
      const b = value as Record<string, unknown>
      if (b.episodeId !== undefined && b.episodeId !== episodeId) return []
      if (typeof b.sats !== 'number' || !Number.isSafeInteger(b.sats) || b.sats <= 0) return []
      const timestamp = b.timestampSeconds ?? b.at
      const comment = b.comment ?? b.message
      return [{ id: typeof b.id === 'string' ? b.id : `legacy-${idx}`, episodeId, sats: b.sats,
        comment: typeof comment === 'string' ? comment : '',
        timestampSeconds: typeof timestamp === 'number' ? timestamp : undefined,
        createdAt: typeof b.createdAt === 'number' ? b.createdAt : 0 }]
    })
  } catch {
    return []
  }
}

export function recordEpisodeBoost(boost: EpisodeBoost): void {
  if (typeof localStorage === 'undefined' || !boost.episodeId) return
  try {
    const list = getEpisodeBoosts(boost.episodeId)
    list.push(boost)
    localStorage.setItem(`vozonda_boosts_${boost.episodeId}`, JSON.stringify(list))
    recordEpisodeZap(boost.episodeId, boost.sats)
  } catch {}
}

// Legacy connections are removable only. The wallet owns all connection secrets.
const NWC_URI_KEY = 'vozonda_nwc_uri'
export const STREAM_SATS_PER_MIN_DEFAULT = 10
export const STREAM_SATS_KEY = 'vozonda_stream_sats_per_min'

export function hasLegacyConnection(): boolean {
  try {
    return Object.keys(localStorage).includes(NWC_URI_KEY)
  } catch {
    return false
  }
}

export function clearNWCUri(): void {
  if (typeof localStorage === 'undefined') return
  try {
    localStorage.removeItem(NWC_URI_KEY)
  } catch {}
}

export function getStreamSatsPerMin(): number {
  if (typeof localStorage === 'undefined') return STREAM_SATS_PER_MIN_DEFAULT
  try {
    const raw = localStorage.getItem(STREAM_SATS_KEY)
    const n = raw ? Number(raw) : NaN
    if (!Number.isFinite(n) || n <= 0) return STREAM_SATS_PER_MIN_DEFAULT
    return Math.max(1, Math.min(100, Math.round(n)))
  } catch {
    return STREAM_SATS_PER_MIN_DEFAULT
  }
}

export function setStreamSatsPerMin(n: number): void {
  if (typeof localStorage === 'undefined') return
  const v = Math.max(1, Math.min(100, Math.round(n)))
  try {
    localStorage.setItem(STREAM_SATS_KEY, String(v))
  } catch {}
}

export async function prepareBoost(
  lightningAddress: string,
  sats: number,
  comment: string,
  relays: string[] = DEFAULT_RELAYS,
  recipientPubkeyHint?: string,
  eventId?: string,
  options: { generatedNote?: boolean } = {}
): Promise<{ pr: string; signed: boolean; recipient: string }> {
  const addr = lightningAddress.trim()
  if (!isValidLightningAddress(addr)) throw new Error('invalid lightning address')
  if (!Number.isSafeInteger(sats) || !Number.isSafeInteger(sats * 1000) || sats <= 0) throw new Error('invalid amount')
  if (comment.length > MAX_COMMENT) throw new Error(`comment too long (max ${MAX_COMMENT})`)

  const params = await fetchLnurlPayParams(addr)

  const msats = satsToMsats(sats)
  if (msats < params.minSendable || msats > params.maxSendable) {
    throw new Error(`amount ${msats} msats outside LNURL range [${params.minSendable}, ${params.maxSendable}]`)
  }

  // Without a signer, use plain LNURL-pay rather than publishing an unsigned event.
  const identity = getActiveIdentity()
  const senderPubkey = identity?.signer === 'extension' ? identity.pubkey : ''
  // The server's nostrPubkey signs receipts; it is not the creator's p tag.
  const recipient = recipientPubkeyHint ?? ''

  let zapJson = ''
  if (recipient && params.allowsNostr === true && hasNip07Extension() && /^[0-9a-f]{64}$/i.test(senderPubkey)) {
    const zapErr = validateLnurlForZap(params)
    if (zapErr) throw new Error(zapErr)
    const template = buildZapRequest({
      senderPubkey,
      recipientPubkey: recipient,
      amountMsats: msats,
      relays,
      content: comment,
      eventId
    })
    const signed = await signZapRequest(template)
    if (signed.pubkey.toLowerCase() !== senderPubkey.toLowerCase()) throw new Error('signer changed')
    zapJson = JSON.stringify(signed)
  }

  const allowed = params.commentAllowed ?? 0
  if (!zapJson && comment.length > allowed && !options.generatedNote) throw new Error(`comment too long (allowed ${allowed})`)
  const callbackUrl = buildCallbackUrl(params.callback, msats, zapJson, !zapJson && comment.length <= allowed ? comment : undefined)
  const inv = await fetchInvoice(callbackUrl)
  requireInvoiceAmount(inv.pr, msats)
  return { pr: inv.pr, signed: !!zapJson, recipient }
}

