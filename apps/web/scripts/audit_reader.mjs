// Local component integration: no running API, account, wallet or external relay required.
import assert from 'node:assert/strict'
import { chromium } from 'playwright'
import { createServer } from 'vite'

const server = await createServer({
  server: { host: '127.0.0.1', port: 0, hmr: false, watch: null },
  optimizeDeps: { entries: ['src/lib/components/ListenScreen.svelte'] },
  plugins: [{ name: 'reader-test',
    resolveId(id) { if (id === 'virtual:reader') return id },
    load(id) { if (id === 'virtual:reader') return `export { mount } from 'svelte'; export { default as Screen } from '/src/lib/components/ListenScreen.svelte'` }
  }],
  logLevel: 'error'
})
let browser
try {
  await server.listen()
  const base = server.resolvedUrls.local[0]
  browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || process.argv.slice(2).join(' ').replace(/^"|"$/g, '') || undefined })
  const page = await browser.newPage({ reducedMotion: 'reduce', serviceWorkers: 'block' })
  page.setDefaultTimeout(12000)
  const errors = []
  page.on('pageerror', err => { errors.push(err.message); console.error(err.message) })
  let requests = 0
  const clips = []
  const invoices = []
  const callbacks = []
  let mismatch = false
  let comments = 300
  await page.route('**/*', route => {
    const req = route.request()
    const url = new URL(req.url())
    if (url.origin === 'https://example.net') {
      const headers = { 'Access-Control-Allow-Origin': base.slice(0, -1) }
      if (url.pathname === '/.well-known/lnurlp/reader') return route.fulfill({ headers, json: {
        callback: 'https://example.net/pay', tag: 'payRequest', allowsNostr: true,
        minSendable: 1000, maxSendable: 5000000, nostrPubkey: '2'.repeat(64), commentAllowed: comments
      } })
      if (url.pathname === '/.well-known/lnurlp/secondary') return route.fulfill({ headers, json: {
        callback: 'https://example.net/pay', tag: 'payRequest', minSendable: 1000, maxSendable: 5000000
      } })
      if (url.pathname === '/pay') {
        callbacks.push(url.searchParams)
        const sats = Number(url.searchParams.get('amount')) / 1000
        invoices.push({ sats, signed: url.searchParams.has('nostr') })
        return route.fulfill({ headers, json: { pr: `lnbc${(mismatch ? sats + 1 : sats) * 10}n1${'q'.repeat(120)}` } })
      }
    }
    if (!req.url().startsWith(base)) return route.abort()
    if (req.isNavigationRequest()) return route.fulfill({ contentType: 'text/html', body: '<!doctype html><html lang="fa"><title>Reader test</title><main></main></html>' })
    if (url.pathname.endsWith('.peaks.json')) return route.fulfill({ json: { duration: 40, peaks: Array(160).fill(0.25) } })
    if (url.pathname === '/jobs/test/clips') return route.fulfill({ json: clips })
    if (url.pathname === '/clips') {
      requests++
      const data = req.postDataJSON()
      assert.deepEqual(data, { job_id: 'test', turn_start: 1, turn_end: 1 })
      if (requests === 1) return route.fulfill({ status: 422, json: { detail: 'clip unavailable' } })
      clips.push({ ...data, share_url: '/e/test/clip/1-1?key=private', duration_seconds: 8, url: '/audio/clip.mp3', filename: 'clip.mp3' })
      return route.fulfill({ json: clips[0] })
    }
    if (/^\/(audio|jobs|auth|settings|meta|img|cover)\//.test(url.pathname)) return route.fulfill({status: 204})
    return route.continue()
  })
  await page.routeWebSocket('**/*', socket => socket.onMessage(raw => {
    const message = JSON.parse(raw)
    if (!Array.isArray(message)) return
    const [type, sub, filter] = message
    if (type !== 'REQ' || !filter['#r']) return
    socket.send(JSON.stringify(['EVENT', sub, { id: '1'.repeat(64), pubkey: '2'.repeat(64), created_at: 100,
      kind: 9802, content: 'ساعت کار کتابخانه', tags: [['r', filter['#r'][0]], ['alt', 'highlight']] }]))
    socket.send(JSON.stringify(['EOSE', sub]))
  }))
  await page.goto(base)
  await page.evaluate(async () => {
    const media = HTMLMediaElement.prototype
    Object.defineProperty(media, 'duration', { get: () => 40 })
    Object.defineProperty(media, 'currentTime', { get() { return this.position ?? 0 }, set(s) { this.position = s } })
    media.play = async function () { this.dispatchEvent(new Event('play')) }
    const { recordEpisodeBoost } = await import('/src/lib/zaps.ts')
    localStorage.setItem('vozonda_nwc_uri', 'legacy-test-marker')
    localStorage.setItem('vozonda_boost_variant', 'strip')
    localStorage.setItem('vozonda_boosts_test', JSON.stringify([null, { at: 0, message: 'old', sats: 1 }]))
    recordEpisodeBoost({ id: 'boost', episodeId: 'test', sats: 42, comment: 'reader', timestampSeconds: 7, createdAt: 10 })
    const { mount, Screen } = await import('/@id/virtual:reader')
    const text = 'ساعت کار کتابخانه تا ظهر است.'
    mount(Screen, { target: document.querySelector('main'), props: {
      src: '/audio/test.mp3', jobId: 'test', title: 'خبر', sourceUrl: 'https://example.org/news',
      valueTip: { address: 'reader@example.net' },
      lines: [{ speaker: 'A', text: 'سلام', t0: 0 }, { speaker: 'B', text, t0: 12.5 }],
      clipTurnStart: 1, clipTurnEnd: 1, executiveSummary: text, executiveQuote: text, factualityScore: 1,
      keyTakeaways: [{ id: 'point', title: 'کتابخانه', text, source_quote: text, timestamp_ms: 12500, time_formatted: '0:12' }]
    } })
    document.querySelector('audio').dispatchEvent(new Event('loadedmetadata'))
  })
  const position = () => page.locator('audio').first().evaluate(el => el.currentTime)
  await page.locator('#tab-takeaways').press('Enter')
  assert.equal(await page.locator('.exec-text').evaluate(el => getComputedStyle(el).direction), 'rtl')
  await page.locator('.tk-quote-row button').click()
  assert.match(await page.locator('.tk-quote-row blockquote').innerText(), /کتابخانه/)
  await page.locator('.tk-jump-btn').press('Enter')
  assert.equal(await position(), 12.5)
  assert.equal(await page.locator('#tab-transcript').getAttribute('aria-selected'), 'true')
  console.log('PASS: RTL reader, source quote and audio jump')
  await page.locator('.pin--highlight').first().waitFor()
  assert.equal(await page.locator('.pin--highlight').count(), 1)
  assert.equal(await page.locator('.pin--boost').count(), 2)
  await page.locator('.pin--boost').last().press('Enter')
  assert.equal(await position(), 7)
  await page.locator('.pin--highlight').first().press('Enter')
  assert.equal(await position(), 12.5)
  console.log('PASS: saved, legacy and NIP-84 waveform pins')
  await page.locator('#tab-clips').click()
  await page.locator('.slice-boost-action').click()
  await page.getByText('clip unavailable', { exact: true }).first().waitFor()
  assert.equal(await page.locator('#zap-comment').count(), 0)
  await page.locator('.slice-boost-action').click()
  assert.equal(await page.locator('#zap-comment').inputValue(), `${base}e/test/clip/1-1\nساعت کار کتابخانه تا ظهر است.`)
  await page.locator('button.close').first().click()
  await page.locator('.slice-boost-action').click()
  await page.locator('#zap-comment').waitFor()
  assert.equal(requests, 2)
  assert.deepEqual(errors, [])
  console.log('PASS: clip failure, review before payment, private query removal and reuse')
  assert.equal(await page.locator('body').innerText().then(s => s.includes('legacy-test-marker')), false)
  await page.getByText('حذف اتصال محلی').click()
  assert.equal(await page.evaluate(() => localStorage.getItem('vozonda_nwc_uri')), null)
  await page.getByText('درخواست صورت‌حساب برای 100 ساتوشی').click()
  await page.getByText('کپی صورت‌حساب', { exact: true }).waitFor()
  assert.deepEqual(invoices, [{ sats: 100, signed: false }])
  await page.locator('button.close').first().click()
  console.log('PASS: legacy removal, no signer, manual invoice only')
  await page.evaluate(() => {
    const audio = document.querySelector('audio[src="/audio/test.mp3"]')
    let now = 0
    performance.now = () => now
    Object.defineProperty(audio, 'paused', { get: () => !window.running })
    window.advance = (seconds, playing) => {
      if (playing !== window.running) {
        window.running = playing
        audio.dispatchEvent(new Event(playing ? 'play' : 'pause'))
        if (playing) audio.dispatchEvent(new Event('playing'))
      }
      for (let i = 0; i < seconds; i++) {
        now += 1000
        if (playing) audio.currentTime++
        audio.dispatchEvent(new Event('timeupdate'))
      }
    }
    window.advance(0, false)
    window.calls = []
    window.webln = { enable: async () => {}, sendPayment: async pr => {
      window.calls.push(pr.split('n1')[0])
      if (window.failPayment) throw new Error('mock wallet disconnected')
      if (window.hold) await new Promise(resolve => { window.release = resolve })
      return { preimage: 'a'.repeat(64) }
    } }
  })
  const advance = (seconds, playing) => page.evaluate(([s, p]) => window.advance(s, p), [seconds, playing])
  const calls = () => page.evaluate(() => window.calls)
  const toggle = page.locator('.v4v-stream-toggle')
  const quick = page.getByRole('button', { name: 'حمایت ۵۰ ساتوشی', exact: true })
  await quick.click()
  await page.getByText('حمایت 50 ساتوشی', { exact: true }).waitFor()
  await toggle.click()
  await advance(65, false)
  await page.locator('#stream-rate').fill('17')
  await advance(30, true)
  await advance(100, false)
  await advance(29, true)
  assert.equal(invoices.length, 2)
  await page.evaluate(() => { window.hold = true })
  await advance(1, true)
  await page.waitForFunction(() => window.calls.length === 2)
  await advance(125, true)
  assert.equal(await quick.isDisabled(), true)
  assert.equal(invoices.length, 3)
  await page.evaluate(() => { window.hold = false; window.release() })
  await page.getByText('روشن (17 ساتوشی)', { exact: true }).waitFor()
  assert.deepEqual(await calls(), ['lnbc500', 'lnbc170'])
  console.log('PASS: one-click boost, active playback only, changed rate and no overlap')
  await page.evaluate(() => { window.failPayment = true })
  await advance(61, true)
  await page.getByText('پرداخت پیوسته متوقف شد.', { exact: false }).waitFor()
  assert.equal(await toggle.getAttribute('aria-pressed'), 'false')
  await advance(125, true)
  assert.equal(invoices.length, 4)
  mismatch = true
  await quick.click()
  await page.getByText('حمایت ناقص است.', { exact: false }).waitFor()
  assert.equal(invoices.length, 5)
  assert.deepEqual(await calls(), ['lnbc500', 'lnbc170', 'lnbc170'])
  assert.deepEqual(errors, [])
  console.log('PASS: uncertain result stops stream, no retries, amount mismatch blocked')
  mismatch = false
  comments = 0
  await page.evaluate(async () => {
    window.failPayment = false
    const { setActiveIdentity } = await import('/src/lib/nostr.ts')
    const sender = '3'.repeat(64)
    setActiveIdentity({ signer: 'extension', pubkey: sender })
    window.nostr = { getPublicKey: async () => sender, signEvent: async template => ({
      ...template, pubkey: sender, sig: '4'.repeat(128), id: '5'.repeat(64)
    }) }
  })
  await quick.click()
  await page.waitForFunction(() => window.calls.length === 4)
  assert.equal(callbacks.at(-1).has('comment'), false)
  assert.equal(callbacks.at(-1).has('nostr'), false)
  const rejected = await page.evaluate(async () => {
    const { prepareBoost } = await import('/src/lib/zaps.ts')
    const addr = 'reader@example.net'
    await prepareBoost(addr, 10, 'my message', undefined, '6'.repeat(64))
    return prepareBoost(addr, 10, 'my message').then(() => false, () => true)
  })
  assert.equal(rejected, true)
  const event = JSON.parse(callbacks.at(-1).get('nostr'))
  assert.equal(event.kind, 9734)
  assert.equal(event.content, 'my message')
  assert.equal(event.tags.find(([k]) => k === 'p')[1], '6'.repeat(64))
  assert.equal(callbacks.at(-1).has('comment'), false)
  console.log('PASS: explicit recipient, separate receipt signer, no silent loss of custom notes')
  await page.evaluate(async () => {
    const { mount, Screen } = await import('/@id/virtual:reader')
    const target = document.createElement('section')
    target.id = 'split-test'
    document.body.append(target)
    mount(Screen, { target, props: {
      src: '/audio/split.mp3', jobId: 'split', title: 'split', lines: [],
      valueTip: { address: 'reader@example.net', split: 50, sourceAddress: 'secondary@example.net', sourceSplit: 50 }
    } })
  })
  const split = page.locator('#split-test')
  await split.getByRole('button', { name: 'حمایت ۵۰ ساتوشی', exact: true }).click()
  await split.getByText('حمایت ناقص است.', { exact: false }).waitFor()
  assert.deepEqual(invoices.slice(-2).map(i => i.sats), [25, 25])
  assert.equal((await calls()).length, 4)
  assert.deepEqual(errors, [])
  console.log('PASS: duplicate split invoices prevented before the first wallet dispatch')
} finally {
  await browser?.close()
  await server.close()
}
