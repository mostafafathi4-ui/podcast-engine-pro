<script lang="ts">
  import Icon from './Icon.svelte'
  import { hasNip07Extension } from '../nostr'
  import {
    PRESET_SATS,
    DEFAULT_RELAYS,
    MAX_COMMENT,
    isValidLightningAddress,
    prepareBoost,
    hasWebLN,
    hasLegacyConnection,
    payWithWebLN,
    clearNWCUri,
    copyInvoice,
    openLightningUri,
    listenForZapReceipts,
    recordEpisodeBoost
  } from '../zaps'

  let {
    open = false,
    onClose,
    lightningAddress = '',
    recipientPubkey = '',
    jobId = '',
    relays = DEFAULT_RELAYS,
    initialSats = 500,
    initialComment = '',
    timestampSeconds,
    onZapSuccess
  }: {
    open: boolean
    onClose: () => void
    lightningAddress: string
    recipientPubkey?: string
    jobId?: string
    relays?: string[]
    initialSats?: number
    initialComment?: string
    timestampSeconds?: number
    onZapSuccess?: (sats: number, comment: string, timestampSeconds?: number) => void
  } = $props()

  let sats = $state<number>(500)
  let customSats = $state<string>('')
  let comment = $state<string>('')

  let weblnActive = $state(false)
  let legacy = $state(false)
  let receiptSeen = $state(false)
  let generation = 0

  $effect(() => {
    if (open) {
      reset()
      customSats = ''
      if (initialSats) sats = initialSats
      comment = initialComment
      weblnActive = hasWebLN()
      legacy = hasLegacyConnection()
      return () => { generation++; stopListening?.() }
    }
  })
  let busy = $state(false)
  let error = $state('')
  let step = $state<'idle' | 'invoice' | 'pay' | 'waiting' | 'unknown' | 'confirmed'>('idle')
  let invoice = $state<string>('')
  let zapAmount = $state<number | null>(null)
  let stopListening: (() => void) | null = null
  let copied = $state(false)

  const effectiveSats = $derived.by(() => {
    if (customSats.trim()) return /^\d+$/.test(customSats) ? Number(customSats) : 0
    return sats
  })

  const commentLen = $derived(comment.length)
  const canZap = $derived(
    isValidLightningAddress(lightningAddress) && Number.isSafeInteger(effectiveSats * 1000) && effectiveSats > 0 && commentLen <= MAX_COMMENT && !busy && step === 'idle'
  )

  function closeIfBackdrop(e: MouseEvent) {
    if (e.target === e.currentTarget) handleClose()
  }

  function handleClose() {
    generation++
    stopListening?.()
    stopListening = null
    onClose()
  }

  function reset() {
    busy = false
    error = ''
    step = 'idle'
    invoice = ''
    receiptSeen = false
    zapAmount = null
    copied = false
    stopListening?.()
    stopListening = null
  }

  function handleOpenFaqGuide(e: MouseEvent) {
    e.preventDefault()
    handleClose()
    window.location.hash = '#faq#nostr-section'
    setTimeout(() => {
      const el = document.getElementById('nostr-section')
      if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }, 80)
  }

  async function startZap() {
    if (!canZap) return
    const version = ++generation
    const id = jobId, amount = effectiveSats, note = comment, at = timestampSeconds
    const target = lightningAddress
    const active = () => version === generation && open && jobId === id && target === lightningAddress
    error = ''
    busy = true
    step = 'invoice'
    try {
      const eventId = /^[0-9a-f]{64}$/i.test(id) ? id : undefined
      const result = await prepareBoost(target, amount, note, relays, recipientPubkey, eventId)
      if (!active()) return
      if (!weblnActive) {
        invoice = result.pr
        step = 'waiting'
        if (result.signed) {
          stopListening = listenForZapReceipts(relays, { recipientPubkey: result.recipient, eventId }, receipt => {
            if (active() && receipt.bolt11 === invoice) {
              receiptSeen = true
              stopListening?.()
            }
          })
        }
        return
      }
      step = 'pay'
      await payWithWebLN(result.pr, active)
      if (id) recordEpisodeBoost({ id: `boost-${Date.now()}`, episodeId: id, sats: amount,
        comment: note, timestampSeconds: at, createdAt: Date.now() })
      if (!active()) return
      zapAmount = amount
      step = 'confirmed'
      onZapSuccess?.(amount, note, at)
    } catch {
      if (!active()) return
      if (step === 'pay') {
        step = 'unknown'
        error = 'payment unconfirmed. check your wallet before sending again.'
      } else {
        error = 'صورت‌حساب در دسترس نیست. نشانی، مبلغ و دیدگاه را بررسی کنید.'
        step = 'idle'
      }
    } finally {
      if (active()) busy = false
    }
  }

  async function handleCopy() {
    try {
      await copyInvoice(invoice)
      copied = true
      setTimeout(() => (copied = false), 2000)
    } catch (e) {
      error = e instanceof Error ? e.message : String(e)
    }
  }

  function handleOpenWallet() {
    try { openLightningUri(invoice) } catch { void 0 }
  }
</script>

{#if open}
  <div class="overlay" role="presentation" onclick={closeIfBackdrop}>
    <div class="modal" role="dialog" aria-modal="true" aria-labelledby="zap-title">
      <div class="modal-head">
        <h2 id="zap-title" class="mono"><Icon name="zap" size={16} /> حمایت در نوستر</h2>
        <button class="close mono" onclick={handleClose} aria-label="بستن">بستن</button>
      </div>

      {#if step === 'confirmed'}
        <div class="confirmed" role="status" aria-live="polite">
          <div class="confirmed-icon"><Icon name="check" size={22} /></div>
          <p class="mono confirmed-text">حمایت تأیید شد{zapAmount ? ` · ${zapAmount} ساتوشی` : ''}</p>
          <p class="mono confirmed-sub">گزارش پرداخت WebLN</p>
          <button class="primary mono" onclick={handleClose}>تأیید</button>
        </div>
      {:else}
        <div class="wallet-bar mono" class:wallet-bar-ok={weblnActive}>
          {#if weblnActive}
            <span class="status-dot green" aria-hidden="true"></span>
            <span class="wallet-status-txt">WebLN فعال است</span>
          {:else}
            <span class="status-dot muted" aria-hidden="true"></span>
            <span class="wallet-status-txt">صورت‌حساب دستی</span>
          {/if}
        </div>

        {#if legacy}
          <div class="nwc-box mono">
            <p>اتصال مستقیم NWC غیرفعال است. اتصال قدیمی را در کیف پول لغو و نسخهٔ محلی را حذف کنید.</p>
            <button type="button" class="wallet-bar-btn mono" onclick={() => { clearNWCUri(); legacy = hasLegacyConnection() }}>حذف اتصال محلی</button>
          </div>
        {/if}

        <p class="mono help">دیدگاه امضاشده ممکن است عمومی شود.</p>

        <div class="chips" role="group" aria-label="مبلغ‌های پیشنهادی">
          {#each PRESET_SATS as amt (amt)}
            <button
              type="button"
              class="chip mono"
              disabled={step !== 'idle'}
              class:sel={sats === amt && !customSats.trim()}
              onclick={() => { sats = amt; customSats = '' }}
              aria-pressed={sats === amt && !customSats.trim()}
            >
              {amt} ساتوشی
            </button>
          {/each}
        </div>

        <div class="custom-row">
          <label class="mono lab" for="zap-custom">ساتوشی دلخواه</label>
          <input id="zap-custom" class="mono text-in" type="text" disabled={step !== 'idle'} inputmode="numeric" placeholder="e.g. 1000" bind:value={customSats} />
        </div>

        <div class="comment-row">
          <label class="mono lab" for="zap-comment">دیدگاه (اختیاری)</label>
          <textarea id="zap-comment" disabled={step !== 'idle'} class="mono text-area" placeholder="این قسمت عالی بود" rows={2} maxlength={MAX_COMMENT} bind:value={comment}></textarea>
          <span class="mono counter" class:warn={commentLen > MAX_COMMENT} class:near={commentLen > MAX_COMMENT * 0.8 && commentLen <= MAX_COMMENT}>{commentLen}/{MAX_COMMENT}</span>
        </div>

        <div class="addr-row mono">
          <span class="addr-label">به</span>
          <span class="addr-value" title={lightningAddress}>{lightningAddress || 'no lightning address set'}</span>
          {#if !recipientPubkey || !hasNip07Extension()}
            <span class="addr-hint">پرداخت لایتنینگ؛ دیدگاه به گیرنده بستگی دارد.</span>
          {/if}
        </div>

        {#if step === 'waiting' && invoice}
          <div class="invoice-card">
            <p class="mono invoice-label">پرداخت را در کیف پول بررسی کنید</p>
            <code class="mono invoice-pr" title={invoice}>{invoice.slice(0, 42)}...{invoice.slice(-12)}</code>
            <div class="invoice-actions">
              <button type="button" class="secondary mono" onclick={handleCopy}>{copied ? 'کپی شد' : 'کپی صورت‌حساب'}</button>
              <button type="button" class="secondary mono" onclick={handleOpenWallet}>باز کردن کیف پول</button>
            </div>
            {#if receiptSeen}
              <p class="mono waiting-hint" role="status">رسید مشابه پیدا شد (تأییدنشده)</p>
            {/if}
          </div>
        {/if}

        {#if error}
          <p class="mono err" role="alert">{error}</p>
        {/if}

        <div class="actions">
          {#if step === 'idle' || busy}
            <button type="button" class="primary mono" disabled={!canZap || busy} onclick={() => void startZap()}>
              {#if busy}
                {step === 'invoice' ? 'در حال دریافت صورت‌حساب…' : 'در انتظار کیف پول…'}
              {:else}
                {weblnActive ? 'پرداخت' : 'درخواست صورت‌حساب برای'} {effectiveSats} ساتوشی
              {/if}
            </button>
          {:else}
            <button type="button" class="primary mono" onclick={handleClose}>بستن</button>
          {/if}
        </div>

        <div class="v4v-guide-box mono">
          <div class="v4v-guide-title">
            <Icon name="zap" size={12} />
            <span>راهنمای حمایت</span>
          </div>
          <p class="v4v-guide-body">
            حمایت از طریق لایتنینگ انجام می‌شود. رسید امضاشده می‌تواند در نوستر منتشر شود.
          </p>
          <a
            href="#faq#nostr-section"
            class="v4v-guide-faq-link mono"
            onclick={handleOpenFaqGuide}
          >
            راهنمای کامل حمایت ←
          </a>
        </div>
      {/if}
    </div>
  </div>
{/if}

<style>
  .overlay { position: fixed; inset: 0; background: color-mix(in srgb, var(--ink) 42%, transparent); backdrop-filter: blur(2px); display: grid; place-items: center; z-index: 70; padding: var(--space-3); }
  .modal { width: min(560px, 100%); max-height: 90vh; overflow: auto; background: var(--paper); border: 1px solid var(--line); border-radius: var(--radius); padding: var(--space-4); display: grid; gap: var(--space-3); box-shadow: 0 12px 32px rgba(0,0,0,.18); }
  .modal-head { display: flex; justify-content: space-between; align-items: center; }
  .modal-head h2 { margin: 0; font-size: var(--ui-size); font-weight: 600; text-transform: lowercase; display: flex; align-items: center; gap: var(--space-2); }
  .close { background: transparent; border: 1px solid var(--line); border-radius: var(--radius); padding: var(--space-1) var(--space-2); cursor: pointer; min-height: 32px; }
  .close:hover { border-color: var(--ink); color: var(--ink); }
  .wallet-bar {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    padding: 6px 10px;
    background: color-mix(in srgb, var(--ink) 4%, var(--paper));
    border: 1px solid var(--line);
    border-radius: var(--radius);
    font-size: calc(var(--ui-size) * .84);
    color: var(--ink-soft);
  }
  .wallet-bar.wallet-bar-ok {
    border-color: color-mix(in srgb, var(--green) 30%, var(--line));
    background: color-mix(in srgb, var(--green) 6%, var(--paper));
    color: var(--ink);
  }
  .status-dot {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    flex-shrink: 0;
  }
  .status-dot.green {
    background: var(--green);
    box-shadow: 0 0 4px color-mix(in srgb, var(--green) 60%, transparent);
  }
  .status-dot.muted {
    background: var(--ink-soft);
  }
  .wallet-status-txt {
    flex: 1;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .wallet-bar-btn {
    background: transparent;
    border: 1px solid var(--line);
    border-radius: var(--radius);
    padding: 2px 8px;
    font-size: calc(var(--ui-size) * .78);
    color: var(--ink);
    cursor: pointer;
    text-decoration: none;
    line-height: 1.4;
  }
  .wallet-bar-btn:hover {
    border-color: var(--green);
    color: var(--ink);
    background: color-mix(in srgb, var(--green) 8%, var(--paper));
  }
  .nwc-box {
    background: color-mix(in srgb, var(--ink) 3%, var(--paper));
    border: 1px solid var(--line);
    border-radius: var(--radius);
    padding: var(--space-3);
    display: grid;
    gap: 6px;
    font-size: calc(var(--ui-size) * .84);
  }
  .help { color: var(--ink-soft); font-size: calc(var(--ui-size) * .9); margin: 0; line-height: 1.45; }
  .chips { display: flex; flex-wrap: wrap; gap: var(--space-2); }
  .chip { background: color-mix(in srgb, var(--ink) 4%, var(--paper)); border: 1px solid var(--line); border-radius: var(--radius); padding: 6px 10px; cursor: pointer; min-height: 38px; font-size: var(--ui-size); color: var(--ink); transition: background var(--dur-fast) ease-out, border-color var(--dur-fast) ease-out; }
  .chip:hover:not(.sel):not([aria-pressed="true"]) { border-color: var(--green); color: var(--ink); background: color-mix(in srgb, var(--green) 8%, var(--paper)); }
  .chip.sel { background: color-mix(in srgb, var(--green) 12%, var(--paper)); color: var(--ink); border-color: var(--green); font-weight: 600; }
  .chip.sel:hover { background: color-mix(in srgb, var(--green) 20%, var(--paper)); border-color: var(--green); color: var(--ink); }
  .custom-row, .comment-row { display: grid; gap: 6px; }
  .lab { color: var(--ink-soft); font-size: calc(var(--ui-size) * .88); }
  .text-in { width: 100%; min-height: 42px; font-family: var(--font-mono); font-size: var(--ui-size); background: color-mix(in srgb, var(--ink) 4%, var(--paper)); border: 1px solid color-mix(in srgb, var(--ink) 18%, var(--line)); border-radius: var(--radius); padding: var(--space-2) var(--space-3); color: var(--ink); }
  .text-in:focus-visible { outline: 2px solid var(--green); outline-offset: 2px; border-color: var(--green); }
  .text-area { width: 100%; font-family: var(--font-mono); font-size: calc(var(--ui-size) * .92); background: color-mix(in srgb, var(--ink) 4%, var(--paper)); border: 1px solid color-mix(in srgb, var(--ink) 18%, var(--line)); border-radius: var(--radius); padding: var(--space-2) var(--space-3); color: var(--ink); resize: vertical; }
  .text-area:focus-visible { outline: 2px solid var(--green); outline-offset: 2px; border-color: var(--green); }
  .counter { justify-self: end; font-size: calc(var(--ui-size) * .8); color: var(--ink-soft); }
  .counter.near { color: var(--ink); }
  .counter.warn { color: #c53030; }
  .addr-row { display: flex; flex-wrap: wrap; gap: var(--space-2); align-items: center; font-size: calc(var(--ui-size) * .85); color: var(--ink-soft); }
  .addr-label { color: var(--ink-soft); }
  .addr-value { color: var(--ink); overflow-wrap: anywhere; }
  .addr-hint { flex: 1 1 100%; color: var(--ink-soft); font-size: calc(var(--ui-size) * .8); }
  .invoice-card { border: 1px solid color-mix(in srgb, var(--green) 22%, var(--line)); background: color-mix(in srgb, var(--green) 6%, var(--paper)); border-radius: var(--radius); padding: var(--space-3); display: grid; gap: var(--space-2); }
  .invoice-label { margin: 0; font-size: calc(var(--ui-size) * .8); color: var(--ink-soft); text-transform: lowercase; letter-spacing: .04em; }
  .invoice-pr { display: block; font-size: calc(var(--ui-size) * .82); color: var(--ink); overflow-wrap: anywhere; word-break: break-all; background: color-mix(in srgb, var(--paper) 60%, transparent); padding: 6px 8px; border-radius: var(--radius); border: 1px solid var(--line); }
  .invoice-actions { display: flex; flex-wrap: wrap; gap: var(--space-2); }
  .secondary { background: transparent; border: 1px solid var(--line); border-radius: var(--radius); padding: 6px 10px; cursor: pointer; min-height: 36px; color: var(--ink); }
  .secondary:hover { border-color: var(--green); color: var(--ink); background: color-mix(in srgb, var(--green) 8%, var(--paper)); }
  .waiting-hint { margin: 0; color: var(--ink-soft); font-size: calc(var(--ui-size) * .82); display: flex; align-items: center; gap: 6px; }
  .actions { display: flex; gap: var(--space-3); align-items: center; flex-wrap: wrap; }
  .primary { background: var(--green); color: var(--paper); border: 1px solid var(--green); border-radius: var(--radius); padding: var(--space-2) var(--space-4); font-family: var(--font-mono); font-size: var(--ui-size); cursor: pointer; min-height: 42px; font-weight: 600; transition: background var(--dur-fast) ease-out, border-color var(--dur-fast) ease-out; }
  .primary:disabled { opacity: .5; cursor: not-allowed; }
  .primary:hover:not(:disabled) { background: color-mix(in srgb, var(--green) 85%, var(--ink)); border-color: var(--green); color: var(--paper); }
  .err { color: #c53030; white-space: pre-wrap; margin: 0; }
  .v4v-guide-box {
    margin-top: var(--space-1);
    padding: var(--space-3);
    background: color-mix(in srgb, var(--ink) 3%, var(--paper));
    border: 1px solid var(--line);
    border-radius: var(--radius);
    display: grid;
    gap: 6px;
    font-size: calc(var(--ui-size) * .84);
  }
  .v4v-guide-title {
    display: flex;
    align-items: center;
    gap: 6px;
    font-weight: 600;
    color: var(--ink);
    text-transform: lowercase;
    letter-spacing: .02em;
  }
  .v4v-guide-body {
    margin: 0;
    line-height: 1.45;
    color: var(--ink-soft);
    font-size: calc(var(--ui-size) * .82);
  }
  .v4v-guide-faq-link {
    color: var(--green);
    text-decoration: underline;
    text-underline-offset: 2px;
    font-size: calc(var(--ui-size) * .82);
    display: inline-flex;
    align-items: center;
    gap: 4px;
    cursor: pointer;
    justify-self: start;
    transition: opacity var(--dur-fast) ease-out;
  }
  .v4v-guide-faq-link:hover {
    opacity: .8;
  }
  .confirmed { display: grid; place-items: center; gap: var(--space-2); padding: var(--space-4) 0; text-align: center; }
  .confirmed-icon { width: 48px; height: 48px; border-radius: 50%; background: color-mix(in srgb, var(--green) 12%, transparent); border: 1px solid color-mix(in srgb, var(--green) 30%, transparent); display: grid; place-items: center; color: var(--green); }
  .confirmed-text { margin: 0; font-weight: 600; color: var(--ink); font-size: var(--ui-size); }
  .confirmed-sub { margin: 0; color: var(--ink-soft); font-size: calc(var(--ui-size) * .85); }
</style>
