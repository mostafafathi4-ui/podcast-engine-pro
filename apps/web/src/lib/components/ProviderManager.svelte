<script lang="ts">
  import { onMount, tick } from 'svelte'
  import Icon from './Icon.svelte'
  import {
    fetchProfiles, saveProfile, deleteProfile, selectProfile, probeLlmProfile,
    fetchTtsKeys, deleteTtsKey, setTtsKey, type ProfileKind, type ManagedProfile,
    type Builtins, type ManagedModel, type ProfileDraft
  } from '../api'

  let { kind, active, engines, onClose, onChanged }: {
    engines: { id: string; installed: boolean }[]
    kind: ProfileKind; active?: string; onClose: () => void; onChanged: () => void
  } = $props()
  const speech = $derived(kind === 'tts')
  let panel: HTMLDialogElement
  let nameField: HTMLInputElement
  let profiles = $state<ManagedProfile[]>([])
  let builtin = $state<Builtins>({})
  let secrets = $state<Record<string, string>>({})
  let picks = $state<Record<string, string>>({})
  let busy = $state(false)
  let error = $state('')
  let message = $state('')
  let editing = $state('')
  let name = $state('')
  let base = $state('')
  let voice = $state('')
  let key = $state('')
  let clear = $state(false)
  let models = $state('')

  async function load() {
    profiles = await fetchProfiles(kind)
    for (const p of profiles) picks[p.id] = p.selected || p.models[0]?.id || ''
    if (speech) builtin = await fetchTtsKeys()
  }

  async function run(action: () => Promise<void>) {
    if (busy) return
    busy = true
    error = message = ''
    try { await action() }
    catch (e) { error = e instanceof Error ? e.message : 'عملیات انجام نشد' }
    finally { busy = false }
  }

  onMount(() => {
    panel.showModal()
    void run(load)
    return () => panel.close()
  })

  async function refresh(text: string) {
    onChanged()
    await load()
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
    if (p) void tick().then(() => nameField.focus())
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
  }

  async function probe(p: ManagedProfile) {
    const result = await probeLlmProfile(p.id)
    if (result.status !== 'ok') throw new Error(result.error || 'فهرست مدل‌ها دریافت نشد')
    const list = result.models ?? []
    if (list.length) {
      const merged = new Map([...p.models, ...list].map(m => [m.id, m]))
      await saveProfile(kind, p.id, { name: p.name, base: p.base, key: '', clear_key: false, voice: '', models: [...merged.values()] })
      await load()
    }
    message = `${list.length} مدل در فهرست سرویس؛ تولید متن آزمایش نشده است.`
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
    {#if error}<p role="alert">{error}</p><button disabled={busy} onclick={() => run(load)}>تازه‌سازی</button>{/if}
    <p role="status">{busy ? 'در حال انجام…' : message}</p>
  </header>
  <div class="body">
    <p>سرویس ابری متن را دریافت می‌کند و ممکن است هزینه داشته باشد. کلیدها در پایگاه دادهٔ همین سرور ذخیره می‌شوند.</p>
    {#if speech}
      <details>
        <summary>کلید و مدل موتورهای آماده</summary>
        <p>حذف کلید پنل، تنظیمات فایل سرور را برمی‌گرداند. بعضی موتورها به مدل مجاز و صدای پیکربندی‌شده هم نیاز دارند.</p>
        {#each Object.entries(builtin) as [id, entry] (id)}
          {@const engine = engines.find(e => e.id === id)}
          <section data-engine={id}>
            <strong>{id} · {entry.has_key ? 'کلید پنل' : 'تنظیمات سرور'} · {engine ? engine.installed ? 'آماده برای انتخاب' : 'نیاز به تنظیم' : 'وضعیت نامشخص'}</strong>
            <label>کلید {id}<input dir="ltr" type="password" autocomplete="new-password" bind:value={secrets[id]} /></label>
            {#if id !== 'voxtral'}<label>مدل {id}<input dir="ltr" bind:value={entry.model} placeholder="اختیاری" /></label>{/if}
            <div class="actions">
              <button disabled={busy} onclick={() => run(async () => {
                await setTtsKey(id, secrets[id] ?? '', entry.model); secrets[id] = ''; await refresh('تنظیمات صدا ذخیره شد')
              })}>ذخیره</button>
              {#if entry.has_key}
                <button disabled={busy} onclick={() => run(async () => {
                  if (!confirm(`کلید پنل ${id} حذف شود؟`)) return
                  await deleteTtsKey(id); secrets[id] = ''; await refresh('کلید پنل حذف شد')
                })}>حذف کلید</button>
              {/if}
            </div>
          </section>
        {/each}
      </details>
      <p>صدای سفارشی برای ساخت قسمت: یک گوینده، مسیر <bdi>/audio/speech</bdi> و خروجی WAV تک‌کانالهٔ ۱۶ بیتی.</p>
    {:else}
      <details>
        <summary>ورود سرویس‌ها از فایل JSON</summary>
        <p>فایل OpenCode با بخش provider و نشانی baseURL. ورود فایل، سرویس‌ها را فعال یا آزمایش نمی‌کند.</p>
        <input aria-label="فایل سرویس‌ها" type="file" accept=".json" disabled={busy} onchange={e => {
          const f = e.currentTarget.files?.[0]; e.currentTarget.value = ''; if (f) void run(() => importFile(f))
        }} />
      </details>
    {/if}
    {#each profiles as p (p.id)}
      <section class:active={active === p.id} data-profile={p.id}>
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
          {#if !speech}<button disabled={busy} onclick={() => run(() => probe(p))}>دریافت مدل‌ها</button>{/if}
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
      <label>کلید دسترسی<input id="pm-key" type="password" autocomplete="new-password" dir="ltr" disabled={clear} bind:value={key} /></label>
      {#if editing}
        <p>کلید خالی یعنی حفظ کلید قبلی. با تغییر نشانی، کلید را عوض یا حذف کنید.</p>
        <label class="actions"><input type="checkbox" bind:checked={clear} />حذف کلید قبلی</label>
      {/if}
      {#if speech}<label>شناسهٔ صدا<input id="pm-voice" dir="ltr" required bind:value={voice} /></label>{/if}
      <label>مدل‌ها، هر خط یک شناسه
        <textarea id="pm-models" dir="ltr" rows="3" required={speech} placeholder="model-id | نام نمایشی" bind:value={models}></textarea>
      </label>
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
  details section, details p { margin-block: var(--space-2) }
  h2, h3, p { margin: 0; font-size: var(--ui-size); line-height: 1.7 }
  p { color: var(--ink-soft) }
  [role=alert] { color: var(--danger) }
  input:not([type=checkbox]), select, textarea, button { min-width: 0; max-width: 100%; min-height: 40px; font: inherit; background: var(--paper); color: var(--ink); border: 1px solid var(--line); border-radius: var(--radius-sm); padding: var(--space-2) }
  button, summary { cursor: pointer }
  button:disabled { opacity: .6; cursor: default }
  .primary, .active { background: color-mix(in srgb, var(--green) 12%, var(--paper)); border-color: var(--green) }
</style>
