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
    const writers = page.locator('#sec-script [data-directory=llm]')
    const voices = page.locator('#sec-voice [data-directory=tts]')
    const writerMenu = page.locator('#s-llm-engine')
    const templates = ['OpenAI','Anthropic','DeepSeek','xAI','Mistral AI','Groq','NVIDIA NIM','Together AI']
    const browseWrites = []
    page.on('request', req => {
      if (req.method() !== 'GET' && /^\/(managed|settings)\//.test(new URL(req.url()).pathname)) browseWrites.push(req.method())
    })
    await page.route('**/managed/llm', r=>r.fulfill({status:503,json:{}}),{times:1})
    await page.goto(base+'/#settings',{waitUntil:'domcontentloaded'})
    await page.locator('#manage-llm').waitFor()
    assert.equal(await page.evaluate(()=>getComputedStyle(document.documentElement).getPropertyValue('--radius').trim()),'12px')
    await page.locator('a[href="#settings/writers"]').click()
    await writers.locator('[role=alert]').waitFor()
    await button(writers,'تلاش دوباره برای دریافت سرویس‌ها').click()
    await writers.getByText(/در این نصب هنوز نویسنده/).waitFor()
    assert.deepEqual(await writers.locator('.templates button').allTextContents(),templates)
    assert.deepEqual(await writerMenu.locator('option[value^="template:"]').allTextContents(),templates)
    const original = await writerMenu.inputValue()
    for (const label of templates) {
      await button(writers,label).press('Enter')
      await dialog.locator('#pm-key:focus').waitFor()
      assert.equal(await page.inputValue('#pm-name'),label)
      assert.equal(await page.inputValue('#pm-key'),'')
      assert.ok((await page.inputValue('#pm-base')).startsWith('https://'))
      await close()
    }
    await writerMenu.selectOption('template:OpenAI')
    await dialog.locator('#pm-key:focus').waitFor()
    assert.equal(await writerMenu.inputValue(),original)
    await close()
    await page.locator('a[href="#settings/voices"]').click()
    const adapters = ['elevenlabs','speechify','fish','tts_ai','camb','voxtral']
    for (const id of adapters) {
      await voices.locator(`[data-adapter=${id}]`).click()
      await dialog.locator(`[data-engine=${id}]:focus`).waitFor()
      assert.equal(await dialog.locator(`[data-engine=${id}] input[type=password]`).inputValue(),'')
      await close()
    }
    await page.addScriptTag({path:require.resolve('axe-core/axe.min.js')})
    for (const dir of [writers,voices]) {
      const report = await dir.evaluate(async el=>({overflow:el.scrollWidth-el.clientWidth, issues:(await axe.run(el)).violations.map(v=>v.id)}))
      assert.deepEqual(report,{overflow:0,issues:[]})
      await button(dir,'افزودن سرویس سفارشی').click()
      await dialog.locator('#pm-name:focus').waitFor()
      assert.equal(await page.inputValue('#pm-base'),'')
      await close()
    }
    assert.deepEqual(browseWrites,[])
    console.log('PASS visible settings directories, retry, eight shortcuts, six speech adapters, keyboard and no writes on browse')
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
      const beforeSave = browseWrites.length
      if (!speech) {
        const interrupt = async route => {
          if (route.request().method() !== 'GET') return route.continue()
          await page.unroute('**/managed/llm',interrupt)
          await route.fulfill({status:503,json:{}})
        }
        await page.route('**/managed/llm',interrupt)
      }
      await button(dialog.locator('form'),'ذخیره').click()
      if (!speech) {
        await dialog.locator('[role=alert]').filter({hasText:'ذخیره شد'}).waitFor()
        await writers.locator('[role=alert]').waitFor({state:'attached'})
        await button(dialog,'تازه‌سازی').click()
        await writers.locator('[data-saved]').waitFor({state:'attached'})
        assert.deepEqual(browseWrites.slice(beforeSave),['POST'])
        console.log('PASS profile read recovery updates both lists with one save')
      }
      await item.waitFor()
      assert.equal(await page.inputValue('#pm-key'),'')
      if (!speech) {
        await page.route('**/managed/llm/*/probe',r=>r.fulfill({json:{status:'ok',models:[{id:'two',name:'ignored'},{id:'more',name:'extra'}]}}))
        await button(item,'دریافت مدل‌ها').click()
        await status('تولید متن آزمایش نشده است')
        assert.deepEqual(await item.locator('option').allTextContents(),['one','two','extra (more)'])
        await writers.locator('[data-saved]').filter({hasText:'3 مدل'}).waitFor({state:'attached'})
        assert.equal(await writerMenu.inputValue(),original)
      }
      await item.locator('select').selectOption('two')
      if (!speech) {
        let trials=0
        await page.route('**/managed/llm/*/trial',r=>r.fulfill({json:{status:++trials===1?'unknown':'ok'}}))
        await button(item,'آزمایش تولید متن').click()
        await dialog.locator('[role=alert]').filter({hasText:'نتیجه نامشخص'}).waitFor()
        assert.equal(trials,1)
        await item.locator('select').selectOption('one')
        const req = page.waitForRequest('**/managed/llm/*/trial')
        await button(item,'آزمایش تولید متن').click()
        await status('تولید متن آزمایشی موفق بود')
        assert.deepEqual((await req).postDataJSON(),{id:'one'})
        assert.equal(trials,2)
        await item.locator('select').selectOption('two')
      }
      await button(item,'انتخاب').click()
      await status('فعال شد')
      await close()
      await page.reload({waitUntil:'domcontentloaded'})
      await page.locator(speech ? '#s-engine option[value=speech_http]:enabled' : '#manage-llm').waitFor({state:'attached'})
      assert.equal(await page.inputValue(speech ? '#s-engine':'#s-llm-engine'),speech ? 'speech_http':'custom')
      const inline = (speech ? voices : writers).locator('[data-saved]')
      await inline.filter({hasText:'فعال'}).waitFor()
      assert.ok((await inline.innerText()).includes(kind))
      if (!speech) {
        const backup = page.locator('#s-llm-backup')
        assert.deepEqual(await backup.locator('option[value^="template:"]').allTextContents(),templates)
        const prefix='profile:'+await inline.getAttribute('data-saved')+':'
        assert.equal(await backup.locator(`option[value="${prefix}two"]`).isDisabled(),true)
        const saved = page.waitForResponse('**/select?backup=true')
        await backup.selectOption(prefix+'one')
        assert.ok((await saved).ok())
        await page.reload({waitUntil:'domcontentloaded'})
        await inline.filter({hasText:'فعال'}).waitFor()
        assert.equal(await backup.inputValue(),prefix+'one')
        assert.equal(await writerMenu.inputValue(),'custom')
        const cleared = page.waitForResponse(r => r.url().includes('/settings/llm.backup_engine') && r.request().method()==='PUT')
        await backup.selectOption('none')
        assert.ok((await cleared).ok())
        assert.equal(await backup.inputValue(),'none')
      }
      await inline.click()
      await item.locator('select').waitFor()
      await dialog.locator('[data-profile]:focus').waitFor()
      if (!speech) {
        await close()
        await writerMenu.selectOption({value:'profile:'+await inline.getAttribute('data-saved')})
        await dialog.locator('[data-profile]:focus').waitFor()
        assert.equal(await writerMenu.inputValue(),'custom')
      }
      await item.locator('strong').filter({hasText:'فعال'}).waitFor()
      assert.equal(await item.locator('select').inputValue(),'two')
      await page.addScriptTag({path:require.resolve('axe-core/axe.min.js')})
      const report = await dialog.evaluate(async el=>({overflow:el.scrollWidth-el.clientWidth, issues:(await axe.run(el)).violations.map(v=>[v.id,v.nodes[0].target])}))
      await page.screenshot({path:path.join(out,kind+'.png')})
      assert.deepEqual(report,{overflow:0,issues:[]})
      await button(item,'ویرایش').click()
      assert.equal(await page.inputValue('#pm-key'),'')
      await page.fill('#pm-base','http://127.0.0.1:2/v1')
      await button(dialog.locator('form'),'ذخیره').click()
      await dialog.locator('[role=alert]').filter({hasText:'کلید جدید'}).waitFor()
      assert.ok((await item.innerText()).includes('127.0.0.1:1/v1'))
      await page.fill('#pm-name','changed')
      await page.fill('#pm-key','replacement-fixture')
      await page.fill('#pm-models','two\nthree')
      await button(dialog.locator('form'),'ذخیره').click()
      await item.filter({hasText:'changed'}).waitFor()
      await inline.filter({hasText:'changed'}).waitFor({state:'attached'})
      assert.ok((await item.innerText()).includes('127.0.0.1:2/v1'))
      assert.deepEqual(await item.locator('option').allTextContents(),['two','three'])
      await button(item,'ویرایش').click()
      await dialog.getByLabel('حذف کلید قبلی').check()
      await button(dialog.locator('form'),'ذخیره').click()
      await inline.filter({hasText:'بدون کلید'}).waitFor({state:'attached'})
      await button(item,'حذف').click()
      await status('حذف شد')
      assert.equal(await item.count(),0)
      await inline.waitFor({state:'detached'})
      if (speech) {
        const engine = dialog.locator('[data-engine=speechify]')
        assert.ok(await engine.isVisible())
        const draft = dialog.locator('[data-engine=fish] .voice')
        await draft.fill('unsaved')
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
        await voices.locator('[data-adapter=speechify]').filter({hasText:'غیرفعال'}).waitFor({state:'attached'})
        await button(engine,'بازگرداندن موتور').click()
        await status('موتور به فهرست برگشت')
        assert.equal(await engine.locator('.voice').inputValue(),'test-voice')
        await button(engine,'حذف تنظیمات و موتور').click()
        await status('تنظیمات پنل حذف و موتور غیرفعال شد')
        const disabled = voices.locator('[data-adapter=speechify]').filter({hasText:'غیرفعال'})
        await disabled.waitFor({state:'attached'})
        // The write succeeds even when a subsequent read fails. Retrying the
        // settings read must not replay the write or discard another draft.
        const writes = browseWrites.length
        await page.route('**/settings',r=>r.fulfill({status:503,json:{}}),{times:1})
        const response = page.waitForResponse('**/managed/builtin/speechify')
        await button(engine,'بازگرداندن موتور').click()
        assert.equal((await response).status(),200)
        await status('موتور به فهرست برگشت')
        await page.getByText(/دریافت تنظیمات ممکن نشد/).waitFor({state:'attached'})
        await disabled.waitFor({state:'detached'})
        await voices.locator('[data-adapter=speechify]').waitFor({state:'attached'})
        assert.equal(await draft.inputValue(),'unsaved')
        assert.equal(await engine.locator('.voice').inputValue(),'')
        await close()
        const retry = page.waitForResponse('**/settings')
        await button(page,'تلاش دوباره').click()
        assert.equal((await retry).status(),200)
        assert.deepEqual(browseWrites.slice(writes),['PUT'])
        await voices.locator('[data-adapter=speechify]').click()
        await dialog.locator('[data-engine=speechify]:focus').waitFor()
        assert.equal(await engine.locator('.voice').inputValue(),'')
        assert.equal(await draft.inputValue(),'')
        console.log('PASS second restore, failed background refresh, preserved draft and read-only retry')
      } else {
        await dialog.locator('summary').click()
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
    for (const [route,control] of [['voices','#s-engine'],['writers','#s-llm-engine']]) {
      for (const width of [390,1280]) {
        console.log('checking',route,width)
        await page.setViewportSize({width,height:900})
        await page.goto('about:blank')
        await page.goto(base+'/#settings/'+route,{waitUntil:'domcontentloaded'})
        await page.waitForFunction(selector=>{
          const el=document.querySelector(selector)
          if (!el) return false
          const rect=el.getBoundingClientRect()
          return rect.top>=document.querySelector('.settings-nav').getBoundingClientRect().bottom && rect.bottom<innerHeight
        },control)
        const firstCard = route==='voices'?voices.locator('[data-adapter=fish]'):button(writers,'OpenAI')
        await firstCard.waitFor()
        assert.ok(await firstCard.evaluate(el=>el.getBoundingClientRect().bottom<innerHeight))
        assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
      }
    }
    console.log('PASS mobile and desktop settings deep links and restored active profiles')
    console.log('PASS OpenCode backup catalog, retry, mobile, search, keyboard selection, deduplication and saved order')
    assert.deepEqual(errors,[])
    console.log('PASS JSON import, builtin override, discovery, zero page errors')
  } finally { await browser.close() }
}
audit().catch(e=>{console.error(e);process.exitCode=1})
