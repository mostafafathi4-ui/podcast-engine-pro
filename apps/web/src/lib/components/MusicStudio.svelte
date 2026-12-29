<script lang="ts">
  import { onMount } from 'svelte'
  import { API_BASE, saveSetting, type Cue, type MusicPlan } from '../api'

  let { episode = false, selection = $bindable(), onSimple }: {
    episode?: boolean; selection?: MusicPlan; onSimple?: (enabled: boolean) => void
  } = $props()
  type Track = {
    id:string; title:string; role:string; genre:string; origin:string; energy:number; duration:number
    bpm?:number; mood:string; peaks?:number[]; cuts?:{start:number; end:number; power:number}[]
  }
  type Library = { tracks: Track[]; roles: Record<string,string>; themes: Record<string,string>; plan?: Partial<MusicPlan> }
  const modes = {auto:'خودکار', custom:'چیدمان من', off:'خاموش', legacy:'تیتراژ ساده'} as const
  const blank = (track = 'auto'): Cue => ({track, start:0, end:0, length:0, gain:-6, fade:.4, at:null})
  const fresh = (): MusicPlan => ({mode:'auto', theme:'auto', duck:-15, cues:{}})
  let plan = $state<MusicPlan>(fresh())
  let lib = $state<Library>({tracks:[], roles:{}, themes:{}})
  let ready = $state(false), busy = $state(false), message = $state(''), failure = $state('')
  let role = $state('intro'), search = $state(''), genre = $state(''), energy = $state(0), all = $state(false)
  let picked = $state(''), preview = $state(''), player = $state<HTMLAudioElement>()
  const cue = $derived(plan.cues[role])
  const track = $derived(lib.tracks.find(t => t.id === cue?.track))
  const matches = $derived(lib.tracks.filter(t => (all || t.role === role || t.role === 'all') &&
    (!genre || genre === t.genre) && (!energy || energy === t.energy) &&
    `${t.title} ${t.genre} ${t.mood} ${t.bpm ?? ''}`.includes(search.trim().replace(/[۰-۹]/g, c => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(c))))))
  const candidate = $derived(matches.find(t => t.id === picked) ?? matches[0])

  function stop() { player?.pause(); preview = '' }
  function listen(id: string, start=0, end=0) {
    failure = ''
    preview = `${API_BASE}/music/preview/${id}?start=${start}&end=${end}`
    if (player) {
      player.src = preview
      player.play().catch((err: Error) => {
        if (err.name !== 'AbortError') failure = 'پخش انجام نشد. بازهٔ برش، سلامت فایل و اجازهٔ پخش مرورگر را بررسی کنید.'
      })
    }
  }
  function choose(id: string) {
    stop()
    plan.cues[role] = blank(id)
    message = ''
  }
  function edit() {
    if (plan.mode !== 'custom') {
      plan.mode = 'custom'
      plan.cues.intro ??= blank()
      plan.cues.outro ??= blank()
    }
  }
  function loadPlan(value: Partial<MusicPlan>) {
    plan = {...fresh(), ...JSON.parse(JSON.stringify(value))}
    for (const [k,v] of Object.entries(plan.cues)) plan.cues[k] = {...blank(), ...v}
  }
  async function init() {
    failure = ''
    try {
      const response = await fetch(`${API_BASE}/music/library`, {cache:'no-store'})
      if (!response.ok) throw Error(`دریافت کتابخانه ناموفق بود (HTTP ${response.status}). دسترسی به سرور را بررسی کنید.`)
      lib = await response.json()
      loadPlan(selection ?? lib.plan ?? fresh())
      ready = true
    } catch(e) { failure = detail(e, 'کتابخانه یا تنظیمات دریافت نشد. اتصال به برنامه و دسترسی استودیو را بررسی کنید.') }
  }
  onMount(() => { void init(); return stop })
  $effect(() => { onSimple?.(ready && plan.mode === 'legacy') })
  $effect(() => { JSON.stringify(plan); message = '' })
  async function upload(file?: File) {
    if (!file) return
    failure = ''; message = ''
    if (file.size > 32000000) { failure = 'حجم فایل بیشتر از ۳۲ مگابایت است. فایل کوچک‌تری انتخاب کنید.'; return }
    busy = true
    try {
      const response = await fetch(`${API_BASE}/music/upload?title=${encodeURIComponent(file.name)}`, {method:'POST', body:file})
      if (!response.ok) throw Error((await response.json()).detail)
      const t: Track = await response.json()
      lib.tracks = [t, ...lib.tracks.filter(x => x.id !== t.id)]
      edit(); search = ''; genre = ''; energy = 0; picked = t.id; choose(t.id)
    } catch (e) { failure = detail(e, 'دریافت فایل انجام نشد. اتصال محلی و قالب فایل را بررسی کنید.') }
    finally { busy = false }
  }
  function detail(e: unknown, fallback: string) {
    return e instanceof Error && /^[\u0600-\u06ff]/.test(e.message) ? e.message : fallback
  }
  async function apply() {
    busy = true; failure = ''; message = ''
    try {
      const saved = $state.snapshot(plan)
      if (saved.mode !== 'custom') saved.cues = {}
      if (episode) selection = saved
      else await saveSetting('music.studio', JSON.stringify(saved))
      message = episode ? 'برای همین قسمت اعمال شد.' : 'پیش‌فرض قسمت‌های جدید ذخیره شد.'
    } catch(e) { failure = detail(e, 'ذخیره نشد. مقادیر صدا و زمان و دسترسی تنظیمات را بررسی کنید.') }
    finally { busy = false }
  }
</script>

<div class="studio" dir="rtl">
  {#if ready}
    <div class="seg" role="group" aria-label="حالت موسیقی">
      {#each Object.entries(modes) as [mode,label]}
        <button type="button" class:sel={plan.mode === mode} aria-pressed={plan.mode === mode}
          onclick={() => { stop(); if (mode === 'custom') edit(); else plan.mode = mode as MusicPlan['mode'] }}>{label}</button>
      {/each}
    </div>
    {#if plan.mode === 'auto' || plan.mode === 'custom'}
      <div class="grid">
        <label>تم برنامه<select bind:value={plan.theme}><option value="auto">متناسب با سبک قسمت</option>
          {#each Object.entries(lib.themes) as [id,name]}<option value={id}>{name}</option>{/each}
        </select></label>
        <label>افت هنگام گفتار · {plan.duck} دسی‌بل<input type="range" min="-30" max="0" bind:value={plan.duck} /></label>
      </div>
      {#if plan.mode === 'auto'}
        <p>آغاز و پایان هم‌تم، نشانه‌های فصل و گذار در قسمت‌های بلند. برای افزودن زمینه، انتخاب قطعه یا بارگذاری فایل، چیدمان من را باز کنید.</p>
        <button type="button" onclick={edit}>کتابخانه و فایل شخصی · {lib.tracks.length} قطعه</button>
      {:else}
        <div class="roles" role="group" aria-label="نقش موسیقی">
          {#each Object.entries(lib.roles) as [key,name]}
            <button type="button" aria-pressed={role === key} class:sel={role === key} onclick={() => { stop(); role = key }}>
              {name} · {plan.cues[key] && plan.cues[key].track !== 'off' ? 'فعال' : 'خاموش'}
            </button>
          {/each}
        </div>
        <strong>{lib.roles[role]}: {track?.title ?? (cue?.track === 'auto' ? 'هماهنگ با تم' : 'خاموش')}</strong>
        <div class="actions"><button type="button" onclick={() => choose('auto')}>هماهنگ با تم</button>
          <button type="button" onclick={() => choose('off')}>حذف از میکس</button></div>
        <div class="grid">
          <label>جست‌وجو در کتابخانه<input type="search" bind:value={search} placeholder="مثلاً گرم، گاراژ یا ۱۱۹" /></label>
          <label>سبک<select bind:value={genre}><option value="">همه</option>{#each [...new Set(lib.tracks.map(t => t.genre))] as g}<option>{g}</option>{/each}</select></label>
          <label>انرژی<select bind:value={energy}><option value={0}>همه</option>{#each [1,2,3,4,5] as n}<option value={n}>{n} از ۵</option>{/each}</select></label>
        </div>
        <label class="actions"><input type="checkbox" bind:checked={all} /> نمایش قطعات همهٔ نقش‌ها</label>
        {#if candidate}
          <label>نتایج · {matches.length} از {lib.tracks.length}
            <select value={candidate.id} onchange={e => {stop(); picked = e.currentTarget.value}}>
              {#each matches as t}<option value={t.id}>{t.title} · {t.genre} · {t.mood}</option>{/each}
            </select>
          </label>
          <p>{candidate.origin} · {candidate.duration} ثانیه · انرژی {candidate.energy} از ۵ · {candidate.bpm ? `${candidate.bpm} ضرب در دقیقه` : 'ضرب نامشخص'}</p>
          <div class="actions"><button type="button" onclick={() => listen(candidate.id)}>پیش‌شنوی قطعه</button>
            <button type="button" onclick={() => choose(candidate.id)}>انتخاب برای {lib.roles[role]}</button></div>
        {:else}<p>نتیجه‌ای پیدا نشد. فیلترها را تغییر دهید.</p>{/if}
        <label>افزودن فایل شخصی برای {lib.roles[role]}
          <input type="file" disabled={busy} accept=".mp3,.flac,.wav,.ogg" onchange={e => { void upload(e.currentTarget.files?.[0]); e.currentTarget.value = '' }} />
        </label>
        <small>فایل مجاز شما · WAV، MP3، FLAC یا OGG تا ۳۲ مگابایت و ۱۰ دقیقه. اصل فایل در سرور همین برنامه می‌ماند. تمپو و برش‌ها تخمینی‌اند.</small>
        {#if cue && cue.track !== 'off'}
          {#if track}
            <strong>ویرایش {track.title} · {track.duration} ثانیه</strong>
            {#if track.peaks}
              <div class="wave" dir="ltr" aria-hidden="true">{#each track.peaks as peak,i}<i style:height={`${Math.max(2,100*peak)}%`} class:dim={i/track.peaks.length*track.duration < cue.start || (cue.end > 0 && i/track.peaks.length*track.duration > cue.end)}></i>{/each}</div>
              <div class="actions cuts">
                {#each track.cuts ?? [] as cut}
                  <button type="button" onclick={() => {cue.start = cut.start; cue.end = cut.end}}>{cut.start} تا {cut.end} · {Math.round(cut.power*100)}٪</button>
                {/each}
              </div>
              <small>برش‌های پیشنهادی و شدت نسبی؛ با صفر گذاشتن هر دو سر برش، برنامه بخش مناسب را انتخاب می‌کند.</small>
            {/if}
            <div class="grid">
              <label>شروع برش<input type="number" min="0" max={track.duration} step="0.01" bind:value={cue.start} /></label>
              <label>پایان برش · صفر تا انتها<input type="number" min="0" max={track.duration} step="0.01" bind:value={cue.end} /></label>
            </div>
            <button type="button" onclick={() => listen(cue.track, cue.start, cue.end)}>شنیدن برش</button>
          {/if}
          <div class="grid">
            <label>جایگاه در قسمت<input type="number" min="0" max="86400" step="0.1" placeholder="خودکار" bind:value={cue.at} /></label>
            <label>مدت · صفر خودکار<input type="number" min="0" max="600" step="0.1" bind:value={cue.length} /></label>
            <label>محوشدن<input type="number" min="0.01" max="10" step="0.01" bind:value={cue.fade} /></label>
            <label>سطح · {cue.gain} دسی‌بل<input type="range" min="-36" max="0" bind:value={cue.gain} /></label>
          </div>
          <small>زمان‌ها برحسب ثانیه‌اند. برش کوتاه با اتصال نرم تکرار می‌شود. جایگاه خالی از مرز گفتار یا فصل استفاده می‌کند.</small>
        {/if}
        <audio controls hidden={!preview} bind:this={player}></audio>
      {/if}
    {:else if plan.mode === 'legacy'}<p>از فایل‌ها و تنظیمات تیتراژ ساده در بخش تنظیمات استفاده می‌شود.</p>
    {:else}<p>خروجی فقط گفتار است.</p>{/if}
    <div class="actions">
      <button class="sel" type="button" disabled={busy} onclick={apply}>{episode ? 'اعمال برای این قسمت' : 'ذخیرهٔ پیش‌فرض موسیقی'}</button>
      {#if episode}<button type="button" onclick={() => {selection = undefined; stop(); void init()}}>استفاده از پیش‌فرض</button>{/if}
    </div>
  {:else if failure}<button type="button" onclick={init}>دریافت دوبارهٔ کتابخانه</button>{/if}
  <span role="status">{busy || (!ready && !failure) ? 'در حال پردازش…' : message}</span>
  {#if failure}<p role="alert">{failure}</p>{/if}
</div>

<style>
  .studio { display:grid; grid-template-columns:minmax(0,1fr); gap:.8rem; margin-block:1rem; font-size:var(--ui-size); line-height:1.8; overflow-wrap:anywhere }
  .studio p { margin:0 }
  .studio :is(button,select,input:not([type=checkbox])) { color:var(--ink); font:inherit; background:var(--paper); border:1px solid var(--line); border-radius:var(--radius-sm); min-height:2.6rem; max-width:100%; padding:.35rem .6rem; box-sizing:border-box }
  .studio :is(input:not([type=checkbox]),select,audio) { width:100%; accent-color:var(--green); min-width:0 }
  .studio button { cursor:pointer; white-space:normal }
  .studio button.sel { background:color-mix(in srgb,var(--green) 12%,var(--paper)); border-color:var(--green); font-weight:700 }
  .grid,.roles { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,9rem),1fr)); gap:.6rem }
  .studio label { display:grid; gap:.35rem; min-width:0 }
  .studio .actions,.studio .seg { display:flex; flex-wrap:wrap; gap:.5rem; align-items:center }
  .cuts { max-height:9rem; overflow:auto }
  .wave { display:flex; align-items:center; gap:1px; height:4rem }
  .wave i { flex:1; background:var(--green) }
  .dim { opacity:.3 }
</style>
