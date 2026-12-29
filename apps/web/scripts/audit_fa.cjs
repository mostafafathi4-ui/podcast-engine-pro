// Use only against a disposable loopback server: exercises settings persistence.
const { chromium } = require('playwright')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const base = process.env.CONTENT_AUDIT_BASE
const out = process.env.CONTENT_AUDIT_OUT
assert(out && /^http:\/\/127\.0\.0\.1:\d+$/.test(base))
const errors = [], checks = [], scans = []
const report = () => fs.writeFileSync(path.join(out, 'fa.json'), JSON.stringify({ checks, errors, scans }, null, 2))
function check(name, ok) { (ok ? checks : errors).push(name); report() }
async function main() {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined })
  try {
    for (const width of [1280, 360]) for (const colorScheme of ['light', 'dark']) {
      const page = await browser.newPage({ viewport: { width, height: 820 }, colorScheme, locale: 'fa-IR', reducedMotion: 'reduce', serviceWorkers: 'block' })
      page.setDefaultTimeout(12000)
      // Provider discovery may run for 15s. Allow it to settle on networkidle reloads.
      page.setDefaultNavigationTimeout(30000)
      page.on('pageerror', err => errors.push(err.message))
      await page.route('**/*', r => new URL(r.request().url()).origin === base ? r.continue() : r.abort())
      await page.routeWebSocket(/.*/, ws => ws.close())
      await page.addInitScript(() => {
        new PerformanceObserver(list => { window.lcp = list.getEntries().at(-1).startTime }).observe({ type: 'largest-contentful-paint', buffered: true })
      })
      await page.goto(base, { waitUntil: 'networkidle' })
      await page.addScriptTag({ path: require.resolve('axe-core/axe.min.js') })
      check(`${width} initial LCP under 1s`, await page.evaluate(() => window.lcp > 0 && window.lcp < 1000))
      const brand = 'پادکست سازیتو'
      const mark = await page.locator('.brand-mark').evaluate(async img => {
        await img.decode()
        return new URL(img.currentSrc).pathname
      })
      check(`${width}/${colorScheme} brand`, mark === `/sazito-mark${colorScheme === 'dark' ? '-dark' : ''}.svg`
        && await page.locator('.brand-title').innerText() === brand
        && await page.locator('meta[property="og:site_name"]').getAttribute('content') === brand)
      await page.screenshot({ path: path.join(out, `brand-${width}-${colorScheme}.png`) })
      async function scan(route) {
          const data = await page.evaluate(async () => {
            await document.fonts.ready
            await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))
            await Promise.allSettled(document.getAnimations().filter(a => a instanceof CSSTransition).map(a => a.finished))
            const root = document.documentElement
            const { violations } = await axe.run(document)
            return {
              rtl: root.lang === 'fa' && getComputedStyle(document.querySelector('main')).direction === 'rtl',
              overflow: root.scrollWidth - root.clientWidth,
              external: [...document.links].filter(a => ['http:', 'https:'].includes(a.protocol) && a.origin !== location.origin).length,
              outside: [...document.querySelectorAll('body *')].filter(e => e.getBoundingClientRect().left < -1 && e.getBoundingClientRect().width > 0).slice(0, 8).map(e => e.tagName + '.' + e.className),
              headings: document.querySelectorAll('h1').length,
              violations: violations.map(v => [v.id, v.nodes.map(n => n.target.join(' ')), v.nodes[0].failureSummary]),
              english: [...new Set(document.body.innerText.match(/[a-zA-Z]{3,}(?: [a-zA-Z]{2,})+/g) || [])], lcp: window.lcp
            }
          })
          const id = `${width}/${route}/${colorScheme}`
          scans.push({ id, ...data })
          check(id + ' local navigation', !data.external)
          check(id, data.rtl && !data.overflow && !data.violations.length && data.headings === 1 && (await page.title()).startsWith(brand))
      }
      await scan('compose')
      await page.locator('.all-toggle').press('Enter')
      check('expand templates', await page.locator('.format-card').count() > 8)
      await page.locator('.format-card').nth(1).press('Space')
      check('select template', await page.locator('.format-card').nth(1).getAttribute('aria-checked') === 'true')
      await page.locator('.customize-link').click()
      await page.locator('#ess-style-h').waitFor()
      await scan('customize')
      for (const [label, selector, route] of [
        ['کتابخانه', '.library-screen:not(.loading-screen)', 'library'], ['پایش خوراک‌ها', 'input[aria-label*="خوراک"]', 'watchlist'],
        ['متن و کتاب', '.content-layout', 'content'], ['پرسش‌های رایج', '.faq-page', 'faq'], ['دستیارها', '.agents-page', 'agents'],
        ['درباره', '.about-page', 'about'], ['تنظیمات', '#s-player-speed', 'settings']
      ]) {
        if (route === 'settings') await page.route('**/settings', r => r.fulfill({ status: 503, json: {} }), { times: 1 })
        await page.locator('.foot-nav').getByText(label, { exact: true }).press('Enter')
        if (route === 'settings') {
          await page.getByText(/دریافت تنظیمات ممکن نشد/).waitFor()
          check('no false defaults', await page.locator('#s-player-speed').count() === 0)
          await page.getByText('تلاش دوباره', { exact: true }).click()
        }
        await page.locator(selector).first().waitFor()
        check(route + ' hash', page.url().endsWith('#' + route))
        await page.locator('.skip-link').press('Enter')
        check(route + ' skip', await page.evaluate(() => document.activeElement.id === 'main-content') && page.url().endsWith('#' + route))
        await scan(route)
      }
      const speed = page.locator('#s-player-speed button')
      const before = await page.locator('#s-player-speed .sel').innerText()
      await page.route('**/settings/player.default_speed', r => r.fulfill({ status: 422, json: {} }), { times: 1 })
      await speed.first().click()
      await page.locator('.save-note').filter({ hasText: 'ذخیره نشد' }).waitFor()
      check('rollback failed save', await page.locator('#s-player-speed .sel').innerText() === before)
      await speed.nth(2).click()
      await speed.nth(3).click()
      await page.locator('.save-note').filter({ hasText: 'ذخیره شد' }).waitFor()
      await page.reload({ waitUntil: 'networkidle' })
      check('persist latest write', await page.locator('#s-player-speed .sel').innerText() === '1.5x' && await page.evaluate(() => localStorage.getItem('vozonda_player_speed')) === '1.5')
      const opposite = colorScheme === 'light' ? 'dark' : 'light'
      const scheme = () => page.evaluate(() => getComputedStyle(document.documentElement).colorScheme)
      await page.selectOption('#appearance', opposite)
      check('override system theme', await scheme() === opposite)
      await page.reload({waitUntil:'networkidle'})
      check('saved appearance and logo', await scheme() === opposite && await page.inputValue('#appearance') === opposite &&
        await page.locator('.brand-mark').getAttribute('src') === `/sazito-mark${opposite === 'dark' ? '-dark' : ''}.svg`)
      await page.selectOption('#appearance', 'system')
      check('restore system theme', await scheme() === colorScheme)
      await page.getByRole('button',{name:'نوستر (اختیاری)'}).click()
      const dialog = page.getByRole('dialog',{name:'اتصال اختیاری به نوستر'})
      for (const name of ['افزونه','امبر','npub']) {
        const tab = dialog.getByRole('tab',{name,exact:true})
        await tab.click()
        check('optional Nostr '+name, await tab.getAttribute('aria-selected') === 'true' && await dialog.evaluate(el => el.scrollWidth <= el.clientWidth))
      }
      await dialog.getByRole('button',{name:'بستن'}).click()
      await page.getByRole('button',{name:'سابقه',exact:true}).click()
      await page.locator('.library-screen:not(.loading-screen)').waitFor()
      check('history without Nostr', page.url().endsWith('#library'))
      if (width === 1280 && colorScheme === 'light') {
        let reads = 0, writes = 0
        await page.route('**/settings/tts.engine', r => { writes++; return r.abort() })
        await page.route(base + '/providers', async r => {
          if (++reads === 1) return r.fulfill({ status: 503, json: {} })
          // Exercise the old four-second timeout with a delayed, local fixture.
          await new Promise(resolve => setTimeout(resolve, 4500))
          return r.fulfill({ json: { providers: [
            { id: 'piper', label: 'Piper', installed: true, location: 'local' },
            { id: 'speechify', label: 'Speechify', installed: true, location: 'cloud' }
          ], active: ['piper', 'speechify'] } })
        })
        // Install the fixture before entering settings, avoiding two competing
        // provider requests from a hash change immediately followed by reload.
        await page.locator('.foot-nav').getByText('تنظیمات', {exact:true}).click()
        const voice = page.locator('#sec-voice')
        const retry = voice.getByRole('button', { name: 'تلاش دوباره برای دریافت صداها' })
        await retry.waitFor()
        check('failed discovery offers inline retry', await voice.locator('#s-engine').isDisabled())
        await retry.press('Enter')
        await voice.getByText(/در حال دریافت فهرست موتورهای صدا/).waitFor()
        await voice.locator('option[value="speechify"]').waitFor({ state: 'attached' })
        check('slow voice discovery recovers without changing selection', reads === 2 && writes === 0 &&
          await voice.locator('#s-engine').isEnabled() && await voice.locator('#s-engine optgroup').count() === 2)
      }
      await page.route('**/auth/session', r => r.request().method() === 'POST' ? r.fulfill({ status: 401, json: {} }) : r.fulfill({ json: { required: true, token_configured: true, authenticated: false } }))
      await page.reload()
      await page.locator('#gate-token').fill('invalid-fixture')
      await page.locator('#gate-token').press('Enter')
      await page.locator('.gate [role=alert]').filter({ hasText: 'توکن درست نیست' }).waitFor()
      check('login rejection', await page.locator('.gate').isVisible())
      await page.close()
    }
  } finally { report(); await browser.close() }
  console.log(checks.length, 'passed;', errors)
  assert.equal(errors.length, 0)
}
main().catch(err => { console.error(err); process.exitCode = 1 })
