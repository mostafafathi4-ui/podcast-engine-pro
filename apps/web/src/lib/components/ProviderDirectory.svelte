<script module lang="ts">
  export const templates = [
    ['OpenAI', 'https://api.openai.com/v1'],
    ['Anthropic', 'https://api.anthropic.com/v1'],
    ['DeepSeek', 'https://api.deepseek.com/v1'],
    ['xAI', 'https://api.x.ai/v1'],
    ['Mistral AI', 'https://api.mistral.ai/v1'],
    ['Groq', 'https://api.groq.com/openai/v1'],
    ['NVIDIA NIM', 'https://integrate.api.nvidia.com/v1'],
    ['Together AI', 'https://api.together.xyz/v1']
  ] as const
  export const voiceNames: Record<string, string> = {
    elevenlabs: 'ElevenLabs', speechify: 'Speechify', fish: 'Fish Audio',
    tts_ai: 'TTS.ai', camb: 'CAMB', voxtral: 'Voxtral'
  }
  export type Target = { template: string } | { profile: string } | { engine: string } | 'new' | 'all'
</script>

<script lang="ts">
  import type { Builtins, ManagedProfile, ProfileKind } from '../api'
  import Icon from './Icon.svelte'
  let { kind, profiles, active, open, retry, builtin, engines = [], selected }: {
    kind: ProfileKind; profiles: ManagedProfile[] | null | undefined; active?: string
    open: (target: Target) => void; retry: () => void; builtin?: Builtins | null
    engines?: {id: string; installed: boolean}[]; selected?: string
  } = $props()
  const speech = $derived(kind === 'tts')
</script>

<div class="directory mono" data-directory={kind}>
  <div class="controls">
    <button type="button" id={'manage-' + kind} aria-haspopup="dialog" onclick={() => open('all')}>
      <Icon name="sliders" size={16} /> {speech ? 'مدیریت سرویس‌های صدا' : 'مدیریت سرویس‌های نویسنده'}
    </button>
    <button type="button" aria-haspopup="dialog" onclick={() => open('new')}>افزودن سرویس سفارشی</button>
  </div>
  {#if speech}
    <strong>سرویس‌های صوتی ابری</strong>
    <p>برای ویرایش کلید، مدل و گوینده روی نام موتور بزنید. وکسترال فقط کلید می‌پذیرد.</p>
    {#if builtin}
      <div class="grid">
        {#each Object.entries(builtin) as [id, entry] (id)}
          {@const engine = engines.find(e => e.id === id)}
          <button type="button" aria-haspopup="dialog" data-adapter={id} class:active={selected === id} onclick={() => open({engine: id})}>
            <bdi>{voiceNames[id] ?? id}</bdi>
            <span>{entry.disabled ? 'غیرفعال' : !engine ? 'بررسی وضعیت' : !engine.installed ? 'نیاز به تنظیم' : selected === id ? 'انتخاب‌شده' : 'آماده برای انتخاب'}</span>
          </button>
        {/each}
      </div>
    {/if}
  {:else}
    <strong>نویسندگان ذخیره‌شده</strong>
    <p>روی نام سرویس بزنید تا مدل را انتخاب یا آزمایش کنید، کلید را تغییر دهید یا سرویس را حذف کنید.</p>
  {/if}
  {#if profiles?.length}
    {#if speech}<strong>سرویس‌های سفارشی صدا</strong>{/if}
    <div class="grid">
      {#each profiles as p (p.id)}
        <button type="button" data-saved={p.id} aria-haspopup="dialog" class:active={active === p.id} onclick={() => open({profile:p.id})}>
          <bdi>{p.name}</bdi>
          <span>{active === p.id ? 'فعال · ' : ''}{p.models.length} مدل · {p.has_key ? 'دارای کلید' : 'بدون کلید'}</span>
        </button>
      {/each}
    </div>
  {:else if profiles && !speech}
    <p>در این نصب هنوز نویسنده‌ای ذخیره نشده است. نسخهٔ آفلاین و شخصی فهرست‌های جدا دارند.</p>
  {/if}
  {#if profiles === null || (speech && builtin === null)}
    <p role="alert">دریافت فهرست کامل سرویس‌ها ممکن نشد.</p>
    <button type="button" onclick={retry}>تلاش دوباره برای دریافت سرویس‌ها</button>
  {:else if !profiles || (speech && !builtin)}
    <p role="status">در حال دریافت سرویس‌ها…</p>
  {/if}
  {#if !speech}
    <strong>افزودن نویسنده با کلید خودتان</strong>
    <div class="grid templates">
      {#each templates as [label]}
        <button type="button" aria-haspopup="dialog" dir="ltr" onclick={() => open({template: label})}>{label}</button>
      {/each}
    </div>
    <p>الگوها بدون کلید هستند. ابتدا کلید را ذخیره کنید، سپس «دریافت مدل‌ها» را بزنید.</p>
  {/if}
</div>

<style>
  .directory, .grid, .controls { display: grid; gap: var(--space-2); min-width: 0; grid-template-columns: minmax(0, 1fr) }
  .directory { padding: var(--space-3); border: 1px solid var(--line); border-radius: var(--radius); font-size: var(--ui-size); background: color-mix(in srgb, var(--green) 4%, var(--paper)) }
  .grid { grid-template-columns: repeat(auto-fit, minmax(min(100%, 156px), 1fr)) }
  .templates { grid-template-columns: repeat(auto-fit, minmax(min(100%, 124px), 1fr)) }
  .controls { grid-template-columns: repeat(auto-fit, minmax(min(100%, 216px), 1fr)) }
  p, span { margin: 0; color: var(--ink-soft); line-height: 1.7 }
  strong { margin-top: var(--space-2) }
  button { min-width: 0; min-height: 44px; padding: var(--space-2); font: inherit; color: var(--ink); background: var(--paper); border: 1px solid var(--line); border-radius: var(--radius-sm); cursor: pointer; overflow-wrap: anywhere }
  button span { display: block }
  .controls button:first-child, button.active, button:hover { border-color: var(--green); background: color-mix(in srgb, var(--green) 12%, var(--paper)) }
  button:focus-visible { outline: 2px solid var(--green); outline-offset: 2px }
</style>
