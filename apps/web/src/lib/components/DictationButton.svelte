<script lang="ts">
  import { onDestroy } from 'svelte'
  import type { DictationCapture } from '../dictation'

  let { onstart, ontext }: { onstart: () => void; ontext: (text: string) => void } = $props()
  let phase = $state('idle')
  let error = $state('')
  let capture: DictationCapture | undefined
  let controller: AbortController | undefined

  async function start() {
    error = ''
    phase = 'connecting'
    onstart()
    controller = new AbortController()
    const signal = controller.signal
    try {
      const { captureDictation } = await import('../dictation')
      if (signal.aborted) return
      capture = await captureDictation(ontext, value => phase = value, message => error = message, signal)
    } catch (cause) {
      if (signal.aborted) return
      phase = 'idle'
      error = cause instanceof Error ? cause.message : 'دیکته در دسترس نیست'
    }
  }

  onDestroy(() => { controller?.abort(); capture?.cancel() })
</script>

<div class="dictation">
  <button type="button" class="quiet mono" disabled={phase === 'finishing'} onclick={() => {
    if (phase === 'recording') capture?.stop()
    else if (phase === 'connecting') { controller?.abort(); phase = 'idle' }
    else void start()
  }}>
    {phase === 'recording' ? 'توقف دیکته' : phase === 'connecting' ? 'لغو دیکته' : phase === 'finishing' ? 'در حال اتمام...' : 'دیکته انگلیسی'}
  </button>
  <p class="mono hint" role="status">{phase === 'recording' ? 'در حال ضبط. برای درج متن تمام‌شده توقف کنید.' : 'فقط انگلیسی. صدا حداکثر دو دقیقه به Speechify می‌رود.'}</p>
  {#if error}<p class="mono err" role="alert">{error}</p>{/if}
</div>

<style>
  .dictation { display: grid; justify-items: start; gap: var(--space-2, 0.5rem); }
  p { margin: 0; }
  .hint { color: var(--ink-soft); }
  .err { color: var(--danger); }
</style>
