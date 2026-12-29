// Disposable server. Intercept submissions before any writer or voice dispatch.
const { chromium } = require('playwright')
const assert = require('node:assert/strict')
const base = process.env.CONTENT_AUDIT_BASE
assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(base))
async function main() {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH})
  try {
    const page = await browser.newPage({serviceWorkers:'block',locale:'fa-IR'})
    const failures = [], requests = []
    page.on('pageerror', e => failures.push(e.message))
    page.setDefaultTimeout(15000)
    await page.route('**/*',r => {
      const req = r.request(), url = new URL(req.url())
      if (url.origin !== base) return r.abort()
      if (url.pathname === '/jobs' && req.method() === 'POST') {
        requests.push(req.postDataJSON())
        return r.fulfill({status:422,json:{detail:'HTTP 422'}})
      }
      return r.continue()
    })
    await page.addInitScript(() => {
      window.played = []
      const play = HTMLMediaElement.prototype.play
      HTMLMediaElement.prototype.play = function () {
        this.addEventListener('playing', () => window.played.push(this.src), {once:true})
        return play.call(this)
      }
    })
    await page.goto(base)
    await page.locator('.all-toggle').click()
    await page.locator('.format-card').filter({hasText:'گزارش روایی'}).click()
    assert.match(await page.locator('.sum-line').innerText(),/تک‌راوی/)
    for (const lang of ['fa','en']) {
      await page.getByLabel('زبان نمونهٔ قالب').selectOption(lang)
      await page.locator('.sample-btn').click()
      await page.waitForFunction(lang => window.played.some(src => src.endsWith('/templates/'+(lang==='fa'?'fa/':'')+'feature_story.mp3')),lang)
      await page.locator('.sample-btn').click()
    }
    await page.locator('.smart-input').fill('امروز در این برنامه دربارهٔ سفر و گردش در طبیعت صحبت می‌کنیم. '.repeat(8))
    await page.locator('.add-btn').click()
    await page.locator('.source-tray-list').waitFor()
    await page.locator('.customize-link').click()
    for (const count of [1,2,3]) {
      if (count === 2) await page.getByRole('radio',{name:'گفت‌وگو',exact:true}).click()
      if (count === 3) await page.locator('[aria-label="تعداد گویندگان"]').getByText('3',{exact:true}).click()
      const lang = count === 2 ? 'fa' : 'auto'
      await page.locator('#c-lang-top').selectOption(lang)
      const response = page.waitForResponse(r => r.url() === base+'/jobs' && r.request().method()==='POST')
      await page.locator('.launch-btn').click()
      await response
      const job = requests.at(-1)
      assert.deepEqual([job.format,job.hosts,job.voice.count,job.language],[count===1?'narration':'dialog',count,count,lang])
      await page.getByText(/ورودی معتبر نیست/).waitFor()
    }
    assert.equal(requests.length,3)
    assert.deepEqual(failures,[])
    console.log('PASS Persian and English playback; 1/2/3 speaker payload, language, Persian error')
  } finally { await browser.close() }
}
main().catch(e => {console.error(e);process.exitCode=1})
