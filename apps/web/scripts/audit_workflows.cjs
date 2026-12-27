// Exercise failure and confirmation states against synthetic data only.
const { chromium } = require('playwright')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const base = new URL(process.env.CONTENT_AUDIT_BASE || 'http://127.0.0.1:4173')
assert(['localhost', '127.0.0.1'].includes(base.hostname))
const axe = fs.readFileSync(require.resolve('axe-core/axe.min.js'), 'utf8')

async function run(browser) {
  const page = await browser.newPage({ serviceWorkers: 'block', locale: 'fa-IR' })
  page.setDefaultTimeout(9000)
  const errors = [], removed = [], additions = [], submissions = [], approvals = [], stops = []
  const stages = [{ name: 'voice', status: 'running' }]
  const job = (id, state) => ({ id, title: `قسمت ${id}`, state, created_at: Date.now(), stages, language: 'fa' })
  const queue = { ...job('queue', 'queued'), stages: [{ name: 'voice', status: 'pending' }],
    queue_position: 2, estimated_wait_ms: 60000, ahead_title: 'مقدمه <b>متن</b>', ahead_count: 0 }
  const review = { ...job('review', 'awaiting_review'), script: [
    { speaker: 'A', text: 'جملهٔ اول', src: [1] }, { speaker: 'B', text: 'جملهٔ دوم' }
  ] }
  const library = [job('done', 'done'), job('bad', 'failed'), job('live', 'running'), review, queue]
  let uploadCount = 0, rejectDelete = true, accept = false, dialogs = 0
  page.on('dialog', async d => { dialogs++; if (accept) await d.accept(); else await d.dismiss() })
  page.on('pageerror', e => errors.push(e.message))
  page.on('console', m => {
    if (m.type() === 'error' && !m.text().startsWith('Failed to load resource: the server responded with a status of 422')) errors.push(m.text())
  })
  await page.routeWebSocket(/.*/, ws => ws.close())
  await page.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url()), path = url.pathname
    if (url.origin !== base.origin) return route.abort()
    const json = body => route.fulfill({ json: body })
    const refuse = () => route.fulfill({ status: 422, json: { detail: 'درخواست آزمایشی رد شد' } })
    if (path === '/sources' || path === '/sources/upload') {
      const file = path.endsWith('upload')
      const payload = file ? `file${++uploadCount}` : req.postDataJSON().url || req.postDataJSON().text
      additions.push(payload)
      if (additions.length === 1 || payload === 'file1' || payload === 'https://example.org/b') return refuse()
      return json({ id: `s${additions.length}`, title: 'یادداشت', words: 50, chars: 320, language: 'fa',
        kind: 'note', status: payload === 'file2' ? 'failed' : 'ready' })
    }
    if (path === '/jobs') {
      if (req.method() === 'GET') return json({ jobs: library })
      submissions.push(req.postDataJSON())
      return json(queue)
    }
    if (path.startsWith('/jobs/')) {
      const [, , id, action] = path.split('/')
      if (req.method() === 'DELETE') {
        removed.push(id)
        return rejectDelete ? refuse() : json({ deleted: id })
      }
      if (action === 'events') return route.fulfill({ status: 204 })
      if (action === 'cancel' && req.method() === 'POST') {
        stops.push(id)
        if (stops.length === 1) return refuse()
        return json(job(id, 'cancelled'))
      }
      if (action === 'script') {
        approvals.push(req.postDataJSON())
        return approvals.length === 1 ? refuse() : json(job(id, 'running'))
      }
      if (!action) return json(library.find(j => j.id === id))
    }
    if (req.method() !== 'GET') { errors.push(`${req.method()} ${path}`); return route.abort() }
    return route.continue()
  })
  // Hold the event channel open without a real worker; polling still uses HTTP.
  await page.addInitScript(() => { window.EventSource = class { close() {} } })
  const el = s => page.locator(s)
  const visible = async s => {
    try { await el(s).waitFor({ state: 'visible' }) } catch (error) {
      console.error({ errors, sources: additions.length, starts: submissions.length, stops, dialogs })
      throw error
    }
  }
  async function checkView(name) {
    await page.addScriptTag({ content: axe })
    const violations = await page.evaluate(async () => (await window.axe.run(document, {
      runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] }
    })).violations.map(v => [v.id, v.nodes.map(n => n.target)]))
    if (violations.length) errors.push([name, violations])
  }
  await page.goto(base.href)
  const field = el('.composer textarea')
  const note = 'یادداشت برای آزمون حفظ متن. '.repeat(12)
  await field.fill(note)
  await el('.launch-btn').click()
  await visible('.composer [role=alert]')
  assert.equal(await field.inputValue(), note)
  assert.equal(submissions.length, 0)
  await el('.add-btn').click()
  await visible('.source-tray-list li')
  assert.equal(await field.inputValue(), '')
  await field.fill('https://example.org/a\nhttps://example.org/b')
  await el('.launch-btn').click()
  await visible('.composer [role=alert]')
  assert.equal(await field.inputValue(), 'https://example.org/b')
  assert.equal(submissions.length, 0)
  await field.fill('')
  await el('.composer input[type=file]').setInputFiles(['اول.txt', 'دوم.txt'].map(name => ({ name, mimeType: 'text/plain', buffer: Buffer.from(note) })))
  await visible('.card-failed')
  assert.match(await el('.composer [role=alert]').innerText(), /اول.txt/)
  assert.equal(uploadCount, 2)
  await el('.launch-btn').click()
  await visible('.fail-confirm-bar')
  assert.match(await el('.fail-confirm-bar').innerText(), /خواندن/)
  assert.equal(submissions.length, 0)
  await checkView('sources')
  await el('.cancel-bypass-btn').click()
  await el('.launch-btn').click()
  await el('.bypass-btn').evaluate(b => { b.click(); b.click() })
  await visible('.qi-cancel')
  assert.deepEqual(submissions.map(s => s.sources.map(r => r.id)), [['s2', 's3']])
  assert.match(await el('.qi-pos').innerText(), /مقدمه <b>متن<\/b>.*دقیقه/)
  assert.equal(await el('.qi-pos b').count(), 0)
  await el('.qi-cancel').click()
  await page.getByText(/توقف ساخت ممکن نشد/).waitFor()
  await el('.qi-cancel').evaluate(b => { b.click(); b.click() })
  await page.getByText('ساخت متوقف شد.').waitFor()
  assert.deepEqual(stops, ['queue', 'queue'])
  console.log('PASS source recovery, partial links, file failures, explicit omission, queued cancellation and retry')
  await page.goto(base.href + '#e=review')
  await el('#rv-title').fill('عنوان ویرایش شده')
  await el('#rv-0').fill('')
  await el('#rv-1').fill('')
  assert(await el('.review .go').isDisabled())
  await el('#rv-0').fill(' متن نهایی ')
  await checkView('review')
  await el('.review .go').click()
  await page.getByText(/تأیید متن انجام نشد/).waitFor()
  assert.equal(await el('#rv-0').inputValue(), ' متن نهایی ')
  await el('.review .go').evaluate(b => { b.click(); b.click() })
  await visible('.qi-cancel')
  assert.equal(approvals.length, 2)
  assert.deepEqual(approvals[1], { title: 'عنوان ویرایش شده', lines: [{ speaker: 'A', text: 'متن نهایی', src: [1] }] })
  await el('.qi-cancel').click()
  await checkView('confirmation')
  await page.getByRole('button', { name: /^خیر/ }).click()
  assert.equal(stops.length, 2)
  await el('.qi-cancel').click()
  await page.getByRole('button', { name: /^بله/ }).click()
  await page.getByText('ساخت متوقف شد.').waitFor()
  assert.deepEqual(stops, ['queue', 'queue', 'review'])
  assert.deepEqual(removed, [])
  console.log('PASS review validation, title, turns, citations, approval recovery and voice-stage confirmation')
  await page.goto(base.href + '#library')
  await el('.row-delete-btn').click()
  assert.equal(dialogs, 1)
  assert.deepEqual(removed, [])
  accept = true
  await el('.row-delete-btn').click()
  await visible('.library-screen [role=alert]')
  await visible('.row-delete-btn')
  rejectDelete = false
  await el('.graveyard-summary').click()
  assert.equal(await el('.ghosts li').count(), 1)
  await el('.clear-failed').click()
  await el('.graveyard').waitFor({ state: 'detached' })
  await el('.row-delete-btn').click()
  await page.getByText(/کتابخانه خالی است/).waitFor()
  assert.deepEqual(removed, ['done', 'bad', 'done'])
  assert.equal(dialogs, 4)
  console.log('PASS delete dismissal, rejection, retention, failed-only cleanup and confirmed removal')
  assert.deepEqual(errors, [])
  console.log('PASS no unexpected browser errors or axe violations')
}

chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined }).then(async browser => {
  try { await run(browser) } finally { await browser.close() }
}).catch(e => { console.error(e); process.exitCode = 1 })
