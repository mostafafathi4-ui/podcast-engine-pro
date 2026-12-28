<script lang="ts">
  import Icon from './Icon.svelte'
  import DictationButton from './DictationButton.svelte'
  import {
    contentArtifactUrl,
    contentAudioUrl,
    createContentRun,
    getContentRun,
    listContentProfiles,
    listContentRuns,
    resumeContentRun,
    type ContentAudio,
    type ContentCoverage,
    type ContentProfile,
    type ContentRun,
    type ContentRunSummary
  } from '../api'

  let { onback }: { onback: () => void } = $props()

  // stage order of the workflow; unknown stages go after these
  const STAGE_ORDER = ['input', 'analyze', 'inventory', 'charter', 'plan', 'script', 'audit', 'audio', 'package']
  const ARTIFACTS = [
    'inventory',
    'episode-plans',
    'global-plan',
    'episode-profile',
    'speaker-profiles',
    'book-charter',
    'book-decisions',
    'series-memory',
    'script'
  ]
  const STAGE_LABELS_FA: Record<string, string> = {
    input: 'ورودی',
    analyze: 'تحلیل',
    inventory: 'سیاهه',
    charter: 'منشور',
    plan: 'برنامه',
    script: 'سناریو',
    audit: 'بازبینی',
    audio: 'صدا',
    package: 'بسته'
  }
  const STATUS_LABELS_FA: Record<string, string> = {
    pending: 'در انتظار',
    running: 'در حال اجرا',
    done: 'انجام‌شده',
    failed: 'ناموفق',
    queued: 'در صف',
    cancelled: 'لغوشده',
    script_ready: 'سناریو آماده',
    unknown: 'نامشخص'
  }
  const PROFILE_LABELS_FA: Record<string, string> = {
    explainer: 'توضیحی',
    brief: 'کوتاه',
    deep_dive: 'عمیق',
    book_series: 'سری کتاب',
    dialog: 'دو گوینده'
  }
  const ARTIFACT_LABELS_FA: Record<string, string> = {
    inventory: 'سیاهه',
    'episode-plans': 'برنامه اپیزودها',
    'global-plan': 'برنامه کلی',
    'episode-profile': 'پروفایل اپیزود',
    'speaker-profiles': 'پروفایل گویندگان',
    'book-charter': 'منشور کتاب',
    'book-decisions': 'تصمیم‌های کتاب',
    'series-memory': 'حافظه سری',
    script: 'سناریو',
    report: 'گزارش'
  }

  let runs = $state<ContentRunSummary[]>([])
  let selected = $state<ContentRun | null>(null)
  let profiles = $state<ContentProfile[]>([])
  let profileError = $state('')
  let profilesLoading = $state(true)
  let mode = $state<'full' | 'book'>('full')
  let profile = $state('')
  let markdown = $state('')
  let sourceField: HTMLTextAreaElement
  let dictationRange = { start: 0, end: 0 }
  let dictationSource = ''
  let sourcePath = $state('')
  let busy = $state(false)
  let loading = $state(true)
  let error = $state('')
  let listError = $state(false)
  let listRequest = 0
  let selectionRequest = 0
  let opening = $state(false)
  let detailError = $state(false)

  function isActive(run: ContentRunSummary) {
    return run.status === 'running' || run.status === 'queued'
  }

  const active = $derived(selected !== null && isActive(selected))
  const tracking = $derived(active || runs.some(isActive))

  async function refreshRuns() {
    const request = ++listRequest
    try {
      const latest = await listContentRuns()
      if (request !== listRequest) return
      runs = latest
      listError = false
    } catch {
      if (request === listRequest) listError = true
    } finally {
      if (request === listRequest) loading = false
    }
  }

  async function refreshProfiles() {
    profilesLoading = true
    profileError = ''
    try {
      profiles = await listContentProfiles()
    } catch (err) {
      profileError = err instanceof Error ? err.message : 'خواندن پروفایل‌ها ناموفق بود'
    } finally {
      profilesLoading = false
    }
  }

  async function openRun(id: string, background = false) {
    const request = ++selectionRequest
    if (!background) opening = true
    try {
      const run = await getContentRun(id)
      if (request !== selectionRequest) return
      selected = run
      detailError = false
      if (!background) error = ''
    } catch (err) {
      if (request === selectionRequest && background) detailError = true
      if (request === selectionRequest && !background) error = err instanceof Error ? err.message : 'خواندن این اجرا ناموفق بود'
    } finally {
      if (request === selectionRequest) opening = false
    }
  }

  async function start() {
    if (busy) return
    const text = markdown.trim()
    const path = sourcePath.trim()
    if (text && path) {
      error = 'فقط یک منبع انتخاب کنید. متن یا مسیر فایل را پاک کنید.'
      return
    }
    if (!text && !path) {
      error = 'متن مارک‌داون را بچسبانید یا نام یک فایل در پوشه ورودی را بنویسید'
      return
    }
    busy = true
    error = ''
    try {
      const created = await createContentRun({
        mode,
        ...(profile ? { profile } : {}),
        ...(text ? { markdown: text } : { source_path: path })
      })
      await refreshRuns()
      await openRun(created.run_id)
    } catch (err) {
      error = err instanceof Error ? err.message : 'شروع اجرا ناموفق بود'
    } finally {
      busy = false
    }
  }

  async function resume() {
    if (!selected || busy || opening || active || detailError || selected.writer_unresolved) return
    busy = true
    error = ''
    const id = selected.id
    try {
      await resumeContentRun(id)
      await openRun(id)
      await refreshRuns()
    } catch (err) {
      error = err instanceof Error ? err.message : 'ادامه اجرا ناموفق بود'
    } finally {
      busy = false
    }
  }

  $effect(() => {
    void refreshRuns()
    void refreshProfiles()
    return () => {
      selectionRequest += 1
      listRequest += 1
    }
  })

  $effect(() => {
    if (!tracking) return
    let stopped = false
    async function poll() {
      const detail = selected && !opening && !busy ? openRun(selected.id, true) : undefined
      await Promise.all([refreshRuns(), detail])
      if (!stopped) timer = setTimeout(poll, 3000)
    }
    let timer = setTimeout(poll, 3000)
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  })

  function stageRows(run: ContentRun): { name: string; status: string; detail: string }[] {
    const known = STAGE_ORDER.filter((name) => run.stages[name])
    const rest = Object.keys(run.stages).filter((name) => !STAGE_ORDER.includes(name))
    return [...known, ...rest].map((name) => ({
      name,
      status: run.stages[name]?.status ?? 'pending',
      detail: run.stages[name]?.detail ?? ''
    }))
  }

  function coverageRows(run: ContentRun): ContentCoverage[] {
    return run.manifest.coverage ?? []
  }

  function audioRows(run: ContentRun): ContentAudio[] {
    return run.status === 'done' ? run.manifest.audio ?? [] : []
  }

  function clockLabel(seconds?: number): string {
    if (!seconds || seconds <= 0) return ''
    const total = Math.round(seconds)
    return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`
  }

  function statusLabel(status?: string): string {
    if (!status) return 'نامشخص'
    return STATUS_LABELS_FA[status] ?? status
  }

  function modeLabel(mode: string): string {
    return mode === 'full' ? 'کامل' : mode === 'book' ? 'کتاب' : mode
  }

  function stageLabel(name: string): string {
    if (name.startsWith('script:')) return `سناریو ${name.slice('script:'.length)}`
    return STAGE_LABELS_FA[name] ?? name
  }

  function profileLabel(item: { profile_id?: string; label: string }): string {
    if (item.profile_id && PROFILE_LABELS_FA[item.profile_id]) return PROFILE_LABELS_FA[item.profile_id]!
    return item.label.toLowerCase()
  }

  function speakerModeLabel(mode: string): string {
    return mode === 'dialog' ? 'گفتگو' : mode === 'single' ? 'تک‌گوینده' : mode
  }

  function artifactLabel(key: string): string {
    return ARTIFACT_LABELS_FA[key] ?? key
  }

  function artifactKeys(run: ContentRun): string[] {
    return ARTIFACTS.filter((key) => {
      if (['book-charter', 'book-decisions', 'series-memory'].includes(key) && run.mode !== 'book') return false
      const stage = key === 'script' || key === 'series-memory' ? 'script'
        : key.startsWith('book-') ? 'charter'
        : ['episode-plans', 'global-plan'].includes(key) ? 'plan'
        : ['episode-profile', 'speaker-profiles'].includes(key) ? 'input' : key
      return run.stages[stage]?.status === 'done'
    })
  }

  function modeKeydown(event: KeyboardEvent) {
    if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End'].includes(event.key)) return
    event.preventDefault()
    mode = event.key === 'Home' ? 'full' : event.key === 'End' ? 'book' : mode === 'full' ? 'book' : 'full'
    const group = (event.currentTarget as HTMLButtonElement).parentElement
    group?.querySelectorAll<HTMLButtonElement>('button')[mode === 'full' ? 0 : 1]?.focus()
  }
</script>

<div class="content-layout" dir="rtl" lang="fa">
  <section class="card" aria-labelledby="new-run-h">
    <h2 id="new-run-h" class="mono card-h"><Icon name="brain" size={18} /> اجرای محتوای جدید</h2>

    <div class="mode-row">
      <div class="seg" role="radiogroup" aria-label="حالت محتوا">
        <button type="button" role="radio" aria-checked={mode === 'full'} tabindex={mode === 'full' ? 0 : -1} class:sel={mode === 'full'} onkeydown={modeKeydown} onclick={() => (mode = 'full')}>
          محتوای کامل
        </button>
        <button type="button" role="radio" aria-checked={mode === 'book'} tabindex={mode === 'book' ? 0 : -1} class:sel={mode === 'book'} onkeydown={modeKeydown} onclick={() => (mode = 'book')}>
          اقتباس کتاب
        </button>
      </div>
      <p class="mono hint">
        {mode === 'full'
          ? 'همه نکات مهم را نگه می‌دارد. منبع طولانی به اپیزودهای بیشتری تقسیم می‌شود، نه خلاصه‌ای کوتاه‌تر.'
          : 'بخش‌ها را انتخاب و ادغام می‌کند و دلیل هر حذف را ثبت می‌کند.'}
      </p>
    </div>

    <label class="field">
      <span class="mono field-label">پروفایل اپیزود</span>
      <select class="mono" bind:value={profile} disabled={profilesLoading}>
        <option value="">پروفایل: پیش‌فرض حالت</option>
        {#each profiles as item (item.profile_id)}
          <option value={item.profile_id}>
            {profileLabel(item)} · {item.target_minutes} دقیقه · {speakerModeLabel(item.speaker_mode)}
          </option>
        {/each}
      </select>
    </label>

    {#if profileError}
      <p class="mono err" role="alert">بارگذاری پروفایل‌های اپیزود ناموفق بود: {profileError}</p>
      <button type="button" class="quiet mono" onclick={() => void refreshProfiles()} disabled={profilesLoading}>تلاش دوباره برای پروفایل‌ها</button>
    {/if}

    <label class="field">
      <span class="mono field-label">منبع مارک‌داون</span>
      <textarea class="mono" dir={markdown.trim() ? 'auto' : 'rtl'} rows="9" bind:this={sourceField} bind:value={markdown} placeholder="# فصل اول&#10;&#10;متن منبع را اینجا بچسبانید"></textarea>
    </label>

    <DictationButton onstart={() => {
      dictationRange = { start: sourceField.selectionStart, end: sourceField.selectionEnd }
      dictationSource = markdown
    }} ontext={text => {
      if (markdown === dictationSource) {
        markdown = markdown.slice(0, dictationRange.start) + text + markdown.slice(dictationRange.end)
      } else {
        markdown += (markdown ? '\n\n' : '') + text
      }
    }} />

    <label class="field">
      <span class="mono field-label">یا یک فایل در پوشه ورودی</span>
      <input class="mono path-input" type="text" dir="ltr" bind:value={sourcePath} placeholder="sample-podcast-source.md" />
    </label>

    <div class="actions">
      <button type="button" class="primary mono" onclick={start} disabled={busy}>
        {busy ? 'در حال شروع...' : 'شروع اجرا'}
      </button>
      <button type="button" class="quiet mono" onclick={onback}>بازگشت</button>
    </div>

    {#if error}
      <p class="mono err" role="alert">{error}</p>
    {/if}
  </section>

  <section class="card" aria-labelledby="runs-h">
    <h2 id="runs-h" class="mono card-h"><Icon name="history" size={18} /> اجراها</h2>
    {#if listError}
      <p class="mono err" role="alert">به‌روزرسانی اجراها ناموفق بود.</p>
      <button type="button" class="quiet mono" onclick={() => void refreshRuns()}>تلاش دوباره برای اجراها</button>
    {:else if tracking}
      <p class="mono hint" role="status">وضعیت اجراها خودکار به‌روز می‌شود.</p>
    {/if}
    {#if loading}
      <p class="mono hint">// در حال خواندن اجراها...</p>
    {:else if runs.length === 0 && !listError}
      <p class="mono hint">// هنوز اجرایی ثبت نشده.</p>
    {:else}
      <ul class="runs">
        {#each runs as run (run.id)}
          <li>
            <button
              type="button"
              class="run-row mono"
              class:sel={selected?.id === run.id}
              onclick={() => void openRun(run.id)}
            >
              <span class="run-id" dir="ltr">{run.id}</span>
              <span class="run-meta">{modeLabel(run.mode)} · {statusLabel(run.status)}{run.current_stage ? ` · ${stageLabel(run.current_stage)}` : ''}</span>
            </button>
          </li>
        {/each}
      </ul>
    {/if}
  </section>

  {#if selected}
    {@const stages = stageRows(selected)}
    {@const coverage = coverageRows(selected)}
    {@const audio = audioRows(selected)}
    <section class="card" aria-labelledby="run-h">
      <div class="run-head">
        <h2 id="run-h" class="mono card-h"><Icon name="sliders" size={18} /> <span dir="ltr">{selected.id}</span></h2>
        <span class="mono badge">{modeLabel(selected.mode)}</span>
        <span class="mono badge status">{statusLabel(selected.status)}</span>
      </div>

      {#if detailError}
        <p class="mono err" role="alert">به‌روزرسانی جزئیات این فایل ناموفق بود. آخرین وضعیت دریافت‌شده را می‌بینید.</p>
        <button type="button" class="quiet mono" onclick={() => selected && openRun(selected.id)} disabled={opening}>تلاش دوباره برای جزئیات</button>
      {/if}
      <div class="facts mono">
        <span>{selected.manifest.sections ?? 0} بخش</span>
        <span>{selected.manifest.chunks ?? 0} قطعه</span>
        <span>{selected.manifest.inventory_items ?? 0} مورد پوشش</span>
        <span>{selected.manifest.episodes?.length ?? 0} اپیزود</span>
        {#if selected.manifest.profile}
          <span>{profileLabel(selected.manifest.profile)} · {selected.manifest.profile.target_minutes} دقیقه</span>
        {/if}
        <span>{selected.manifest.segments ?? 0} خط سناریو</span>
        {#if selected.manifest.elapsed_s}<span>{selected.manifest.elapsed_s} ثانیه</span>{/if}
      </div>

      <table class="stages mono">
        <thead>
          <tr><th scope="col">مرحله</th><th scope="col">وضعیت</th><th scope="col">جزئیات</th></tr>
        </thead>
        <tbody>
          {#each stages as stage (stage.name)}
            <tr class:failed={stage.status === 'failed'}>
              <td>{stageLabel(stage.name)}</td>
              <td>{statusLabel(stage.status)}</td>
              <td class="detail" dir="auto">{stage.detail}</td>
            </tr>
          {/each}
        </tbody>
      </table>

      {#if selected.manifest.error}
        <p class="mono err" role="alert">خطای اجرا: <span dir="ltr">{selected.manifest.error}</span></p>
      {/if}

      {#if selected.manifest.simulated_llm}
        <p class="mono hint">نویسنده: شبیه‌سازی‌شده. این اجرا شاهد نگارش واقعی مدل نیست.</p>
      {/if}

      {#if selected.manifest.audio_status === 'skipped'}
        <p class="mono hint" dir="auto">{selected.manifest.audio_reason ?? 'صدا رد شد'}</p>
      {/if}

      {#if coverage.length > 0}
        <h3 class="mono sub-h">پوشش</h3>
        <ul class="coverage mono">
          {#each coverage as row, index (row.episode_id ?? index)}
            <li>
              <span>{row.episode_id ?? `اپیزود ${index + 1}`}</span>
              <span>{row.total_required ?? 0} الزامی · {row.missed ?? 0} جامانده</span>
            </li>
          {/each}
        </ul>
      {/if}

      {#if selected.manifest.omissions && selected.manifest.omissions.length > 0}
        <h3 class="mono sub-h">حذف‌های ثبت‌شده</h3>
        <ul class="cuts mono">
          {#each selected.manifest.omissions as line, index (index)}
            <li>{line}</li>
          {/each}
        </ul>
      {/if}

      {#if audio.length > 0}
        <h3 class="mono sub-h">صدا</h3>
        <ul class="audio-list">
          {#each audio as entry (entry.episode_id)}
            <li class="audio-row">
              <div class="audio-meta mono">
                <span>{entry.episode_id}</span>
                <span>
                  {entry.script_lines ?? 0} خط
                  {#if entry.qa?.duration_s}· {clockLabel(entry.qa.duration_s)}{/if}
                  {#if entry.qa?.mean_volume_db != null}· {entry.qa.mean_volume_db.toFixed(1)} dBFS{/if}
                </span>
              </div>
               <audio aria-label={`صدای ${entry.episode_id}`} controls preload="none" src={contentAudioUrl(selected.id, entry.episode_id)}></audio>
            </li>
          {/each}
        </ul>
      {/if}

      <h3 class="mono sub-h">خروجی‌ها</h3>
      <div class="links">
        {#if selected.stages.package?.status === 'done'}
          <a class="link mono" href={contentArtifactUrl(selected.id, 'report')} target="_blank" rel="noopener">گزارش</a>
        {/if}
        {#each artifactKeys(selected) as key (key)}
          <a class="link mono" href={contentArtifactUrl(selected.id, key)} target="_blank" rel="noopener">{artifactLabel(key)}</a>
        {/each}
      </div>

      {#if !active && selected.writer_unresolved}
        <p class="mono err" role="alert">نتیجهٔ درخواست نویسنده مشخص نیست. برای جلوگیری از ارسال تکراری، ادامهٔ اجرا تا بررسی نتیجه غیرفعال است.</p>
      {/if}
      <div class="actions">
        <button type="button" class="primary mono" onclick={resume} disabled={busy || active || opening || detailError || selected.writer_unresolved}>
          {busy ? 'در حال ادامه...' : 'ادامه اجرا'}
        </button>
      </div>
    </section>
  {/if}
</div>

<style>
  .content-layout {
    max-width: var(--content-max-width);
    margin: 0 auto;
    padding: var(--space-4) var(--space-4) var(--space-6);
    display: grid;
    gap: var(--space-4);
  }

  .card {
    display: grid;
    gap: var(--space-3);
    border: 1px solid var(--line);
    border-radius: var(--radius);
    padding: var(--space-4);
    background: color-mix(in srgb, var(--ink) 2%, var(--paper));
  }

  .card-h {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    margin: 0;
    font-size: 1rem;
    letter-spacing: 0;
  }

  .mode-row {
    display: grid;
    gap: var(--space-2);
  }

  .hint {
    margin: 0;
    color: var(--ink-soft);
    font-size: var(--ui-size);
    line-height: 1.5;
  }

  .seg {
    display: inline-flex;
    gap: 2px;
    align-items: center;
    background: color-mix(in srgb, var(--ink) 4%, var(--paper));
    border: 1px solid color-mix(in srgb, var(--ink) 14%, var(--line));
    border-radius: var(--radius);
    padding: 2px;
    width: fit-content;
  }

  .seg button {
    background: transparent;
    border: 1px solid transparent;
    border-radius: calc(var(--radius) - 1px);
    color: var(--ink-soft);
    font-family: var(--font-mono);
    font-size: var(--ui-size);
    min-height: 44px;
    padding: 3px var(--space-3);
    cursor: pointer;
  }

  .seg button:hover:not(.sel) {
    color: var(--ink);
    background: color-mix(in srgb, var(--ink) 8%, var(--paper));
  }

  .seg button.sel {
    background: color-mix(in srgb, var(--green) 12%, var(--paper));
    color: var(--ink);
    border-color: var(--green);
    font-weight: 600;
  }

  .field {
    display: grid;
    gap: var(--space-1);
  }

  .field-label {
    font-size: var(--ui-size);
    color: var(--ink-soft);
    letter-spacing: 0;
  }

  textarea,
  input {
    width: 100%;
    box-sizing: border-box;
    font-family: var(--font-mono);
    font-size: var(--ui-size);
    color: var(--ink);
    background: color-mix(in srgb, var(--ink) 3%, var(--paper));
    border: 1px solid color-mix(in srgb, var(--ink) 16%, var(--line));
    border-radius: var(--radius);
    padding: 8px 12px;
    min-height: 44px;
  }

  select {
    width: 100%;
    box-sizing: border-box;
    font-family: var(--font-mono);
    font-size: var(--ui-size);
    color: var(--ink);
    background-color: color-mix(in srgb, var(--ink) 3%, var(--paper));
    border: 1px solid color-mix(in srgb, var(--ink) 16%, var(--line));
    border-radius: var(--radius);
    padding: 8px 12px;
    padding-inline-end: 34px;
    min-height: 44px;
  }

  .path-input {
    text-align: start;
  }

  textarea {
    resize: vertical;
    line-height: 1.55;
  }

  textarea:focus-visible,
  select:focus-visible,
  input:focus-visible {
    outline: 2px solid var(--green);
    outline-offset: 2px;
    border-color: var(--green);
  }

  .actions {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    flex-wrap: wrap;
  }

  .primary,
  .quiet {
    font-family: var(--font-mono);
    font-size: var(--ui-size);
    border-radius: var(--radius);
    padding: 6px 14px;
    cursor: pointer;
    min-height: 44px;
  }

  .primary {
    background: var(--green);
    color: var(--paper);
    border: 1px solid var(--green);
    font-weight: 600;
  }

  .primary:disabled {
    opacity: 0.5;
    cursor: default;
  }

  .quiet {
    background: transparent;
    color: var(--ink-soft);
    border: 1px solid var(--line);
  }

  .quiet:hover {
    color: var(--ink);
    border-color: var(--ink-soft);
  }

  .err {
    color: var(--danger);
    margin: 0;
    overflow-wrap: anywhere;
  }

  .runs {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    gap: var(--space-1);
  }

  .run-row {
    width: 100%;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-3);
    flex-wrap: wrap;
    text-align: start;
    background: transparent;
    border: 1px solid transparent;
    border-radius: var(--radius);
    padding: 6px 8px;
    color: var(--ink);
    cursor: pointer;
  }

  .run-row:hover,
  .run-row.sel {
    border-color: var(--green);
    background: color-mix(in srgb, var(--green) 4%, transparent);
  }

  .run-id {
    overflow-wrap: anywhere;
  }

  .run-meta {
    color: var(--ink-soft);
    font-size: var(--ui-size);
  }

  .run-head {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    flex-wrap: wrap;
  }

  .badge {
    display: inline-block;
    background: color-mix(in srgb, var(--ink) 8%, var(--paper));
    color: var(--ink);
    padding: 1px 6px;
    border-radius: var(--radius);
    font-size: var(--ui-size);
    letter-spacing: 0;
  }

  .badge.status {
    background: color-mix(in srgb, var(--green) 12%, var(--paper));
    color: var(--ink);
    border: 1px solid color-mix(in srgb, var(--green) 30%, transparent);
  }

  .facts {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-3);
    color: var(--ink-soft);
    font-size: var(--ui-size);
  }

  .stages {
    width: 100%;
    border-collapse: collapse;
    font-size: var(--ui-size);
  }

  .stages th,
  .stages td {
    text-align: start;
    padding: 4px 8px;
    border-bottom: 1px solid color-mix(in srgb, var(--line) 60%, transparent);
    vertical-align: top;
  }

  .stages th {
    color: var(--ink-soft);
    font-weight: 500;
  }

  .stages tr.failed td {
    color: var(--danger);
  }

  .stages .detail {
    color: var(--ink-soft);
    overflow-wrap: anywhere;
  }

  .sub-h {
    margin: var(--space-2) 0 0;
    font-size: var(--ui-size);
    color: var(--ink-soft);
    letter-spacing: 0;
  }

  .coverage,
  .cuts {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    gap: var(--space-1);
    color: var(--ink-soft);
    font-size: var(--ui-size);
  }

  .coverage li {
    display: flex;
    justify-content: space-between;
    gap: var(--space-3);
    flex-wrap: wrap;
  }

  .cuts li {
    overflow-wrap: anywhere;
  }

  .audio-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    gap: var(--space-2);
  }

  .audio-row {
    display: grid;
    gap: var(--space-1);
    border: 1px solid var(--line);
    border-radius: var(--radius);
    padding: var(--space-2);
  }

  .audio-meta {
    display: flex;
    justify-content: space-between;
    gap: var(--space-3);
    flex-wrap: wrap;
    color: var(--ink-soft);
    font-size: var(--ui-size);
  }

  audio {
    width: 100%;
  }

  .links {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-3);
  }

  .link {
    color: var(--green);
    font-size: var(--ui-size);
    text-decoration: none;
    border-bottom: 1px solid color-mix(in srgb, var(--green) 40%, transparent);
  }

  .link:hover {
    border-bottom-color: var(--green);
  }

  @media (max-width: 480px) {
    .content-layout {
      padding: var(--space-2) var(--space-3) var(--space-4);
    }
    .card {
      padding: var(--space-3);
    }
    .seg {
      width: 100%;
      display: grid;
      grid-template-columns: 1fr 1fr;
    }
  }
</style>
