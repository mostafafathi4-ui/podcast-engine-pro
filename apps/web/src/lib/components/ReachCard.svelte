<script lang="ts" module>
  /** What a show should be: the three switches behind "who can listen?" (#56). */
  export interface ReachTarget {
    rss: boolean
    public: boolean
    nostr: boolean
  }
</script>

<script lang="ts">
  // "Who can listen?" for one show (#56). Presentational: it derives the level from the show's switches
  // and asks the settings screen for a target; the screen sets the switches (and confirms Nostr).
  //   internal only    : no feed, no nostr
  //   private link     : a private feed (its link carries the feed key)
  //   public directory : rss and/or nostr, at least one; rss needs an internet address, nostr no server
  import { tick } from 'svelte'
  import type { DistributionMeta } from '../api'

  type Level = 'vozonda' | 'podcast' | 'public'

  let {
    show,
    address,
    busy = false,
    onchoose
  }: {
    show: DistributionMeta['shows'][number]
    address: DistributionMeta['address']
    busy?: boolean
    onchoose: (target: ReachTarget) => void
  } = $props()

  const rssOn = $derived(show.rss === '1')
  const nostrOn = $derived(show.nostr === '1')
  const publicOn = $derived(show.public === '1')
  // a nostr-only show (rss off) is public too: its episodes are on relays and blossom
  const level = $derived<Level>(nostrOn || (rssOn && publicOn) ? 'public' : rssOn ? 'podcast' : 'vozonda')
  const noNostr = $derived(!!show.fixed) // the default show has no nostr key of its own

  // switching to public asks once; the channels can be picked while asking
  let asking = $state(false)
  let draftRss = $state(true)
  let draftNostr = $state(false)
  let confirmBtn = $state<HTMLButtonElement | null>(null)

  function choose(next: Level) {
    if (busy || next === level) return
    if (next === 'public') {
      draftRss = true
      draftNostr = false
      asking = true
      void tick().then(() => confirmBtn?.focus())
      return
    }
    asking = false
    onchoose(next === 'podcast' ? { rss: true, public: false, nostr: false } : { rss: false, public: false, nostr: false })
  }

  function confirmPublic() {
    if (!draftRss && !draftNostr) return
    asking = false
    onchoose({ rss: draftRss, public: true, nostr: draftNostr && !noNostr })
  }

  // a public show's channels change right away; at least one stays on
  function setChannel(which: 'rss' | 'nostr', on: boolean) {
    const rss = which === 'rss' ? on : rssOn
    const nostr = which === 'nostr' ? on : nostrOn
    if (!rss && !nostr) return
    onchoose({ rss, public: true, nostr })
  }

  const host = $derived.by(() => {
    try { return new URL(address.url).host } catch { return address.url || 'this address' }
  })
  const ownDevicesOnly = $derived(address.scope === 'this-computer' || address.scope === 'private-network')

  // one plain line: who can listen, and a warning when the choice cannot work from this address
  const status = $derived.by((): { text: string; warn: boolean } => {
    if (level === 'vozonda') return { text: 'قسمت‌ها فقط در این برنامه می‌مانند. خوراک و انتشار غیرفعال است.', warn: false }
    if (level === 'podcast') {
      if (address.scope === 'this-computer')
        return { text: "گوشی شما به این نشانی دسترسی ندارد. نشانی پایه را تنظیم کنید.", warn: true }
      if (address.scope === 'private-network')
        return { text: `نشانی ${host} در شبکهٔ شما در دسترس است. هر کس پیوند حاوی کلید را داشته باشد می‌تواند گوش کند.`, warn: false }
      return { text: 'پیوند حاوی کلید است. هر کس آن را داشته باشد می‌تواند گوش کند.', warn: false }
    }
    if (rssOn && ownDevicesOnly)
      return { text: `اپل و اسپاتیفای به ${host} دسترسی ندارند. این نشانی فقط برای دستگاه‌های شماست.`, warn: true }
    if (rssOn) return { text: 'خوراک عمومی است و پخش‌کننده‌ها می‌توانند آن را فهرست کنند.', warn: false }
    return { text: 'قسمت‌ها در نوستر و بلوسوم عمومی هستند و در پخش‌کننده‌ها نمایش داده نمی‌شوند.', warn: false }
  })
</script>

<div class="reach-card">
  <p class="lab mono reach-q" id={`reach-q-${show.slug}`}>چه کسانی می‌توانند {show.name} را بشنوند؟</p>
  <div class="seg reach-seg" role="radiogroup" aria-labelledby={`reach-q-${show.slug}`}>
    <button type="button" role="radio" aria-checked={level === 'vozonda'} class:sel={level === 'vozonda'}
      disabled={busy} onclick={() => choose('vozonda')}>فقط داخلی</button>
    <button type="button" role="radio" aria-checked={level === 'podcast'} class:sel={level === 'podcast'}
      disabled={busy} onclick={() => choose('podcast')}>پیوند خصوصی</button>
    <button type="button" role="radio" aria-checked={level === 'public' || asking} class:sel={level === 'public'}
      class:pending={asking} disabled={busy} onclick={() => choose('public')}>فهرست عمومی</button>
  </div>

  {#if asking}
    <div class="confirm-box" role="dialog" aria-modal="false" aria-labelledby={`pub-h-${show.slug}`} tabindex="-1"
      onkeydown={(e) => { if (e.key === 'Escape') asking = false }}>
      <p id={`pub-h-${show.slug}`} class="mono confirm-title">انتشار {show.name} به‌صورت عمومی؟</p>
      <p class="help">همه می‌توانند بشنوند. فهرست‌ها و برنامه‌ها ممکن است نسخه‌ای را نگه دارند.</p>
      <label class="reach-check"><input type="checkbox" bind:checked={draftRss} />
        <span>خوراک برای اپل و اسپاتیفای نیازمند نشانی عمومی است.</span></label>
      <label class="reach-check"><input type="checkbox" bind:checked={draftNostr} disabled={noNostr} />
        <span>در نوستر، صدا روی سرورهای بلوسوم منتشر می‌شود.</span></label>
      {#if noNostr}<p class="help">نوستر برای برنامهٔ پیش‌فرض در دسترس نیست.</p>{/if}
      <div class="confirm-actions">
        <button type="button" class="probe-btn mono active" bind:this={confirmBtn} disabled={!draftRss && !draftNostr}
          onclick={confirmPublic}>انتشار عمومی</button>
        <button type="button" class="link mono" onclick={() => (asking = false)}>انصراف</button>
      </div>
    </div>
  {:else if level === 'public'}
    <div class="reach-channels">
      <label class="reach-check"><input type="checkbox" checked={rssOn} disabled={busy || (rssOn && !nostrOn)}
        onchange={(e) => setChannel('rss', e.currentTarget.checked)} />
        <span>خوراک برای اپل و اسپاتیفای نیازمند نشانی عمومی است.</span></label>
      <label class="reach-check"><input type="checkbox" checked={nostrOn} disabled={busy || noNostr || (nostrOn && !rssOn)}
        onchange={(e) => setChannel('nostr', e.currentTarget.checked)} />
        <span>در نوستر، صدا روی سرورهای بلوسوم منتشر می‌شود.</span></label>
      {#if noNostr}<p class="help">نوستر برای برنامهٔ پیش‌فرض در دسترس نیست.</p>{/if}
    </div>
  {/if}

  <p class="mono reach-status" class:warn={status.warn}>{status.text}</p>

  {#if level === 'public' && rssOn && !asking}
    <ul class="reach-checklist mono" aria-label="آمادهٔ انتشار در اپل و اسپاتیفای؟">
      <li class:ok={address.scope === 'internet'}>{address.scope === 'internet' ? '✓' : '✗'} نشانی اینترنتی</li>
      <li class:ok={address.answers === true}>{address.answers === true ? '✓' : address.answers === false ? '✗' : '·'} پاسخ‌گو</li>
      <li>· جلد مربعی، ایمیل مالک و رده‌بندی:
        <a href="https://github.com/Vozonda/vozonda/issues/58" target="_blank" rel="noopener noreferrer">هنوز پشتیبانی نمی‌شود</a></li>
    </ul>
  {/if}
</div>

<style>
  /* the settings' own look, repeated here: Svelte scopes styles per component */
  .seg { display: inline-flex; flex-wrap: wrap; max-width: 100%; border: 1px solid var(--line); border-radius: var(--radius); overflow: hidden; width: fit-content; }
  .seg button {
    flex: 1 1 auto; min-height: 44px; padding: var(--space-2) var(--space-3); border: none;
    border-right: 1px solid var(--line); border-bottom: 1px solid var(--line);
    background: color-mix(in srgb, var(--ink) 4%, var(--paper)); color: var(--ink-soft);
    font-family: var(--font-mono); font-size: var(--ui-size); font-weight: 500; cursor: pointer;
    transition: background var(--dur-fast) ease-out, color var(--dur-fast) ease-out;
  }
  .seg button.sel { background: var(--green); color: var(--paper); font-weight: 600; }
  .seg button.pending { outline: 2px dashed var(--green); outline-offset: -4px; }
  .seg button:disabled { cursor: default; opacity: 0.6; }
  .confirm-box {
    display: grid; gap: var(--space-2); padding: var(--space-3); border: 1px solid var(--line);
    border-left: 3px solid var(--green); border-radius: var(--radius); background: color-mix(in srgb, var(--ink) 3%, var(--paper));
  }
  .confirm-title { margin: 0; color: var(--ink); font-weight: 600; }
  .confirm-actions { display: flex; flex-wrap: wrap; align-items: center; gap: var(--space-3); }
  .probe-btn {
    display: inline-flex; align-items: center; padding: var(--space-1) var(--space-2); border: 1px solid var(--green);
    border-radius: var(--radius); background: color-mix(in srgb, var(--green) 12%, var(--paper)); color: var(--ink);
    font-family: var(--font-mono); font-size: calc(var(--ui-size) * 0.85); font-weight: 600; cursor: pointer;
  }
  .probe-btn:disabled { opacity: 0.5; cursor: default; }
  .help { margin: 0; color: var(--ink-soft); font-size: var(--ui-size); line-height: 1.45; }
  .lab { color: var(--ink-soft); }
  .link {
    background: transparent; border: none; padding: 0; min-height: 28px; cursor: pointer; color: var(--ink-soft);
    font-family: var(--font-mono); font-size: var(--ui-size); text-decoration: underline; text-decoration-color: var(--line);
  }
  .reach-card {
    display: grid;
    gap: var(--space-3);
    margin-top: var(--space-3);
    padding-top: var(--space-3);
    border-top: 1px solid color-mix(in srgb, var(--line) 30%, transparent);
  }
  .reach-q { margin: 0; }
  .reach-channels { display: grid; gap: var(--space-2); }
  .reach-check { display: flex; gap: var(--space-2); align-items: baseline; font-size: var(--ui-size); }
  .reach-status {
    margin: var(--space-1) 0 0;
    font-size: var(--ui-size);
    color: var(--ink-soft);
    line-height: 1.45;
  }
  .reach-status.warn { color: var(--danger); }
  .reach-checklist { list-style: none; margin: 0; padding: 0; display: grid; gap: 4px; font-size: var(--ui-size); color: var(--ink-soft); }
  .reach-checklist li.ok { color: var(--green); }
</style>
