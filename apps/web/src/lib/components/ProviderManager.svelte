<script lang="ts">
  import { onMount, tick } from 'svelte'
  import Icon from './Icon.svelte'
  import { templates, voiceNames, type Target } from './ProviderDirectory.svelte'
  import {
    fetchProfiles, saveProfile, deleteProfile, selectProfile, probeLlmProfile, trialWriter,
    fetchTtsKeys, deleteTtsKey, setTtsKey, type ProfileKind, type ManagedProfile,
    type Builtins, type ManagedModel, type ProfileDraft
  } from '../api'

  let { kind, active, engines, onClose, onChanged, target }: {
    target: Target
    engines: { id: string; installed: boolean }[]
    kind: ProfileKind; active?: string; onClose: () => void
    onChanged: (kind: ProfileKind, list: ManagedProfile[] | null, adapters: Builtins) => void
  } = $props()
  const speech = $derived(kind === 'tts')
  let panel: HTMLDialogElement
  let nameField: HTMLInputElement
  let profiles = $state<ManagedProfile[]>([])
  let builtin = $state<Builtins>({})
  let savedAdapters: Builtins = {}
  let secrets = $state<Record<string, string>>({})
  let picks = $state<Record<string, string>>({})
  let busy = $state(false)
  let error = $state('')
  let message = $state('')
  let pendingRefresh = $state('')
  let editing = $state('')
  let name = $state('')
  let base = $state('')
  let voice = $state('')
  let key = $state('')
  let clear = $state(false)
  let models = $state('')
  async function reveal(node: HTMLElement | null) {
    await tick()
    if (!panel?.open || !node) return
    node.focus({preventScroll:true})
    node.scrollIntoView({block:'center'})
  }

  function prepare(label: string, url: string) {
    edit()
    name = label
    base = url
    void reveal(label ? panel.querySelector('#pm-key') : nameField)
  }

  async function trial(p: ManagedProfile) {
    const model = picks[p.id] ?? ''
    if (!confirm(`یک درخواست کوتاه آزمایشی به ${p.name} برای ${model} ارسال شود؟ ممکن است هزینه داشته باشد.`)) return
    const result = await trialWriter(p.id, model).catch(() => ({status: 'unknown' as const}))
    const label = `${p.name} · ${model}`
    if (result.status === 'unknown') throw new Error(`${label} · نتیجه نامشخص است. پیش از تکرار، مصرف را بررسی کنید.`)
    if (result.status === 'error') throw new Error(`${label} · ${result.error}`)
    message = `${label} · تولید متن آزمایشی موفق بود.`
  }

  async function load() {
    profiles = await fetchProfiles(kind)
    for (const p of profiles) picks[p.id] = p.selected || p.models[0]?.id || ''
    if (speech) {
      savedAdapters = await fetchTtsKeys()
      builtin = structuredClone(savedAdapters)
    }
  }

  async function updateEngine(id: string, action: 'save' | 'disable' | 'enable' | 'clear' | 'remove') {
    const entry = builtin[id]
    if (!entry) return
    const messages = {
      save: 'تنظیمات صدا ذخیره شد', disable: 'موتور غیرفعال شد', enable: 'موتور به فهرست برگشت',
      clear: 'کلید پنل حذف شد', remove: 'تنظیمات پنل حذف و موتور غیرفعال شد'
    }
    if (action === 'clear' && !confirm(`کلید پنل ${id} حذف و کلید سرور جایگزین شود؟`)) return
    if (action === 'remove' && !confirm(`کلید، مدل و صدای پنل ${id} حذف و موتور غیرفعال شود؟ فایل سرور حفظ می‌شود.`)) return
    if (action === 'disable' && !confirm(`موتور ${id} غیرفعال شود؟ اگر انتخاب شده باشد، موتور قسمت به پایپر تغییر می‌کند.`)) return
    const save = action === 'save'
    const saved = await setTtsKey(id, save ? secrets[id] ?? '' : '', save ? entry.model : '', save ? entry.voice : '', action)
    secrets[id] = ''
    // The PUT returns the committed entry. Do not lose edits in other cards or
    // turn a completed write into a failure if background discovery is slow.
    builtin[id] = { ...saved }
    savedAdapters = { ...savedAdapters, [id]: saved }
    onChanged(kind, profiles, savedAdapters)
    message = messages[action]
  }

  async function run(action: () => Promise<void>) {
    if (busy) return
    busy = true
    error = message = ''
    try { await action() }
    catch (e) { error = e instanceof Error ? e.message : 'عملیات انجام نشد' }
    finally { busy = false }
  }

  async function start() {
    await load()
    await tick()
    if (!panel?.open || target === 'all') return
    if (target === 'new') return prepare('', '')
    const choice = target
    if ('template' in choice) {
      const entry = templates.find(([name]) => name === choice.template)
      if (entry) prepare(entry[0], entry[1])
      return
    }
    const card = [...panel.querySelectorAll<HTMLElement>('section')].find(el =>
      'engine' in choice ? el.dataset.engine === choice.engine : el.dataset.profile === choice.profile)
    if (!card) throw new Error('این سرویس در فهرست فعلی پیدا نشد. فهرست را تازه کنید.')
    await reveal(card)
  }

  onMount(() => {
    panel.showModal()
    void run(start)
    return () => panel.close()
  })

  async function refresh(text: string) {
    pendingRefresh = text
    try { await load() }
    catch {
      onChanged(kind, null, savedAdapters)
      throw new Error(`${text} دریافت فهرست تازه ممکن نشد. برای دریافت دوباره «تازه‌سازی» را بزنید.`)
    }
    pendingRefresh = ''
    onChanged(kind, profiles, savedAdapters)
    message = text
  }

  function edit(p?: ManagedProfile) {
    editing = p?.id ?? ''
    name = p?.name ?? ''
    base = p?.base ?? ''
    voice = p?.voice ?? ''
    clear = false
    key = ''
    models = p?.models.map(m => m.id === m.name ? m.id : `${m.id} | ${m.name}`).join('\n') ?? ''
    error = message = ''
    if (p) void reveal(nameField)
  }

  function parseModels(raw: string): ManagedModel[] {
    return raw.split('\n').filter(line => line.trim()).map(line => {
      const [id = '', label] = line.split('|').map(s => s.trim())
      return { id, name: label || id }
    })
  }

  async function save() {
    const p = await saveProfile(kind, editing, { name, base, voice, key, clear_key: clear, models: parseModels(models) })
    edit()
    await refresh(`${p.name} ذخیره شد. برای استفاده، مدل را انتخاب کنید.`)
    await reveal(panel?.querySelector(`[data-profile="${p.id}"]`))
  }

  async function probe(p: ManagedProfile) {
    const result = await probeLlmProfile(p.id)
    if (result.status !== 'ok') throw new Error(result.error || 'فهرست مدل‌ها دریافت نشد')
    const list = result.models ?? []
    const text = `${list.length} مدل در فهرست سرویس؛ تولید متن آزمایش نشده است.`
    if (list.length) {
      const merged = new Map(p.models.map(m => [m.id, m]))
      for (const m of list) if (!merged.has(m.id)) merged.set(m.id, m)
      await saveProfile(kind, p.id, { name: p.name, base: p.base, key: '', clear_key: false, voice: '', models: [...merged.values()] })
      await refresh(text)
    } else {
      message = text
    }
  }

  function isObject(value: unknown): value is Record<string, unknown> {
    return value !== null && typeof value === 'object' && !Array.isArray(value)
  }

  function importedWriter(id: string, item: unknown): ProfileDraft | null {
    if (!isObject(item) || !isObject(item.options)) return null
    const { baseURL, apiKey = '' } = item.options
    if (typeof baseURL !== 'string' || typeof apiKey !== 'string') return null
    const base = baseURL.trim().replace(/\/+$/, '')
    const key = apiKey.trim()
    const name = (typeof item.name === 'string' && item.name.trim()) || id.trim()
    if (!base || !name || key.startsWith('{') || key === '********') return null
    const catalog = item.models ?? {}
    if (!isObject(catalog)) return null
    const models = Object.entries(catalog).map(([id, model]) => ({
      id, name: isObject(model) && typeof model.name === 'string' ? model.name : id
    }))
    return { name, base, key, voice: '', clear_key: false, models }
  }

  async function importFile(file: File) {
    let items: Record<string, unknown>
    try {
      const json: unknown = JSON.parse(await file.text())
      if (!isObject(json)) throw new Error()
      const providers = 'provider' in json ? json.provider : json
      if (!isObject(providers)) throw new Error()
      items = providers
    } catch { throw new Error('ساختار فایل JSON معتبر نیست') }
    const known = new Set(profiles.map(p => JSON.stringify([p.name, p.base])))
    const skipped: string[] = []
    let count = 0
    for (const [id, item] of Object.entries(items)) {
      const draft = importedWriter(id, item)
      if (!draft || known.has(JSON.stringify([draft.name, draft.base]))) {
        skipped.push(id)
        continue
      }
      try {
        const saved = await saveProfile('llm', '', draft)
        known.add(JSON.stringify([saved.name, saved.base]))
        count++
      } catch { skipped.push(id) }
    }
    await refresh(`${count} سرویس ثبت شد.${skipped.length ? ' ثبت نشد یا تکراری بود: ' + skipped.join('، ') : ''}`)
  }
</script>

<dialog bind:this={panel} aria-labelledby="pm-title" onclose={onClose} class="mono" dir="rtl">
  <header>
    <div class="bar">
      <h2 id="pm-title">مدیریت سرویس‌های {speech ? 'صدا' : 'نویسنده'}</h2>
      <button onclick={() => panel.close()}><Icon name="close" /> بستن</button>
    </div>
    {#if error}
      <p role="alert">{error}</p>
      <button disabled={busy} onclick={() => run(() => pendingRefresh ? refresh(pendingRefresh) : start())}>تازه‌سازی</button>
    {/if}
    <p role="status">{busy ? 'در حال انجام…' : message}</p>
  </header>
  <div class="body" inert={!!pendingRefresh}>
    <p>سرویس ابری متن را دریافت می‌کند و ممکن است هزینه داشته باشد. کلیدها در پایگاه دادهٔ همین سرور ذخیره می‌شوند.</p>
    <button disabled={busy} onclick={() => prepare('', '')}>افزودن سرویس سفارشی</button>
    {#if speech}
      <div class="adapters">
        <h3>کلید، مدل و گویندهٔ موتورهای آماده</h3>
        <p>کلید خالی یعنی حفظ کلید فعلی. مدل و صدای خالی از سرور خوانده می‌شوند. شناسهٔ گوینده، پیش‌فرض ساخت قسمت است. محدودیت مدل‌های مجاز سرور همچنان برقرار است.</p>
        <p>غیرفعال‌سازی برای قسمت و متن و کتاب است. حذف، تنظیمات پنل را هم پاک می‌کند. برای افزودن دوباره «بازگرداندن موتور» را بزنید.</p>
        {#each Object.entries(builtin) as [id, entry] (id)}
          {@const engine = engines.find(e => e.id === id)}
          <section data-engine={id} tabindex="-1" aria-label={voiceNames[id] ?? id}>
            <strong>{voiceNames[id] ?? id} · {entry.has_key ? 'کلید پنل' : 'تنظیمات سرور'} · {entry.disabled ? 'غیرفعال' : engine ? engine.installed ? 'آماده برای انتخاب' : 'نیاز به تنظیم' : 'وضعیت نامشخص'}</strong>
            {#if !entry.disabled}
            <label>کلید {id}<input dir="ltr" type="password" autocomplete="new-password" bind:value={secrets[id]} /></label>
            {#if id !== 'voxtral'}
              <label>مدل {id}<input class="model" dir="ltr" bind:value={entry.model} placeholder={entry.server_model || 'اختیاری'} /></label>
              <label>شناسهٔ گویندهٔ {id}<input class="voice" dir="ltr" bind:value={entry.voice} placeholder={entry.server_voice || 'اختیاری'} /></label>
            {/if}
            <div class="actions">
              <button disabled={busy} onclick={() => run(() => updateEngine(id, 'save'))}>ذخیره</button>
              {#if entry.has_key}
                <button disabled={busy} onclick={() => run(() => updateEngine(id, 'clear'))}>حذف کلید</button>
              {/if}
              {#if entry.has_key || entry.model || entry.voice}
                <button disabled={busy} onclick={() => run(async () => {
                  if (!confirm(`همهٔ تنظیمات پنل ${id} پاک شود؟`)) return
                  await deleteTtsKey(id); secrets[id] = ''; await refresh('تنظیمات سرور بازگردانده شد')
                })}>بازنشانی</button>
              {/if}
            </div>
            {/if}
            <div class="actions">
              <button disabled={busy} onclick={() => run(() => updateEngine(id, entry.disabled ? 'enable' : 'disable'))}>{entry.disabled ? 'بازگرداندن موتور' : 'غیرفعال کردن'}</button>
              {#if !entry.disabled || entry.has_key || entry.model || entry.voice}
                <button disabled={busy} onclick={() => run(() => updateEngine(id, 'remove'))}>حذف تنظیمات و موتور</button>
              {/if}
            </div>
          </section>
        {/each}
      </div>
      <p>صدای سفارشی برای ساخت قسمت: یک گوینده، مسیر <bdi>/audio/speech</bdi> و خروجی WAV تک‌کانالهٔ ۱۶ بیتی.</p>
    {:else}
      <section aria-label="نویسندگان آماده">
        <strong>نویسندگان آماده برای افزودن</strong>
        <p>برای شروع، سرویس را بزنید، کلید را وارد و ذخیره کنید. سپس «دریافت مدل‌ها» را بزنید. این الگوها کلید ندارند و آزمایش نشده‌اند.</p>
        <div class="actions" data-templates>
          {#each templates as [label, url]}
            <button dir="ltr" disabled={busy} onclick={() => prepare(label, url)}>{label}</button>
          {/each}
        </div>
      </section>
      <details>
        <summary>ورود سرویس‌ها از فایل JSON</summary>
        <p>فایل OpenCode با بخش provider و نشانی baseURL. ورود فایل، سرویس‌ها را فعال یا آزمایش نمی‌کند.</p>
        <input aria-label="فایل سرویس‌ها" type="file" accept=".json" disabled={busy} onchange={e => {
          const f = e.currentTarget.files?.[0]; e.currentTarget.value = ''; if (f) void run(() => importFile(f))
        }} />
      </details>
    {/if}
    {#each profiles as p (p.id)}
      <section class:active={active === p.id} data-profile={p.id} tabindex="-1" aria-label={p.name}>
        <strong>{p.name} {active === p.id ? '· فعال' : ''}</strong>
        <bdi dir="ltr">{p.base}</bdi>
        <p>{p.has_key ? 'دارای کلید' : 'بدون کلید'} {speech ? `· ${p.voice}` : ''}</p>
        {#if p.models.length}
          <label>مدل
            <select dir="ltr" bind:value={picks[p.id]}>
              {#each p.models as m (m.id)}<option value={m.id}>{m.name}{m.id !== m.name ? ` (${m.id})` : ''}</option>{/each}
            </select>
          </label>
        {/if}
        <div class="actions">
          <button class="primary" disabled={busy || !picks[p.id]} onclick={() => run(async () => {
            await selectProfile(kind, p.id, picks[p.id] ?? ''); await refresh(`${p.name} فعال شد`)
          })}>انتخاب</button>
          {#if !speech}
            <button disabled={busy} onclick={() => run(() => probe(p))}>دریافت مدل‌ها</button>
            <button disabled={busy || !picks[p.id]} onclick={() => run(() => trial(p))}>آزمایش تولید متن</button>
          {/if}
          <button disabled={busy} onclick={() => edit(p)}>ویرایش</button>
          <button disabled={busy} onclick={() => run(async () => {
            if (!confirm(`سرویس ${p.name} حذف شود؟`)) return
            await deleteProfile(kind, p.id); if (editing === p.id) edit(); await refresh('سرویس حذف شد')
          })}><Icon name="trash" /> حذف</button>
        </div>
      </section>
    {/each}
    <form onsubmit={e => { e.preventDefault(); void run(save) }}>
      <h3>{editing ? 'ویرایش سرویس' : 'افزودن سرویس سازگار با OpenAI'}</h3>
      <label>نام سرویس<input id="pm-name" required maxlength="60" bind:this={nameField} bind:value={name} /></label>
      <label>نشانی پایه<input id="pm-base" type="url" required dir="ltr" placeholder="https://api.example.com/v1" bind:value={base} /></label>
      {#if !speech}<p>برای سرویس Responses، نشانی را با <bdi>/responses</bdi> تمام کنید. Anthropic فقط برای ساخت قسمت است.</p>{/if}
      <label>کلید دسترسی<input id="pm-key" type="password" autocomplete="new-password" dir="ltr" disabled={clear} bind:value={key} /></label>
      {#if editing}
        <p>کلید خالی یعنی حفظ کلید قبلی. با تغییر نشانی، کلید را عوض یا حذف کنید.</p>
        <label class="actions"><input type="checkbox" bind:checked={clear} />حذف کلید قبلی</label>
      {/if}
      {#if speech}<label>شناسهٔ صدا<input id="pm-voice" dir="ltr" required bind:value={voice} /></label>{/if}
      <label>مدل‌ها، هر خط یک شناسه
        <textarea id="pm-models" dir="ltr" rows="3" required={speech} placeholder="model-id | نام نمایشی" bind:value={models}></textarea>
      </label>
      <p>برای افزودن یا حذف مدل، خط آن را اضافه یا پاک و سپس ذخیره کنید. برای کلید دوم، سرویس دیگری با نام متفاوت بسازید.</p>
      {#if !speech}<p>اگر شناسه ندارید، پس از ذخیره «دریافت مدل‌ها» را بزنید.</p>{/if}
      <div class="actions">
        <button class="primary" type="submit" disabled={busy}>ذخیره</button>
        {#if editing}<button type="button" onclick={() => edit()}>انصراف</button>{/if}
      </div>
    </form>
  </div>
</dialog>

<style>
  dialog { background: var(--paper); color: var(--ink); border: 1px solid var(--line); border-radius: var(--radius); padding: 0; margin: auto; width: min(540px, 95vw); max-height: 92dvh; overflow-wrap: anywhere; overscroll-behavior: contain }
  dialog::backdrop { background: rgb(0 0 0 / 45%) }
  header { position: sticky; top: 0; background: var(--paper); padding: var(--space-3); border-bottom: 1px solid var(--line); z-index: 1 }
  .bar, .actions { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-2) }
  .bar { justify-content: space-between }
  .body, section, form, label { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--space-2) }
  .body, section, form { padding: var(--space-3) }
  .body { gap: var(--space-3) }
  section, form { border: 1px solid var(--line); border-radius: var(--radius) }
  .adapters section, .adapters p, details p { margin-block: var(--space-2) }
  section:focus { outline: 2px solid var(--green); outline-offset: 2px }
  section, input { scroll-margin-top: 6rem }
  h2, h3, p { margin: 0; font-size: var(--ui-size); line-height: 1.7 }
  p { color: var(--ink-soft) }
  [role=alert] { color: var(--danger) }
  input:not([type=checkbox]), select, textarea, button { min-width: 0; max-width: 100%; min-height: 40px; font: inherit; background: var(--paper); color: var(--ink); border: 1px solid var(--line); border-radius: var(--radius-sm); padding: var(--space-2) }
  button, summary { cursor: pointer }
  button:disabled { opacity: .6; cursor: default }
  .primary, .active { background: color-mix(in srgb, var(--green) 12%, var(--paper)); border-color: var(--green) }
</style>
