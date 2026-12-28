// Run against a disposable local DB only. No cloud services required.
const { chromium } = require('playwright')
const assert = require('node:assert/strict')
const path = require('node:path')
const base = process.env.CONTENT_AUDIT_BASE
const out = process.env.CONTENT_AUDIT_OUT
assert(out && /^http:\/\/127\.0\.0\.1:\d+$/.test(base))

async function audit() {
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined})
  try {
    const page = await browser.newPage({viewport:{width:390,height:820},locale:'fa-IR',serviceWorkers:'block'})
    const errors = []
    page.setDefaultTimeout(12000)
    page.on('pageerror', e => errors.push(e.message))
    page.on('dialog', dialog => dialog.accept())
    await page.route('**/*', r => new URL(r.request().url()).origin === base ? r.continue() : r.abort())
    const dialog = page.locator('dialog[open]')
    const item = dialog.locator('[data-profile]')
    const button = (scope,name) => scope.getByRole('button',{name,exact:true})
    const status = text => dialog.locator('[role=status]').filter({hasText:text}).waitFor()
    const close = async () => { await page.keyboard.press('Escape'); await dialog.waitFor({state:'hidden'}) }
    await page.goto(base+'/#settings',{waitUntil:'domcontentloaded'})
    await page.locator('#manage-llm').waitFor()
    assert.equal(await page.evaluate(()=>getComputedStyle(document.documentElement).getPropertyValue('--radius').trim()),'12px')
    for (const kind of ['llm','tts']) {
      const open = () => page.locator('#manage-'+kind).click()
      const speech = kind === 'tts'
      await open()
      await dialog.locator('form').waitFor()
      assert.equal(await item.count(),0)
      if (!speech) {
        const presets = dialog.locator('[data-templates] button')
        assert.equal(await presets.count(),8)
        await presets.first().click()
        assert.equal(await page.inputValue('#pm-base'),'https://api.openai.com/v1')
        assert.equal(await page.inputValue('#pm-key'),'')
        assert.equal(await item.count(),0)
        await button(dialog,'افزودن سرویس سفارشی').click()
      }
      await page.fill('#pm-name',kind)
      await page.fill('#pm-base','http://127.0.0.1:1/v1')
      await page.fill('#pm-key','fixture-only')
      await page.fill('#pm-models','one\ntwo')
      if (speech) await page.fill('#pm-voice','sample')
      await button(dialog.locator('form'),'ذخیره').click()
      await item.waitFor()
      assert.equal(await page.inputValue('#pm-key'),'')
      await item.locator('select').selectOption('two')
      if (!speech) {
        await page.route('**/managed/llm/*/trial',r=>r.fulfill({json:{status:'ok'}}))
        const req = page.waitForRequest('**/managed/llm/*/trial')
        await button(item,'آزمایش تولید متن').click()
        await status('تولید متن آزمایشی موفق بود')
        assert.deepEqual((await req).postDataJSON(),{id:'two'})
      }
      await button(item,'انتخاب').click()
      await status('فعال شد')
      await close()
      await page.reload({waitUntil:'domcontentloaded'})
      await page.locator(speech ? '#s-engine option[value=speech_http]:enabled' : '#manage-llm').waitFor({state:'attached'})
      assert.equal(await page.inputValue(speech ? '#s-engine':'#s-llm-engine'),speech ? 'speech_http':'custom')
      await open()
      await item.locator('strong').filter({hasText:'فعال'}).waitFor()
      assert.equal(await item.locator('select').inputValue(),'two')
      await page.addScriptTag({path:require.resolve('axe-core/axe.min.js')})
      const report = await dialog.evaluate(async el=>({overflow:el.scrollWidth-el.clientWidth, issues:(await axe.run(el)).violations.map(v=>[v.id,v.nodes[0].target])}))
      await page.screenshot({path:path.join(out,kind+'.png')})
      assert.deepEqual(report,{overflow:0,issues:[]})
      await button(item,'ویرایش').click()
      assert.equal(await page.inputValue('#pm-key'),'')
      await page.fill('#pm-name','changed')
      await page.fill('#pm-key','replacement-fixture')
      await page.fill('#pm-models','two\nthree')
      await button(dialog.locator('form'),'ذخیره').click()
      await item.filter({hasText:'changed'}).waitFor()
      assert.deepEqual(await item.locator('option').allTextContents(),['two','three'])
      await button(item,'حذف').click()
      await status('حذف شد')
      assert.equal(await item.count(),0)
      await dialog.locator('summary').click()
      if (speech) {
        const engine = dialog.locator('[data-engine=speechify]')
        for (const key of ['first','second']) {
          await engine.locator('input[type=password]').fill(key)
          await engine.locator('.model').fill('fixture')
          await engine.locator('.voice').fill('test-voice')
          await button(engine,'ذخیره').click()
          await status('تنظیمات صدا ذخیره شد')
          assert.equal(await engine.locator('input[type=password]').inputValue(),'')
        }
        await page.locator('#s-engine option[value=speechify]:enabled').waitFor({state:'attached'})
        await button(engine,'حذف کلید').click()
        await status('کلید پنل حذف شد')
        assert.equal(await engine.locator('.voice').inputValue(),'test-voice')
        await button(engine,'غیرفعال کردن').click()
        await status('موتور غیرفعال شد')
        await button(engine,'بازگرداندن موتور').click()
        await status('موتور به فهرست برگشت')
        assert.equal(await engine.locator('.voice').inputValue(),'test-voice')
        await button(engine,'حذف تنظیمات و موتور').click()
        await status('تنظیمات پنل حذف و موتور غیرفعال شد')
        await button(engine,'بازگرداندن موتور').click()
        await status('موتور به فهرست برگشت')
        assert.equal(await engine.locator('.voice').inputValue(),'')
      } else {
        const options = {baseURL:'http://127.0.0.1:1/v1',apiKey:'dummy'}
        const provider = {
          invalidURL:{options:{baseURL:42}},
          invalidKey:{options:{...options,apiKey:{}}},
          invalidModels:{options,models:'invalid'},
          missingURL:{models:{}},
          sample:{options,models:{'\u200bmodel':{name:'Example'}}},
          duplicate:{name:' sample ',options:{...options,baseURL:options.baseURL+'/'}}
        }
        const upload = () => dialog.locator('input[type=file]').setInputFiles({name:'example.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify({provider}))})
        await upload()
        await status('1 سرویس ثبت شد')
        for (const id of ['invalidURL','invalidKey','invalidModels','missingURL','duplicate']) {
          assert.ok((await dialog.locator('[role=status]').innerText()).includes(id))
        }
        assert.equal(await item.count(),1)
        assert.equal(await item.locator('select').inputValue(),'model')
        await upload()
        await status('0 سرویس ثبت شد')
        assert.equal(await item.count(),1)
        assert.equal(await item.locator('strong').innerText(),'sample')
        await button(item,'حذف').click()
        await status('حذف شد')
      }
      await close()
      console.log('PASS',kind,'CRUD, select second model, reload, rotate key, axe and mobile layout')
    }
    const target = 'router/vendor/writer:fast'
    const catalog = ['opencode/alpha', 'other/'+'x'.repeat(220), ...Array.from({length:100}, (_,i)=>`other/test-${i}`), target]
    let requests = 0
    await page.route(base+'/llm/models?engine=opencode&all_providers=true', route =>
      route.fulfill({json:{engine:'opencode',models:++requests === 1 ? [] : catalog}}))
    await page.selectOption('#s-llm-backup','opencode')
    await page.getByText('فهرستی دریافت نشد.',{exact:false}).waitFor()
    await button(page,'دریافت دوبارهٔ فهرست مدل‌ها').click()
    const search = page.locator('#s-opencode-search')
    const chips = page.locator('.model-chip')
    const ordered = page.locator('#s-llm-opencode-models')
    await search.waitFor()
    assert.equal(await chips.count(),20)
    assert.ok(await chips.evaluateAll(nodes => nodes.every(n => n.scrollWidth <= n.clientWidth && n.getBoundingClientRect().right <= innerWidth)))
    await button(page,'نمایش مدل‌های بیشتر').click()
    assert.equal(await chips.count(),40)
    await search.fill('missing-model')
    await page.getByText('مدلی پیدا نشد.',{exact:true}).waitFor()
    await search.fill('ROUTER/vendor')
    assert.equal(await chips.count(),1)
    const add = async () => {
      const saved = page.waitForResponse(r=>r.url().endsWith('/settings/llm.opencode_models') && r.request().method()==='PUT')
      await chips.first().press('Enter')
      assert.ok((await saved).ok())
    }
    await add()
    await chips.first().click()
    assert.equal(await ordered.inputValue(),target)
    await search.fill('opencode/')
    await add()
    assert.equal(requests,2)
    await page.reload({waitUntil:'domcontentloaded'})
    await search.waitFor()
    assert.equal(await ordered.inputValue(),target+', opencode/alpha')
    assert.equal(await page.inputValue('#s-llm-backup'),'opencode')
    console.log('PASS OpenCode backup catalog, retry, mobile, search, keyboard selection, deduplication and saved order')
    assert.deepEqual(errors,[])
    console.log('PASS JSON import, builtin override, discovery, zero page errors')
  } finally { await browser.close() }
}
audit().catch(e=>{console.error(e);process.exitCode=1})
