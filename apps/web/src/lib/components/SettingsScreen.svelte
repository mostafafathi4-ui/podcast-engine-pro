<script lang="ts">
  import MusicStudio from './MusicStudio.svelte'
  let simpleMusic = $state(false)
  import { onMount, tick } from 'svelte'
  import { writerLabel } from '../timbreHelp'
  import Icon from './Icon.svelte'
  import ProviderStrip from './ProviderStrip.svelte'
  import ProviderDirectory, { templates, type Target } from './ProviderDirectory.svelte'
  import PluginsDrawer from './PluginsDrawer.svelte'
  import CustomStyleEditor from './CustomStyleEditor.svelte'
  import AddressCard from './AddressCard.svelte'
  import ReachCard, { type ReachTarget } from './ReachCard.svelte'
  import PronunciationCard from './PronunciationCard.svelte'
  import {
    getSettings,
    fetchProviders,
    fetchProfiles, fetchTtsKeys, selectProfile, type ProfileKind, type ManagedProfile, type Builtins,
    getStorageStats,
    purgeStorage,
    saveSetting,
    probeLlm,
    fetchLlmModels,
    getMusicStatus,
    importMusicUrl,
    resetMusic,
    getDistribution,
    setShowRss,
    setShowPublic,
    getNostrShowStatus,
    setNostrPublish,
    exportNostrNsec,
    updateShow,
    createShow,
    deleteShow,
    listCustomStyles,
    deleteCustomStyle,
    type CustomStyle,
    type DistributionMeta,
    type NostrShowStatus,
    type Meta,
    type ProviderStatus,
    type StorageStats,
    type LlmProbeResult,
    type MusicStatus
  } from '../api'
  import { styleName, buildStyleGroups, buildStyleIcons, buildStyleDocs, categoryOf } from '../styles'

  let {
    meta,
    onback
  }: {
    meta: Meta | null
    onback: () => void
  } = $props()

  let providers = $state<ProviderStatus>({ providers: [], active: [] })
  let discoveryFailed = $state(false)
  let discoveryVersion = 0
  async function discover(force: boolean | MouseEvent = false) {
    const version = ++discoveryVersion
    discoveryFailed = false
    try {
      const result = await fetchProviders(force === true)
      if (version !== discoveryVersion) return
      providers = result
      discoveryFailed = !ttsOptions.length
    } catch { if (version === discoveryVersion) discoveryFailed = true }
  }
  onMount(() => { void discover() })

  let values = $state<Record<string, string>>({})
  let defaults = $state<Record<string, string>>({})
  let loaded = $state(false)
  let promptMode = $state('script.balanced')
  let selectedStyle = $state('balanced')
  let storageStats = $state<StorageStats | null>(null)
  let purging = $state(false)
  let purgeMsg = $state('')
  let llmApiKey = $state('')
  let llmCustomBase = $state('')
  let llmCustomModel = $state('')
  let llmStatus = $state<'checking' | 'ok' | 'offline' | 'unknown'>('checking')
  let llmProbe = $state<LlmProbeResult | null>(null)
  // model ids the cloud writers offer right now (asked live; no built-in list)
  let llmModels = $state<Record<string, string[]>>({})
  let loadingModels = $state<Record<string, boolean>>({})
  let modelSearch = $state('')
  const modelPageSize = 20
  let modelLimit = $state(modelPageSize)
  const matches = $derived.by(() => {
    const query = modelSearch.trim().toLowerCase()
    return (llmModels.opencode ?? []).filter(id => id.toLowerCase().includes(query))
  })

  async function loadLlmModels(engine: string, refresh = false) {
    if (engine !== 'opencode' && engine !== 'kimi_nim') return
    if (loadingModels[engine] || (!refresh && llmModels[engine])) return
    loadingModels[engine] = true
    try {
      llmModels[engine] = await fetchLlmModels(engine)
    } catch {
      llmModels[engine] = []
    } finally {
      loadingModels[engine] = false
    }
  }

  function addOpencodeModel(id: string) {
    const list = (values['llm.opencode_models'] ?? '').split(/[,\s]+/).filter(Boolean)
    if (!list.includes(id)) set('llm.opencode_models', [...list, id].join(', '))
  }
  let pluginsOpen = $state(false)
  let providerManagerOpen = $state(false)
  let providerManagerTab = $state<ProfileKind>('llm')
  let providerTarget = $state<Target>('all')
  let directory = $state<Partial<Record<ProfileKind, ManagedProfile[] | null>>>({})
  let builtin = $state<Builtins | null>()
  const requests = { llm: 0, tts: 0 }
  function loadDirectory(kind: ProfileKind) {
    const version = ++requests[kind]
    void fetchProfiles(kind).catch(() => null).then(list => {
      if (requests[kind] === version) directory[kind] = list
    })
    if (kind === 'tts') void fetchTtsKeys().catch(() => null).then(list => {
      if (requests.tts === version) builtin = list
    })
  }
  onMount(() => { loadDirectory('llm'); loadDirectory('tts') })
  let refreshing = false
  let refreshAgain = false
  async function refreshSpeech() {
    // A discovery may still be probing while the user edits the next card.
    if (refreshing) { refreshAgain = true; return }
    refreshing = true
    do {
      refreshAgain = false
      await discover(true)
    } while (refreshAgain)
    refreshing = false
  }
  function providerChanged(kind: ProfileKind, list: ManagedProfile[] | null, adapters: Builtins) {
    ++requests[kind]
    directory[kind] = list
    if (kind === 'tts') {
      builtin = list ? adapters : null
      void refreshSpeech()
    }
    loadSettings()
  }
  function openProviderManager(tab: ProfileKind, target: Target) {
    providerTarget = target
    providerManagerTab = tab
    providerManagerOpen = true
  }
  function chooseWriter(select: HTMLSelectElement) {
    const value = select.value
    if (value.startsWith('profile:') || value.startsWith('template:')) {
      select.value = llmEngine
      openProviderManager('llm', value.startsWith('profile:') ? {profile:value.slice(8)} : {template:value.slice(9)})
      return
    }
    values['llm.profile_id'] = ''
    set('llm.engine', value)
  }
  let backupBusy = $state(false)
  let backupError = $state('')
  const backupChoice = $derived(values['llm.backup_engine'] === 'custom' && values['llm.backup_profile_id']
    ? `profile:${values['llm.backup_profile_id']}:${values['llm.backup_model']}` : values['llm.backup_engine'] || 'none')
  async function chooseBackup(select: HTMLSelectElement) {
    const value = select.value
    select.value = backupChoice
    backupError = ''
    if (value.startsWith('template:')) {
      openProviderManager('llm', {template:value.slice(9)})
      return
    }
    if (value.startsWith('edit:')) {
      openProviderManager('llm', {profile:value.slice(5)})
      return
    }
    backupBusy = true
    const key = 'llm.backup_engine'
    try {
      await writes.get(key)
      if (value.startsWith('profile:')) {
        const [,id,...parts] = value.split(':')
        const model = parts.join(':')
        if (!id || !model) throw new Error('گزینهٔ جایگزین معتبر نیست')
        await selectProfile('llm', id, model, true)
        Object.assign(values, {[key]:'custom', 'llm.backup_profile_id':id, 'llm.backup_model':model})
        confirmed[key] = 'custom'
      } else {
        set(key, value)
        await writes.get(key)
      }
    } catch {
      backupError = 'انتخاب جایگزین تأیید نشد. اتصال و وجود مدل در فهرست سرویس را بررسی کنید.'
    } finally { backupBusy = false }
  }
  let musicStatus = $state<MusicStatus | null>(null)
  let musicImportUrl = $state('')
  let musicImportKind = $state<'intro' | 'outro'>('intro')
  let musicImportBusy = $state(false)
  let musicImportMsg = $state('')
  let musicImportError = $state('')
  let playingMusic = $state<'intro' | 'outro' | null>(null)
  let musicAudioEl: HTMLAudioElement | null = null

  function togglePlayMusic(kind: 'intro' | 'outro') {
    if (playingMusic === kind) {
      musicAudioEl?.pause()
      playingMusic = null
      return
    }
    if (musicAudioEl) {
      musicAudioEl.pause()
    }
    musicAudioEl = new Audio(`/music/${kind}.mp3?t=${Date.now()}`)
    musicAudioEl.onended = () => { playingMusic = null }
    musicAudioEl.onerror = () => { playingMusic = null }
    musicAudioEl.play().catch(() => { playingMusic = null })
    playingMusic = kind
  }

  async function doImportMusic() {
    if (!musicImportUrl.trim()) return
    musicImportBusy = true
    musicImportMsg = ''
    musicImportError = ''
    try {
      const res = await importMusicUrl(musicImportUrl.trim(), musicImportKind)
      musicImportMsg = `فایل ${res.kind}.mp3 دریافت شد (${res.duration} ثانیه)`
      musicImportUrl = ''
      musicStatus = await getMusicStatus()
    } catch (err: unknown) {
      musicImportError = err instanceof Error ? err.message : 'دریافت انجام نشد'
    } finally {
      musicImportBusy = false
    }
  }

  async function doResetMusic(kind: 'intro' | 'outro' | 'all' = 'all') {
    try {
      const res = await resetMusic(kind)
      musicStatus = res.status
      musicImportMsg = 'موسیقی پیش‌فرض بازگردانده شد'
      musicImportError = ''
      if (playingMusic) {
        musicAudioEl?.pause()
        playingMusic = null
      }
    } catch {
      musicImportError = 'بازنشانی انجام نشد'
    }
  }

  // Style groups, icons and docs come from GET /meta style_meta
  // (lib/styles.ts), with an offline fallback when /meta is unreachable.
  // Custom styles saved under /styles/custom merge in as group 'custom'.
  let customStyles = $state<CustomStyle[]>([])
  let customError = $state('')
  let showEditor = $state(false)
  let editingStyle = $state<CustomStyle | null>(null)
  let confirmDeleteId = $state<string | null>(null)
  let deleteBusy = $state(false)
  let confirmDeleteBtn = $state<HTMLButtonElement | null>(null)

  const mergedMeta = $derived(
    meta
      ? {
          ...meta,
          style_meta: [
            ...(meta.style_meta ?? []),
            ...customStyles
              .filter((s) => !(meta.style_meta ?? []).some((m) => m.id === s.id))
              .map((s) => ({ id: s.id, doc: s.doc || s.name, group: 'custom', icon: 'balanced', hosts: 'AB' }))
          ]
        }
      : meta
  )
  const styleGroups = $derived(buildStyleGroups(mergedMeta))
  const styleIcons = $derived(buildStyleIcons(mergedMeta))

  function categoryOfStyle(style: string): string {
    return categoryOf(style, mergedMeta)
  }

  const styleDocs = $derived(buildStyleDocs(mergedMeta))

  async function loadCustomStyles() {
    try {
      customStyles = await listCustomStyles()
      customError = ''
    } catch (err) {
      customError = err instanceof Error ? err.message.toLowerCase() : 'could not load your styles'
    }
  }

  function askDeleteStyle(id: string) {
    confirmDeleteId = id
    void tick().then(() => confirmDeleteBtn?.focus())
  }

  async function confirmDeleteStyle() {
    if (!confirmDeleteId || deleteBusy) return
    const id = confirmDeleteId
    confirmDeleteId = null
    deleteBusy = true
    try {
      await deleteCustomStyle(id)
      await loadCustomStyles()
    } catch (err) {
      customError = err instanceof Error ? err.message.toLowerCase() : 'could not delete the style'
    } finally {
      deleteBusy = false
    }
  }

  const feedXmlUrl = new URL(`${import.meta.env.VITE_API_BASE ?? ''}/feed.xml`, window.location.origin).href
  let copiedFeed = $state(false)
  async function copyFeed() {
    try {
      await navigator.clipboard.writeText(feedXmlUrl)
      copiedFeed = true
      setTimeout(() => (copiedFeed = false), 2000)
    } catch {
      copiedFeed = false
    }
  }

  function formatBytes(bytes: number): string {
    if (bytes === 0) return '0 B'
    const k = 1024
    const sizes = ['B', 'KB', 'MB', 'GB']
    const i = Math.floor(Math.log(bytes) / Math.log(k))
    return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i]
  }

  async function handlePurge() {
    if (purging) return
    purging = true
    purgeMsg = ''
    try {
      const res = await purgeStorage(360)
      storageStats = await getStorageStats()
      if (res.purged_count > 0) {
        purgeMsg = `با حذف ${res.purged_count} فایل، ${formatBytes(res.freed_bytes)} آزاد شد`
      } else {
        purgeMsg = 'فایل صوتی قدیمی‌تر از ۳۶۰ روز وجود ندارد'
      }
    } catch {
      purgeMsg = 'پاک‌سازی ناموفق بود'
    } finally {
      purging = false
    }
  }

  // key for legacy reasons: balanced/narration live flat, every other
  // style under script.style.* (see settings_store)
  function promptKey(mode: string): string {
    if (mode === 'script.balanced' || mode === 'script.narration') return mode
    return `script.style.${mode}`
  }

  function scrollToSection(id: string, immediate = false) {
    activeSection = id
    const selector = id === 'sec-script' ? 's-llm-engine' : id === 'sec-voice' ? 's-engine' : ''
    const el = document.getElementById(immediate && selector ? selector : id)
    if (el) {
      const nav = document.querySelector('.settings-nav') as HTMLElement | null
      const navHeight = nav ? nav.offsetHeight : 54
      const top = el.getBoundingClientRect().top + window.scrollY - navHeight - (immediate ? 80 : 16)
      const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches
      window.scrollTo({ top: Math.max(0, top), behavior: immediate || reduce ? 'instant' : 'smooth' })
    }
  }

  let nodeV4vLocked = $state(false)
  $effect(() => {
    if (!loaded || loadFailed) return
    let frame = 0
    function jump() {
      cancelAnimationFrame(frame)
      const id = location.hash === '#settings/writers' ? 'sec-script' : location.hash === '#settings/voices' ? 'sec-voice' : ''
      if (id) frame = requestAnimationFrame(() => scrollToSection(id, true))
    }
    jump()
    window.addEventListener('hashchange', jump)
    return () => {
      cancelAnimationFrame(frame)
      window.removeEventListener('hashchange', jump)
    }
  })
  let loadFailed = $state(false)
  let pending = $state(0)
  const writes = new Map<string, Promise<void>>()
  const refused = new Set<string>()
  let confirmed: Record<string, string> = {}

  $effect(() => {
    void getStorageStats().then((s) => (storageStats = s)).catch(() => {})
    void getMusicStatus().then((m) => (musicStatus = m)).catch(() => {})
    void loadDistribution()
    void loadCustomStyles()
    loadSettings()
    return () => clearTimeout(savedTimer)
  })

  let settingsVersion = 0
  function loadSettings() {
    const version = ++settingsVersion
    loadFailed = false
    getSettings()
      .then((s) => {
        if (version !== settingsVersion) return
        values = {
          ...s.settings,
          'voice.speed': s.settings['voice.speed'] ?? '1.0',
          'voice.gap_ms': s.settings['voice.gap_ms'] ?? '380',
          'music.enabled': s.settings['music.enabled'] ?? '1',
          'music.intro': s.settings['music.intro'] ?? '1',
          'music.outro': s.settings['music.outro'] ?? '1',
          'music.duck_db': s.settings['music.duck_db'] ?? '-12.0',
          'feed.creator.address': s.settings['feed.creator.address'] || 'cipherfox@rizful.com',
          'feed.creator.split': s.settings['feed.creator.split'] ?? '70',
          'feed.source.address': s.settings['feed.source.address'] ?? '',
          'feed.source.split': s.settings['feed.source.split'] ?? '20',
          'feed.app.address': s.settings['feed.app.address'] ?? '',
          'feed.app.split': s.settings['feed.app.split'] ?? '10',
          'watchlist.render_mode': s.settings['watchlist.render_mode'] ?? 'newest',
          'source.research_depth': s.settings['source.research_depth'] ?? 'direct',
          'source.max_sources': s.settings['source.max_sources'] ?? '10',
          'source.max_chars': s.settings['source.max_chars'] ?? 'auto',
          'tts.engine': s.settings['tts.engine'] ?? meta?.runtime?.tts_engine ?? 'qwen_tts',
          'llm.engine': s.settings['llm.engine'] ?? 'local',
          'llm.api_key': s.settings['llm.api_key'] ?? '',
          'llm.nim_api_key': s.settings['llm.nim_api_key'] ?? '',
          'llm.custom_base': s.settings['llm.custom_base'] ?? '',
          'llm.custom_model': s.settings['llm.custom_model'] ?? '',
          'show.name': s.settings['show.name'] ?? '',
          'show.author': s.settings['show.author'] ?? '',
          'show.description': s.settings['show.description'] ?? '',
          'show.category': s.settings['show.category'] ?? 'Technology',
          'player.default_speed': s.settings['player.default_speed'] ?? (typeof localStorage !== 'undefined' ? localStorage.getItem('vozonda_player_speed') : null) ?? '1.0',
          'player.default_text_size': s.settings['player.default_text_size'] ?? (typeof localStorage !== 'undefined' ? (localStorage.getItem('vozonda_pref_transcript_size') ?? localStorage.getItem('vozonda_text_size')) : null) ?? 'normal',
          'player.karaoke': s.settings['player.karaoke'] ?? (typeof localStorage !== 'undefined' ? (localStorage.getItem('vozonda_pref_karaoke') === 'false' ? '0' : '1') : null) ?? '1',
          'player.chapters': s.settings['player.chapters'] ?? (typeof localStorage !== 'undefined' ? (localStorage.getItem('vozonda_pref_transcript_chapters') === 'true' ? '1' : '0') : null) ?? '0',
          'player.autoscroll': s.settings['player.autoscroll'] ?? (typeof localStorage !== 'undefined' ? (localStorage.getItem('vozonda_pref_transcript_autoscroll') === 'false' ? 'free' : 'follow') : null) ?? 'follow',
          'player.boost_placement': s.settings['player.boost_placement'] ?? (typeof localStorage !== 'undefined' ? localStorage.getItem('vozonda_boost_variant') : null) ?? 'meta',
          'disclosure.ai_label': s.settings['disclosure.ai_label'] ?? '1',
          'script.review_default': s.settings['script.review_default'] ?? '0',
        }
        confirmed = { ...values }
        defaults = s.defaults ?? {}
        nodeV4vLocked = Boolean(s.node_v4v_locked)
        loaded = true
        llmApiKey = values['llm.api_key'] ?? ''
        llmCustomBase = values['llm.custom_base'] ?? ''
        llmCustomModel = values['llm.custom_model'] ?? ''
        void checkLlmStatus()
      })
      .catch(() => { if (version === settingsVersion) loadFailed = true })
  }

  let savedFlash = $state(false)
  // a value the server refused (validation): shown instead of "saved"
  let saveError = $state('')
  let savedTimer: ReturnType<typeof setTimeout> | undefined

  const API_BASE = import.meta.env.VITE_API_BASE ?? ''

  async function checkLlmStatus() {
    const engine = values['llm.engine'] ?? 'local'
    llmStatus = 'checking'
    void loadLlmModels(engine)
    void loadLlmModels(values['llm.backup_engine'] ?? '')
    try {
      const res = await probeLlm({
        engine,
        custom_base: values['llm.custom_base'] || llmCustomBase,
        custom_model: values['llm.custom_model'] || llmCustomModel,
        api_key: values['llm.api_key'] || llmApiKey,
      })
      llmProbe = res
      llmStatus = res.status === 'ok' ? 'ok' : res.status === 'none' ? 'unknown' : 'offline'
    } catch {
      llmStatus = 'offline'
      llmProbe = null
    }
  }

  // Podcasting 2.0 channel values per show (podcast:txt verify token, podcast:locked); the default show
  // uses show.<field> like its name, every other show show.<n>.<field>
  function p20Key(show: { slug: string; fixed?: boolean }, field: 'txt' | 'locked'): string {
    return show.fixed ? `show.${field}` : `show.${show.slug.replace(/^s/, '')}.${field}`
  }
  type TxtEntry = { purpose?: string; value?: string }
  function txtList(key: string): TxtEntry[] {
    try {
      const list: unknown = JSON.parse(values[key] || '[]')
      return Array.isArray(list) ? (list as TxtEntry[]) : []
    } catch {
      return [] // a broken value shows as empty; saving writes a valid list again
    }
  }
  function verifyToken(key: string): string {
    return txtList(key).find((e) => e.purpose === 'verify')?.value ?? ''
  }
  function setVerifyToken(key: string, token: string) {
    const rest = txtList(key).filter((e) => e.purpose !== 'verify')
    set(key, JSON.stringify(token.trim() ? [...rest, { purpose: 'verify', value: token.trim() }] : rest))
  }
  // podcast:guid of a feed, written once by the API under the feed's path (settings feed.guids)
  function feedGuid(feedUrl: string | undefined): string {
    if (!feedUrl) return ''
    try {
      const guids = JSON.parse(values['feed.guids'] || '{}') as Record<string, string>
      return guids[new URL(feedUrl).pathname] ?? ''
    } catch {
      return '' // no guid yet: it appears after the feed is first opened
    }
  }

  // podping.last: {url, at (unix s), status} of the newest announcement, written by the API
  const podpingLast = $derived.by(() => {
    try {
      const last = JSON.parse(values['podping.last'] || 'null') as { at?: number; status?: string | number } | null
      if (!last?.at) return ''
      return `${new Date(last.at * 1000).toLocaleString()}, ${last.status}`
    } catch {
      return '' // nothing recorded yet, or an unreadable value: no line
    }
  })

  function set(key: string, value: string) {
    values = { ...values, [key]: value }
    if (key === 'llm.api_key') llmApiKey = value
    if (key === 'llm.custom_base') llmCustomBase = value
    if (key === 'llm.custom_model') llmCustomModel = value
    // Keep writes in order per key, including rapid edits from sliders.
    pending++
    savedFlash = false
    const write = (writes.get(key) ?? Promise.resolve()).then(() => saveSetting(key, value)).then(() => {
      confirmed[key] = value
      if (key === 'llm.backup_engine') {
        values['llm.backup_profile_id'] = ''
        values['llm.backup_model'] = ''
      }
      refused.delete(key)
      rememberPlayer(key, value)
      if (writes.get(key) !== write) return
      if (['llm.engine', 'llm.nim_api_key', 'llm.nim_model', 'llm.opencode_models', 'llm.backup_engine'].includes(key)) void checkLlmStatus()
      savedFlash = true
      clearTimeout(savedTimer)
      savedTimer = setTimeout(() => (savedFlash = false), 2000)
    }).catch(() => {
      if (writes.get(key) !== write) return
      refused.add(key)
      const previous = confirmed[key] ?? ''
      values = { ...values, [key]: previous }
      if (key === 'llm.api_key') llmApiKey = previous
      if (key === 'llm.custom_base') llmCustomBase = previous
      if (key === 'llm.custom_model') llmCustomModel = previous
    }).finally(() => {
      if (writes.get(key) === write) writes.delete(key)
      pending--
      saveError = refused.size ? 'ذخیره نشد. مقدار قبلی نمایش داده می‌شود. اتصال و مقدار را بررسی کنید.' : ''
    })
    writes.set(key, write)
  }

  function rememberPlayer(key: string, value: string) {
    if (key === 'player.default_speed') {
      try { localStorage.setItem('vozonda_player_speed', value) } catch {}
    } else if (key === 'player.default_text_size') {
      try {
        localStorage.setItem('vozonda_text_size', value)
        localStorage.setItem('vozonda_pref_transcript_size', value)
      } catch {}
    } else if (key === 'player.karaoke') {
      try {
        localStorage.setItem('vozonda_karaoke', value)
        localStorage.setItem('vozonda_pref_karaoke', value === '1' ? 'true' : 'false')
      } catch {}
    } else if (key === 'player.chapters') {
      try {
        localStorage.setItem('vozonda_chapters', value)
        localStorage.setItem('vozonda_pref_transcript_chapters', value === '1' ? 'true' : 'false')
      } catch {}
    } else if (key === 'player.autoscroll') {
      try {
        localStorage.setItem('vozonda_autoscroll', value)
        localStorage.setItem('vozonda_pref_transcript_autoscroll', value === 'follow' ? 'true' : 'false')
      } catch {}
    } else if (key === 'player.boost_placement') {
      try { localStorage.setItem('vozonda_boost_variant', value) } catch {}
    }
  }

  // type alias for the show type used in distribution
  type DistShow = DistributionMeta['shows'][number]

  let dist = $state<DistributionMeta | null>(null)
  let distError = $state('')
  let reachBusy = $state<string | null>(null)
  let nostrStatus = $state<Record<string, NostrShowStatus>>({})
  let confirmNostr = $state<{ show: DistShow; target: ReachTarget } | null>(null)
  let confirmBtn = $state<HTMLButtonElement | null>(null)
  let nsecAsk = $state<string | null>(null)
  let nsecShown = $state<Record<string, string>>({})
  let copiedKey = $state('')
  let expandedShows = $state<Record<string, boolean>>({})

  const distShows = $derived((dist?.shows ?? []) as DistShow[])
  const anyFeed = $derived(distShows.some((s) => s.rss === '1'))

  async function loadDistribution() {
    try {
      dist = await getDistribution()
      distError = ''
      for (const s of distShows) {
        if (!s.fixed && s.nostr === '1') {
          nostrStatus = { ...nostrStatus, [s.slug]: await getNostrShowStatus(s.slug) }
        }
      }
    } catch (err) {
      distError = err instanceof Error ? err.message.toLowerCase() : 'could not load the distribution settings'
    }
  }

  // Set a show's three switches to the target ReachCard asks for (#56). Narrow first, open last, so a change
  // never exposes more than its end state: public off, nostr off, then rss, then public on, then nostr on.
  // Turning nostr on is confirmed first (public and hard to take back).
  async function applyReach(s: DistShow, t: ReachTarget, nostrConfirmed = false) {
    if (t.nostr && s.nostr !== '1' && !nostrConfirmed) {
      confirmNostr = { show: s, target: t }
      void tick().then(() => confirmBtn?.focus())
      return
    }
    confirmNostr = null
    distError = ''
    reachBusy = s.slug
    const isPublic = s.public === '1'
    try {
      if (!t.public && isPublic) await setShowPublic(s.slug, false)
      if (!t.nostr && s.nostr === '1') await setNostrPublish(s.slug, false)
      if ((s.rss === '1') !== t.rss) await setShowRss(s.slug, t.rss)
      if (t.public && !isPublic) await setShowPublic(s.slug, true)
      if (t.nostr && s.nostr !== '1') await setNostrPublish(s.slug, true, true)
    } catch (err) {
      distError = err instanceof Error ? err.message.toLowerCase() : 'could not change who can listen'
    } finally {
      await loadDistribution()
      reachBusy = null
    }
  }

  async function confirmPublish() {
    if (!confirmNostr) return
    const { show, target } = confirmNostr
    await applyReach(show, target, true)
  }

  async function saveShow(s: DistShow, patch: { name?: string; author?: string; category?: string; description?: string }) {
    const name = (patch.name ?? s.name).trim()
    if (!name) {
      distError = 'a show needs a name'
      return
    }
    try {
      await updateShow(s.slug, {
        name,
        author: patch.author ?? s.author ?? '',
        category: patch.category ?? s.category ?? '',
        description: patch.description ?? s.description ?? ''
      })
      await loadDistribution()
    } catch (err) {
      distError = err instanceof Error ? err.message.toLowerCase() : 'could not save the show'
    }
  }

  let creatingShow = $state(false)
  let showDirHelp = $state(false)
  let newShowName = $state('')
  let newShowAuthor = $state('')
  let newShowCategory = $state('')
  let newShowDesc = $state('')
  let newShowBusy = $state(false)
  let newShowError = $state('')

  async function doCreateShow() {
    const name = newShowName.trim()
    if (!name) {
      newShowError = 'a show needs a name'
      return
    }
    newShowBusy = true
    newShowError = ''
    try {
      await createShow({
        name,
        author: newShowAuthor.trim(),
        category: newShowCategory.trim(),
        description: newShowDesc.trim()
      })
      newShowName = ''
      newShowAuthor = ''
      newShowCategory = ''
      newShowDesc = ''
      creatingShow = false
      await loadDistribution()
    } catch (err) {
      newShowError = err instanceof Error ? err.message.toLowerCase() : 'could not create the show'
    } finally {
      newShowBusy = false
    }
  }

  let deleteShowAsk = $state<DistShow | null>(null)
  let deleteShowBusy = $state(false)

  async function confirmDeleteShow() {
    if (!deleteShowAsk) return
    const s = deleteShowAsk
    deleteShowBusy = true
    distError = ''
    try {
      await deleteShow(s.slug)
      deleteShowAsk = null
      await loadDistribution()
    } catch (err) {
      distError = err instanceof Error ? err.message.toLowerCase() : 'could not delete the show'
    } finally {
      deleteShowBusy = false
    }
  }

  async function revealNsec(slug: string) {
    nsecAsk = null
    try {
      const res = await exportNostrNsec(slug)
      nsecShown = { ...nsecShown, [slug]: res.nsec }
    } catch (err) {
      distError = err instanceof Error ? err.message.toLowerCase() : 'could not export the key'
    }
  }

  async function copyText(key: string, text: string) {
    try {
      await navigator.clipboard.writeText(text)
      copiedKey = key
      setTimeout(() => { if (copiedKey === key) copiedKey = '' }, 1600)
    } catch {}
  }

  // relay and server lists: stored comma separated, edited one per line
  function asLines(v: string | undefined): string {
    return (v ?? '').split(/[,\n]+/).map((u) => u.trim()).filter(Boolean).join('\n')
  }
  function listError(v: string, prefix: string): string {
    const bad = v.split(/[,\n]+/).map((u) => u.trim()).filter(Boolean).find((u) => !u.startsWith(prefix))
    return bad ? `"${bad}" must start with ${prefix}` : ''
  }
  let relayError = $state('')
  let blossomError = $state('')
  function setList(key: string, text: string, prefix: string) {
    const err = listError(text, prefix)
    if (key === 'nostr.relays') relayError = err
    else blossomError = err
    if (!err) set(key, text.split(/[,\n]+/).map((u) => u.trim()).filter(Boolean).join(', '))
  }

  function resetSection(keys: string[]) {
    for (const k of keys) {
      const d = defaults[k]
      if (d !== undefined && d !== values[k]) set(k, d)
    }
  }

  const creatorSplit = $derived(Number(values['feed.creator.split'] ?? 70))
  const sourceSplit = $derived(Number(values['feed.source.split'] ?? 20))
  const appSplit = $derived(Number(values['feed.app.split'] ?? 10))

  const llmEngine = $derived(values['llm.engine'] ?? 'local')
  const namedWriter = $derived(llmEngine === 'custom' && !!values['llm.profile_id'])
  const showLlmConfig = $derived(llmEngine === 'claude' || (llmEngine === 'custom' && !namedWriter))

  const ttsOptions = $derived.by(() => {
    const list = providers?.providers ?? []
    const filtered = list.filter((p) => p.id !== 'local' && p.id !== 'qwen_vllm')
    return filtered
  })
  // native options cannot wrap: the list shows the short name, the full
  // description and licence of the chosen engine sit under the select
  function engineName(label: string): string {
    const i = label.indexOf(' (')
    return i > 0 ? label.slice(0, i) : label
  }
  const TTS_GROUPS = [
    { location: 'local', label: 'محلی · روی همین دستگاه' },
    { location: 'cloud', label: 'ابری · متن برای سرویس ارسال می‌شود' },
  ] as const
  const selectedEngineId = $derived(values['tts.engine'] ?? 'qwen_tts')
  const selectedEngine = $derived(ttsOptions.find((e) => e.id === selectedEngineId) ?? null)
  const badgeText = (badge: string) => badge.replace(/local /gi, 'محلی ').replace(/cloud/gi, 'ابری')

  function applySplitPreset(creator: number, source: number, app: number) {
    set('feed.creator.split', String(creator))
    set('feed.source.split', String(source))
    set('feed.app.split', String(app))
  }

  function updateSplit(target: 'creator' | 'source' | 'app', valStr: string) {
    const val = Math.max(0, Math.min(100, Math.round(Number(valStr) || 0)))
    let c = creatorSplit
    let s = sourceSplit
    let a = appSplit

    if (target === 'source') {
      s = val
      if (s + a > 100) a = 100 - s
      c = Math.max(0, 100 - s - a)
    } else if (target === 'app') {
      a = val
      if (a + s > 100) s = 100 - a
      c = Math.max(0, 100 - s - a)
    } else if (target === 'creator') {
      c = val
      const remaining = 100 - c
      if (remaining <= 0) {
        s = 0
        a = 0
        c = 100
      } else {
        const totalOther = s + a
        if (totalOther > 0) {
          s = Math.round((s / totalOther) * remaining)
          a = remaining - s
        } else {
          a = remaining
        }
      }
    }

    set('feed.creator.split', String(c))
    set('feed.source.split', String(s))
    set('feed.app.split', String(a))
  }

  const speed = $derived(Number(values['voice.speed'] ?? 1))
  const duckDb = $derived(Number(values['music.duck_db'] ?? -12))
  // source tray (VOZONDA-TRAY-SETTINGS): the budget readout comes from /meta,
  // the override lives in source.max_chars ('auto' or a char count)
  const trayCharsRaw = $derived(((values['source.max_chars'] ?? 'auto').trim() || 'auto').toLowerCase())
  const trayCharsAuto = $derived(trayCharsRaw === 'auto')
  const trayBudgetChars = $derived(meta?.limits?.max_source_chars ?? meta?.max_source_chars ?? 180000)
  const trayMaxSources = $derived(meta?.limits?.max_sources ?? meta?.max_sources ?? 10)
  function formatKChars(n: number): string {
    return n >= 1000 ? `${Math.round(n / 1000)}k` : `${n}`
  }
  function chooseTrayCharsCustom() {
    if (trayCharsAuto) set('source.max_chars', String(trayBudgetChars))
  }
  // an empty stored prompt means 'use the built-in' (the pipeline falls back the same way);
  // '??' kept an emptied box empty and hid the default (script.balanced was saved as '')
  const promptValue = $derived(values[promptKey(promptMode)] || defaults[promptKey(promptMode)] || '')

  let activeSection = $state('sec-sources')

  $effect(() => {
    if (!loaded) return
    const sections = ['sec-sources', 'sec-script', 'sec-voice', 'sec-shows', 'sec-player', 'sec-system']
    let ticking = false

    const updateActiveSection = () => {
      const nav = document.querySelector('.settings-nav') as HTMLElement | null
      const navOffset = (nav ? nav.offsetHeight : 54) + 30
      const scrollPos = window.scrollY + navOffset

      const last = sections[sections.length - 1]
      if (last && window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 60) {
        activeSection = last
        return
      }

      let current = sections[0] ?? 'sec-sources'
      for (const id of sections) {
        const el = document.getElementById(id)
        if (el) {
          const top = el.getBoundingClientRect().top + window.scrollY
          if (scrollPos >= top) {
            current = id
          }
        }
      }
      activeSection = current
    }

    const onScroll = () => {
      if (!ticking) {
        requestAnimationFrame(() => {
          updateActiveSection()
          ticking = false
        })
        ticking = true
      }
    }

    window.addEventListener('scroll', onScroll, { passive: true })
    updateActiveSection()

    return () => {
      window.removeEventListener('scroll', onScroll)
    }
  })
</script>

<div class="settings-screen">
  <div class="settings-head">
    <button class="back mono" disabled={pending > 0} onclick={onback} aria-label="بازگشت به ساخت">
      <Icon name="back" size={13} /> بازگشت
    </button>
    <p class="mono save-note" class:ok={savedFlash} class:err={!!saveError} role="status" aria-live="polite">
      {saveError || (pending ? 'در حال ذخیره…' : savedFlash ? 'ذخیره شد' : loaded ? 'تغییرات خودکار ذخیره می‌شوند' : '')}
    </p>
  </div>

  {#if loadFailed}
    <p role="alert">دریافت تنظیمات ممکن نشد. اتصال به سرور را بررسی کنید.</p>
    <button type="button" class="link mono" onclick={loadSettings}>تلاش دوباره</button>
  {/if}
  {#if !loaded}
    {#if !loadFailed}<p class="mono note">در حال بارگیری…</p>{/if}
  {:else}
    <!-- Top Anchor Navigation Bar -->
    <nav class="settings-nav mono" aria-label="بخش‌های تنظیمات">
      <button
        type="button"
        class="nav-pill"
        class:active={activeSection === 'sec-sources'}
        onclick={() => scrollToSection('sec-sources')}
      >
        <Icon name="source" size={16} /> منابع
      </button>
      <button
        type="button"
        class="nav-pill"
        class:active={activeSection === 'sec-script'}
        onclick={() => scrollToSection('sec-script')}
      >
        <Icon name="prompts" size={16} /> متن
      </button>
      <button
        type="button"
        class="nav-pill"
        class:active={activeSection === 'sec-voice'}
        onclick={() => scrollToSection('sec-voice')}
      >
        <Icon name="voices" size={16} /> گویندگی
      </button>
      <button
        type="button"
        class="nav-pill"
        class:active={activeSection === 'sec-shows'}
        onclick={() => scrollToSection('sec-shows')}
      >
        <Icon name="share" size={16} /> برنامه‌ها
      </button>
      <button
        type="button"
        class="nav-pill"
        class:active={activeSection === 'sec-player'}
        onclick={() => scrollToSection('sec-player')}
      >
        <Icon name="playtri" size={16} /> پخش
      </button>
      <button
        type="button"
        class="nav-pill"
        class:active={activeSection === 'sec-system'}
        onclick={() => scrollToSection('sec-system')}
      >
        <Icon name="storage" size={16} /> سیستم
      </button>
    </nav>
    <div class="provider-links mono">
      <a href="#settings/writers" onclick={() => { if (location.hash === '#settings/writers') scrollToSection('sec-script', true) }}><Icon name="brain" size={18} /> نویسندگان هوش مصنوعی</a>
      <a href="#settings/voices" onclick={() => { if (location.hash === '#settings/voices') scrollToSection('sec-voice', true) }}><Icon name="voices" size={18} /> سرویس‌های صوتی ابری</a>
    </div>
    <!-- SECTION 1: SOURCES (how articles are gathered and watched) -->
    <div id="sec-sources" class="settings-group">
      <div class="group-title mono">
        <span class="group-kicker">// 01</span>
        <h2>منابع</h2>
      </div>
      <p class="help group-help">شیوهٔ خواندن و پردازش منابع</p>

      <section aria-labelledby="research-h">
        <div class="sec-head">
          <h3 id="research-h" class="mono"><Icon name="brain" size={18} /> عمق پژوهش</h3>
          <button class="link mono" onclick={() => resetSection(['source.research_depth'])}>بازنشانی</button>
        </div>
        <div class="opt">
          <label class="lab mono" for="s-depth">بررسی منابع</label>
          <select
            id="s-depth"
            class="mono"
            value={values['source.research_depth'] ?? 'direct'}
            onchange={(e) => set('source.research_depth', e.currentTarget.value)}
          >
            <option value="direct">مستقیم (فقط متن مقاله)</option>
            <option value="deep-page">عمیق (فصل‌ها و صفحات داخلی)</option>
            <option value="fact-check">راستی‌آزمایی (منابع و پژوهش‌ها)</option>
            <option value="contrast">مقایسه (دیدگاه‌های مخالف)</option>
          </select>
        </div>
        <div class="engine-detail mono" aria-live="polite">
          {#if (values['source.research_depth'] ?? 'direct') === 'direct'}
            <div class="detail-badge"><span class="badge-tag">تک‌مرحله‌ای</span> · سریع‌ترین</div>
            <p class="detail-body">
              فقط مقالهٔ اصلی بررسی می‌شود. نویسندهٔ هوش مصنوعی همچنان متن پادکست را می‌نویسد.
              برای تبدیل متن خودتان به صدا بدون بازنویسی، در صفحهٔ ساخت «خوانش عین متن» را انتخاب کنید.
            </p>
          {:else if values['source.research_depth'] === 'deep-page'}
            <div class="detail-badge"><span class="badge-tag">بررسی چندسطحی</span> · صفحات داخلی</div>
            <p class="detail-body">
              حداکثر دو فصل یا صفحهٔ داخلی مرتبط را نیز می‌خواند.
            </p>
          {:else if values['source.research_depth'] === 'fact-check'}
            <div class="detail-badge"><span class="badge-tag">گسترش منابع</span> · ارجاعات اصلی</div>
            <p class="detail-body">
              منابع و پژوهش‌های پیوندشده را بررسی می‌کند.
            </p>
          {:else}
            <div class="detail-badge"><span class="badge-tag">مناظره</span> · دیدگاه‌های متفاوت</div>
            <p class="detail-body">
              پرسش‌های انتقادی و استدلال‌های مخالف را مطرح می‌کند.
            </p>
          {/if}
        </div>
      </section>

      <section aria-labelledby="tray-h">
        <div class="sec-head">
          <h3 id="tray-h" class="mono"><Icon name="source" size={18} /> سبد منابع</h3>
          <button class="link mono" onclick={() => resetSection(['source.max_sources', 'source.max_chars'])}>بازنشانی</button>
        </div>
        <div class="opt">
          <label class="lab mono" for="s-tray-max">حداکثر منابع هر قسمت</label>
          <input
            id="s-tray-max"
            class="mono text-in"
            type="number"
            min="2"
            max="50"
            step="1"
            value={values['source.max_sources'] ?? '10'}
            onchange={(e) => set('source.max_sources', e.currentTarget.value)}
          />
          <p class="help">تعداد منابع در هر قسمت (۲ تا ۵؛ {trayMaxSources} در حال حاضر).</p>
        </div>
        <div class="opt">
          <div class="ctl-row">
            <label class="lab mono" for="s-tray-chars">حداکثر طول منبع</label>
            <span class="mono readout">{trayCharsAuto ? `خودکار · ${formatKChars(trayBudgetChars)} نویسه` : 'دلخواه'}</span>
          </div>
          <div id="s-tray-chars" class="seg" role="radiogroup" aria-label="حداکثر طول منبع">
            <button
              type="button"
              role="radio"
              aria-label="خودکار"
              aria-checked={trayCharsAuto}
              class:sel={trayCharsAuto}
              onclick={() => set('source.max_chars', 'auto')}
            >
              خودکار
            </button>
            <button
              type="button"
              role="radio"
              aria-label="دلخواه"
              aria-checked={!trayCharsAuto}
              class:sel={!trayCharsAuto}
              onclick={() => chooseTrayCharsCustom()}
            >
              دلخواه
            </button>
          </div>
          {#if trayCharsAuto}
            <p class="help">خودکار · {formatKChars(trayBudgetChars)} نویسه بر اساس مدل نویسنده؛ متن بلندتر کوتاه می‌شود.</p>
          {:else}
            <label class="lab mono" for="s-tray-chars-custom">طول دلخواه به نویسه</label>
            <input
              id="s-tray-chars-custom"
              class="mono text-in"
              type="number"
              min="10000"
              max="2000000"
              step="1000"
              value={values['source.max_chars'] ?? String(trayBudgetChars)}
              onchange={(e) => set('source.max_chars', e.currentTarget.value)}
            />
            <p class="help">برای هر منبع از ۱۰ هزار تا ۲ میلیون نویسه.</p>
          {/if}
        </div>
      </section>

      <section aria-labelledby="watchlist-h">
        <div class="sec-head">
          <h3 id="watchlist-h" class="mono"><Icon name="rss" size={18} /> پایش خودکار خوراک</h3>
          <button class="link mono" onclick={() => resetSection(['watchlist.render_mode'])}>بازنشانی</button>
        </div>
        <div class="opt">
          <label class="lab mono" for="s-wl-mode">سیاست ساخت</label>
          <select
            id="s-wl-mode"
            class="mono"
            value={values['watchlist.render_mode'] ?? 'newest'}
            onchange={(e) => set('watchlist.render_mode', e.currentTarget.value)}
          >
            <option value="newest">فقط تازه‌ترین (یک مورد در هر بررسی)</option>
            <option value="catchup">جبران عقب‌ماندگی (تا سه مورد)</option>
          </select>
        </div>
        <p class="help">
          گزینهٔ تازه‌ترین از پر شدن صف جلوگیری می‌کند.
        </p>
      </section>
    </div>

    <!-- SECTION 2: SCRIPT (the writing model first, then how it writes) -->
    <div id="sec-script" class="settings-group">
      <div class="group-title mono">
        <span class="group-kicker">// 02</span>
        <h2>متن</h2>
      </div>

      <section aria-labelledby="llm-h">
        <div class="sec-head">
          <h3 id="llm-h" class="mono"><Icon name="brain" size={18} /> موتور نگارش</h3>
          <button class="link mono" onclick={() => resetSection(['llm.engine', 'llm.backup_engine'])}>بازنشانی</button>
        </div>
        <div class="opt">
          <label class="lab mono" for="s-llm-engine">انتخاب نویسنده</label>
          <p class="help">برای نویسندگان ذخیره‌شده، پس از تعیین مدل «انتخاب» را بزنید. انتخاب الگو فقط فرم افزودن را باز می‌کند.</p>
          <select
            id="s-llm-engine"
            class="mono"
            value={values['llm.engine'] ?? 'local'}
            onchange={(e) => chooseWriter(e.currentTarget)}
          >
            {#if directory.llm?.length}
              <optgroup label="نویسندگان ذخیره‌شده · انتخاب مدل">
                {#each directory.llm as p (p.id)}
                  <option value={'profile:' + p.id}>{p.name} · {p.models.length} مدل</option>
                {/each}
              </optgroup>
            {/if}
            <optgroup label="افزودن با کلید خودتان">
              {#each templates as [label]}<option value={'template:' + label}>{label}</option>{/each}
            </optgroup>
            <optgroup label="محلی · روی همین دستگاه">
              <option value="local">مدل محلی (VOZONDA_LLM_BASE)</option>
            </optgroup>
            <optgroup label="ابری · ارسال متن به سرویس">
              <option value="kimi_nim">مدل انویدیا NIM</option>
              <option value="opencode">مدل‌های OpenCode از خط فرمان</option>
              <option value="claude">کلود (رابط آنتروپیک)</option>
              <option value="custom">{namedWriter ? values['llm.profile_label'] : 'سرویس سازگار با OpenAI'}</option>
            </optgroup>
            <option value="none">بدون مدل زبانی</option>
          </select>
          {#if llmEngine === 'kimi_nim' || llmEngine === 'opencode' || llmEngine === 'claude' || llmEngine === 'custom'}
            <p class="help" role="note">در حالت ابری، متن منابع هر قسمت برای سرویس انتخابی ارسال می‌شود.</p>
          {/if}
          <ProviderDirectory kind="llm" profiles={directory.llm} active={namedWriter ? values['llm.profile_id'] : ''}
            open={target => openProviderManager('llm', target)} retry={() => loadDirectory('llm')} />
        </div>
        <div class="opt">
          <label class="lab mono" for="s-llm-backup">نویسندهٔ جایگزین</label>
          <select
            id="s-llm-backup"
            class="mono"
            value={backupChoice} disabled={backupBusy}
            onchange={(e) => void chooseBackup(e.currentTarget)}
          >
            <option value="none">هیچ‌کدام</option>
            {#each directory.llm ?? [] as p (p.id)}
              <optgroup label={p.name}>
                {#each p.models as m}
                  <option value={'profile:' + p.id + ':' + m.id} disabled={p.id === values['llm.profile_id'] && m.id === p.selected}>{p.name} · {m.id}</option>
                {:else}
                  <option value={'edit:' + p.id}>{p.name} · افزودن مدل</option>
                {/each}
              </optgroup>
            {/each}
            <optgroup label="افزودن سرویس برای جایگزین">
              {#each templates as [label]}<option value={'template:' + label}>{label}</option>{/each}
            </optgroup>
            <optgroup label="local · runs on this machine">
              <option value="local">مدل محلی</option>
            </optgroup>
            <optgroup label="cloud · source text leaves this machine">
              <option value="kimi_nim">NVIDIA NIM</option>
              <option value="opencode">OpenCode</option>
              <option value="claude">کلود (رابط آنتروپیک)</option>
              <option value="custom">سرویس سازگار با OpenAI</option>
            </optgroup>
          </select>
          {#if backupError}<p role="alert">{backupError}</p>{/if}
          <p class="help">اگر نویسندهٔ اصلی شکست بخورد، جایگزین به کار می‌رود. انتخاب سرویس ابری به معنی ارسال متن به آن است. برای سرویس تازه، ابتدا آن را ذخیره کنید و سپس مدل را همین‌جا برگزینید.</p>
        </div>
        {#if showLlmConfig}
          <div class="opt">
            <label class="lab mono" for="s-llm-api-key">کلید دسترسی</label>
            <input
              id="s-llm-api-key"
              class="mono text-in"
              type="password"
              placeholder="کلید یا متغیر ANTHROPIC_API_KEY"
              value={llmApiKey}
              oninput={(e) => set('llm.api_key', e.currentTarget.value)}
            />
            <p class="help">می‌توانید کلید را در فایل تنظیمات محیطی نگه دارید.</p>
          </div>
          <div class="opt">
            <label class="lab mono" for="s-llm-model">مدل</label>
            <input
              id="s-llm-model"
              class="mono text-in"
              type="text"
              placeholder={llmEngine === 'claude' ? 'claude-model-id' : 'model-name'}
              value={llmCustomModel}
              oninput={(e) => set('llm.custom_model', e.currentTarget.value)}
            />
            <p class="help">شناسهٔ مدل دلخواه برای {llmEngine === 'claude' ? 'Claude API' : 'سرویس سازگار با OpenAI'}</p>
          </div>
        {/if}
        {#if llmEngine === 'kimi_nim'}
          <div class="opt">
            <label class="lab mono" for="s-llm-nim-key">کلید انویدیا</label>
            <input
              id="s-llm-nim-key"
              class="mono text-in"
              type="password"
              placeholder="کلید یا متغیر VOZONDA_NIM_API_KEY"
              value={values['llm.nim_api_key'] ?? ''}
              onchange={(e) => set('llm.nim_api_key', e.currentTarget.value)}
            />
            <p class="help">کلید را از سایت انویدیا بگیرید.</p>
          </div>
        {/if}
        {#if llmEngine === 'kimi_nim' || values['llm.backup_engine'] === 'kimi_nim'}
          <div class="opt">
            <label class="lab mono" for="s-llm-nim-model">مدل انویدیا</label>
            <input
              id="s-llm-nim-model"
              class="mono text-in"
              type="text"
              list="nim-models"
              placeholder="شناسه به شکل vendor/model"
              value={values['llm.nim_model'] ?? ''}
              onchange={(e) => set('llm.nim_model', e.currentTarget.value)}
            />
            <datalist id="nim-models">
              {#each llmModels['kimi_nim'] ?? [] as m (m)}<option value={m}></option>{/each}
            </datalist>
            <p class="help">{(llmModels['kimi_nim'] ?? []).length ? `${(llmModels['kimi_nim'] ?? []).length} models offered by NIM right now` : 'the list of offered models loads once a NIM key is set'}</p>
          </div>
        {/if}
        {#if llmEngine === 'opencode' || values['llm.backup_engine'] === 'opencode'}
          <div class="opt">
            <label class="lab mono" for="s-llm-opencode-models">مدل‌های OpenCode</label>
            <input
              id="s-llm-opencode-models"
              class="mono text-in"
              dir="ltr"
              type="text"
              placeholder="opencode/model-a, opencode/model-b"
              value={values['llm.opencode_models'] ?? ''}
              onchange={(e) => set('llm.opencode_models', e.currentTarget.value)}
            />
            <p class="help">مدل‌ها به‌ترتیب فهرست امتحان می‌شوند. نمایش مدل به معنی موفقیت تولید نیست. استفاده از بعضی مدل‌ها هزینه دارد.</p>
            <button class="link" type="button" disabled={loadingModels.opencode} onclick={() => loadLlmModels('opencode', true)}>دریافت دوبارهٔ فهرست مدل‌ها</button>
            {#if loadingModels.opencode}
              <p class="help" role="status">در حال دریافت مدل‌ها…</p>
            {:else if llmModels.opencode?.length}
              <label class="lab" for="s-opencode-search">جست‌وجوی سرویس یا مدل</label>
              <input id="s-opencode-search" class="mono text-in" type="search" dir="ltr" bind:value={modelSearch} oninput={() => modelLimit = modelPageSize} />
              <p class="help" role="status">{matches.length ? `${Math.min(matches.length, modelLimit)} از ${matches.length} مدل` : 'مدلی پیدا نشد.'}</p>
              <div class="model-chips" dir="ltr">
                {#each matches.slice(0, modelLimit) as m (m)}
                  <button type="button" class="mono model-chip" onclick={() => addOpencodeModel(m)}>+ {m}</button>
                {/each}
              </div>
              {#if matches.length > modelLimit}
                <button type="button" class="link" onclick={() => modelLimit += modelPageSize}>نمایش مدل‌های بیشتر</button>
              {/if}
            {:else if llmModels.opencode}
              <p class="help" role="status">فهرستی دریافت نشد. نصب و تنظیمات ابزار خط فرمان OpenCode را روی سرور بررسی کنید.</p>
            {/if}
          </div>
        {/if}
        {#if llmEngine === 'custom' && !namedWriter}
          <div class="opt">
            <label class="lab mono" for="s-llm-custom-base">نشانی پایهٔ دلخواه</label>
            <input
              id="s-llm-custom-base"
              class="mono text-in"
              type="text"
              placeholder="https://api.openai.com/v1"
              value={llmCustomBase}
              oninput={(e) => set('llm.custom_base', e.currentTarget.value)}
            />
          </div>
        {/if}
        <div class="engine-detail mono" aria-live="polite">
          {#if llmProbe && llmProbe.status === 'ok'}
            {#if llmProbe.location === 'cloud'}
              <div class="detail-badge"><span class="badge-tag">ابری</span> · {llmProbe.badge ?? llmProbe.label}</div>
            {:else}
              <div class="detail-badge"><span class="badge-tag">پردازندهٔ گرافیکی محلی</span> · {llmProbe.badge ? llmProbe.badge.replace(/^Local GPU · /, '') : 'vLLM'}</div>
            {/if}
            <p class="detail-body">
              {llmProbe.summary || `${llmProbe.root || llmProbe.model_id} via your endpoint.`}
            </p>
            {#if llmProbe.best_for}
              <p class="detail-body note">
                مناسب برای: {llmProbe.best_for}
              </p>
            {/if}
          {:else if llmEngine === 'local'}
            <div class="detail-badge"><span class="badge-tag">محلی</span> · روی میزبان شما</div>
            <p class="detail-body">
              نشانی سازگار با OpenAI در تنظیمات محیطی شما.
            </p>
            <p class="detail-body note">
              مناسب برای نگارش خصوصی روی دستگاه شما.
            </p>
          {:else if llmEngine === 'kimi_nim'}
            <div class="detail-badge"><span class="badge-tag">ابری</span> · {llmProbe?.badge ?? 'NVIDIA NIM'}</div>
            <p class="detail-body">{llmProbe?.summary ?? 'A chat model on the NVIDIA NIM API.'}</p>
            <p class="detail-body note">{llmProbe?.note ?? 'Add an NVIDIA NIM key and a model below.'}</p>
          {:else if llmEngine === 'opencode'}
            <div class="detail-badge"><span class="badge-tag">ابری</span> · OpenCode</div>
            <p class="detail-body">ابزار خط فرمان OpenCode متن منابع را برای سرویس‌های انتخابی می‌فرستد.</p>
            <p class="detail-body note">{llmStatus === 'ok' ? 'ابزار و فهرست مدل‌ها تنظیم شده‌اند.' : llmStatus === 'checking' ? 'در حال بررسی تنظیمات…' : 'نصب ابزار و انتخاب مدل را بررسی کنید.'}</p>
          {:else if llmEngine === 'claude'}
            <div class="detail-badge"><span class="badge-tag">رابط آنتروپیک</span> · کلود</div>
            <p class="detail-body">
              نگارش ابری با سرویس آنتروپیک.
            </p>
            <p class="detail-body note">
              مناسب برای نگارش در صورت نبود مدل محلی.
            </p>
          {:else if llmEngine === 'custom'}
            <div class="detail-badge"><span class="badge-tag">نشانی دلخواه</span> · سازگار با OpenAI</div>
            <p class="detail-body">
              اتصال به سرویس سازگار با رابط OpenAI
            </p>
            <p class="detail-body note">
              مناسب برای اتصال به سرویس‌های دیگر.
            </p>
          {:else}
            <div class="detail-badge"><span class="badge-tag">غیرفعال</span> · بدون مدل</div>
            <p class="detail-body">
              امکانات وابسته به نویسنده در دسترس نیستند.
            </p>
            <p class="detail-body note">
              برای نگارش، یک موتور انتخاب کنید.
            </p>
          {/if}
          <div class="llm-status" class:checking={llmStatus === 'checking'} class:ok={llmStatus === 'ok'} class:offline={llmStatus === 'offline'} class:unknown={llmStatus === 'unknown'}>
            <span class="status-dot"></span>
            <span class="status-text">
              {#if llmStatus === 'checking'}در حال بررسی…
              {:else if llmStatus === 'ok'}در دسترس ({llmProbe?.root || llmProbe?.model_id || 'your endpoint'})
              {:else if llmStatus === 'offline'}قطع
              {:else}نامشخص
              {/if}
            </span>
          </div>
        </div>
      </section>

      <section class="style-section {selectedStyle ? 'g-' + categoryOfStyle(selectedStyle) : ''}" aria-labelledby="styles-h">
        <div class="sec-head">
          <h3 id="styles-h" class="mono"><Icon name="prompts" size={18} /> شخصیت‌ها و دستورهای سبک</h3>
          <button class="link mono" onclick={() => resetSection([promptKey(promptMode)])}>بازنشانی</button>
        </div>
        <p class="help">
          لحن، واژگان و قواعد گفت‌وگو
        </p>
        {#each styleGroups as group (group.key)}
          <div class="style-group g-{group.key}">
            <span class="group-label mono" title="دسته">{group.label}</span>
            <div class="seg seg-wrap" role="radiogroup" aria-label="سبک: {group.label}">
              {#each group.styles as s (s)}
                <button
                  type="button"
                  role="radio"
                  aria-checked={selectedStyle === s}
                  class:sel={selectedStyle === s}
                  onclick={() => {
                    selectedStyle = s
                    promptMode = s === 'balanced' ? 'script.balanced' : s
                  }}
                >{styleName(s)}</button>
              {/each}
            </div>
          </div>
        {/each}
        <div class="style-group g-solo">
          <span class="group-label mono">تک‌نفره</span>
          <div class="seg" role="radiogroup" aria-label="روایت تک‌نفره">
            <button
              type="button"
              role="radio"
              aria-checked={selectedStyle === 'narration'}
              class:sel={selectedStyle === 'narration'}
              onclick={() => {
                selectedStyle = 'narration'
                promptMode = 'script.narration'
              }}
            >روایت · یک راوی</button>
          </div>
        </div>

        {#if selectedStyle && selectedStyle !== 'narration'}
          {#key selectedStyle}
            <div class="styledoc-box" role="note">
              <Icon name={styleIcons[selectedStyle] ?? 'balanced'} size={27} />
              <p class="styledoc-text">
                {styleDocs[selectedStyle] ?? ''}
              </p>
            </div>
          {/key}
        {/if}

        <div class="opt" style="margin-top: var(--space-3);">
          <div class="ctl-row">
            <label class="lab mono" for="p-key">دستور دلخواه</label>
            <span class="mono readout key-readout">{promptKey(promptMode)}</span>
          </div>
          <textarea
            id="p-key"
            class="mono prompt-box"
            rows="12"
            spellcheck="false"
            aria-label={`دستور دلخواه برای ${promptMode}`}
            value={promptValue}
            oninput={(e) => set(promptKey(promptMode), e.currentTarget.value)}
          ></textarea>
        </div>
      </section>

      <section aria-labelledby="custom-styles-h">
        <div class="sec-head">
          <h3 id="custom-styles-h" class="mono"><Icon name="prompts" size={18} /> سبک‌های شما</h3>
          {#if !showEditor}
            <button type="button" class="link mono" onclick={() => { editingStyle = null; showEditor = true }}>سبک تازه</button>
          {/if}
        </div>
        <p class="help">
          برای شخصیت‌های خود ریتم و نام انتخاب کنید.
        </p>
        {#if customError}
          <p class="mono help err" role="alert">{customError}</p>
        {/if}
        {#if customStyles.length === 0 && !showEditor}
          <p class="help">هنوز سبکی نساخته‌اید. دکمهٔ سبک تازه را بزنید.</p>
        {/if}
        {#each customStyles as s (s.id)}
          <div class="opt custom-row">
            <div class="ctl-row">
              <span class="lab mono custom-name">{s.name}</span>
              <span class="mono readout">{s.rhythm_type.replace(/_/g, ' ')}</span>
            </div>
            {#if s.doc}
              <p class="help">{s.doc}</p>
            {/if}
            <div class="custom-actions">
              <button
                type="button"
                class="link mono"
                onclick={() => { editingStyle = s; showEditor = true; confirmDeleteId = null }}
                aria-label={`ویرایش سبک ${s.name}`}
              >ویرایش</button>
              <button
                type="button"
                class="link mono"
                onclick={() => askDeleteStyle(s.id)}
                aria-label={`حذف سبک ${s.name}`}
              >حذف</button>
            </div>
            {#if confirmDeleteId === s.id}
              <div
                class="confirm-box"
                role="dialog"
                aria-modal="false"
                aria-labelledby={`confirm-del-${s.id}`}
                tabindex="-1"
                onkeydown={(e) => { if (e.key === 'Escape') confirmDeleteId = null }}
              >
                <p id={`confirm-del-${s.id}`} class="mono confirm-title">حذف {s.name}?</p>
                <p class="help">صدای قسمت‌های قبلی حفظ می‌شود.</p>
                <div class="confirm-actions">
                  <button type="button" class="probe-btn mono active" bind:this={confirmDeleteBtn} disabled={deleteBusy} onclick={() => void confirmDeleteStyle()}>حذف سبک</button>
                  <button type="button" class="link mono" onclick={() => (confirmDeleteId = null)}>انصراف</button>
                </div>
              </div>
            {/if}
          </div>
        {/each}
        {#if showEditor}
          <CustomStyleEditor
            editing={editingStyle}
            onclose={() => { showEditor = false; editingStyle = null }}
            onsaved={() => { showEditor = false; editingStyle = null; void loadCustomStyles() }}
          />
        {/if}
      </section>

      <section aria-labelledby="dialog-tuning-h">
        <div class="sec-head">
          <h3 id="dialog-tuning-h" class="mono"><Icon name="prompts" size={18} /> دستورهای نگارش و گفت‌وگو</h3>
          <button class="link mono" onclick={() => resetSection(['script.use_names', 'script.intro_hook', 'script.takeaways', 'script.review_default'])}>بازنشانی</button>
        </div>
        <div class="opt">
          <div class="ctl-row">
            <label class="lab mono" for="s-names">استفاده از نام گویندگان</label>
            <span class="mono readout">{values['script.use_names'] === '1' ? 'همیشه' : values['script.use_names'] === '0' ? 'هرگز' : 'طبیعی'}</span>
          </div>
          <div id="s-names" class="seg" role="radiogroup" aria-label="شیوهٔ خطاب گویندگان">
            <button
              type="button"
              role="radio"
              aria-checked={!values['script.use_names'] || values['script.use_names'] === 'auto'}
              class:sel={!values['script.use_names'] || values['script.use_names'] === 'auto'}
              onclick={() => set('script.use_names', 'auto')}
            >
              طبیعی
            </button>
            <button
              type="button"
              role="radio"
              aria-checked={values['script.use_names'] === '1'}
              class:sel={values['script.use_names'] === '1'}
              onclick={() => set('script.use_names', '1')}
            >
              همیشه
            </button>
            <button
              type="button"
              role="radio"
              aria-checked={values['script.use_names'] === '0'}
              class:sel={values['script.use_names'] === '0'}
              onclick={() => set('script.use_names', '0')}
            >
              هرگز
            </button>
          </div>
          <p class="help">آیا گویندگان یکدیگر را به نام صدا بزنند؟</p>
        </div>
        <div class="opt">
          <div class="ctl-row">
            <label class="lab mono" for="s-hook">شروع جذاب</label>
            <span class="mono readout">{values['script.intro_hook'] === '1' ? 'فعال' : 'غیرفعال'}</span>
          </div>
          <div id="s-hook" class="seg" role="radiogroup" aria-label="شروع جذاب">
            <button
              type="button"
              role="radio"
              aria-checked={values['script.intro_hook'] === '1'}
              class:sel={values['script.intro_hook'] === '1'}
              onclick={() => set('script.intro_hook', '1')}
            >
              برای
            </button>
            <button
              type="button"
              role="radio"
              aria-checked={values['script.intro_hook'] !== '1'}
              class:sel={values['script.intro_hook'] !== '1'}
              onclick={() => set('script.intro_hook', '0')}
            >
              خاموش
            </button>
          </div>
          <p class="help">قسمت با نکته‌ای شگفت‌انگیز آغاز می‌شود.</p>
        </div>
        <div class="opt">
          <div class="ctl-row">
            <label class="lab mono" for="s-takeaways">جمع‌بندی کاربردی</label>
            <span class="mono readout">{values['script.takeaways'] === '1' ? 'فعال' : 'غیرفعال'}</span>
          </div>
          <div id="s-takeaways" class="seg" role="radiogroup" aria-label="جمع‌بندی کاربردی">
            <button
              type="button"
              role="radio"
              aria-checked={values['script.takeaways'] === '1'}
              class:sel={values['script.takeaways'] === '1'}
              onclick={() => set('script.takeaways', '1')}
            >
              برای
            </button>
            <button
              type="button"
              role="radio"
              aria-checked={values['script.takeaways'] !== '1'}
              class:sel={values['script.takeaways'] !== '1'}
              onclick={() => set('script.takeaways', '0')}
            >
              خاموش
            </button>
          </div>
          <p class="help">گفت‌وگو با پیشنهادهای عملی تمام می‌شود.</p>
        </div>
        <div class="opt">
          <div class="ctl-row">
            <label class="lab mono" for="s-review">بازبینی پیش‌فرض متن</label>
            <span class="mono readout">{values['script.review_default'] === '1' ? 'بازبینی متن' : 'ساخت مستقیم صدا'}</span>
          </div>
          <div id="s-review" class="seg" role="radiogroup" aria-label="بازبینی پیش‌فرض متن">
            <button
              type="button"
              role="radio"
              aria-checked={values['script.review_default'] !== '1'}
              class:sel={values['script.review_default'] !== '1'}
              onclick={() => set('script.review_default', '0')}
            >
              ساخت مستقیم صدا
            </button>
            <button
              type="button"
              role="radio"
              aria-checked={values['script.review_default'] === '1'}
              class:sel={values['script.review_default'] === '1'}
              onclick={() => set('script.review_default', '1')}
            >
              ابتدا بازبینی متن
            </button>
          </div>
          <p class="help">شیوهٔ شروع قسمت‌های تازه.</p>
        </div>
      </section>
    </div>

    <!-- SECTION 3: VOICE (engine, pacing, music) -->
    <div id="sec-voice" class="settings-group">
      <div class="group-title mono">
        <span class="group-kicker">// 03</span>
        <h2>گویندگی</h2>
      </div>

      <section aria-labelledby="engine-h">
        <div class="sec-head">
          <h3 id="engine-h" class="mono"><Icon name="voices" size={18} /> موتور صدا</h3>
          <button class="link mono" onclick={() => resetSection(['tts.engine'])}>بازنشانی</button>
        </div>
        <div class="opt">
          <label class="lab mono" for="s-engine">موتور صدا برای ساخت قسمت</label>
          <p class="help">موتور را اینجا انتخاب کنید، سپس در صفحهٔ ساخت، بخش «صداها»، گوینده‌ها را انتخاب کنید. موتور «متن و کتاب» جداگانه تنظیم می‌شود.</p>
          <select
            id="s-engine"
            disabled={!ttsOptions.length}
            class="mono"
            value={values['tts.engine'] ?? 'qwen_tts'}
            onchange={(e) => set('tts.engine', e.currentTarget.value)}
          >
            {#if !selectedEngine}
              <option disabled value={selectedEngineId}>{selectedEngineId} · وضعیت نامشخص</option>
            {/if}
            {#each TTS_GROUPS as grp (grp.location)}
              {#if ttsOptions.some((e) => (e.location ?? 'local') === grp.location)}
                <optgroup label={grp.label}>
                  {#each ttsOptions.filter((e) => (e.location ?? 'local') === grp.location) as eng (eng.id)}
                    <option
                      value={eng.id}
                      disabled={!eng.installed}
                      title={!eng.installed ? (eng.ui_fix_hint ?? eng.fix) : (eng.commercial_use === false ? `${eng.license ?? ''} · غیرتجاری` : (eng.license ?? ''))}
                    >
                      {engineName(eng.label)}{eng.ui_badge ? ` · ${badgeText(eng.ui_badge)}` : ''}{eng.commercial_use === false ? ' · غیرتجاری' : ''}{!eng.installed ? (grp.location === 'cloud' ? ' · نیاز به تنظیم' : ' · نصب نشده') : ''}
                    </option>
                  {/each}
                </optgroup>
              {/if}
            {/each}
          </select>
          {#if discoveryFailed}
            <p class="help" role="alert">فهرست موتورهای صدا دریافت نشد.</p>
            <button type="button" class="quiet mono" onclick={discover}>تلاش دوباره برای دریافت صداها</button>
          {:else if !ttsOptions.length}
            <p class="help" role="status">در حال دریافت فهرست موتورهای صدا...</p>
          {:else if selectedEngine}
            <p class="help">{engineName(selectedEngine.label)}{selectedEngine.license ? ` · ${selectedEngine.license}` : ''}</p>
          {:else}
            <p class="help" role="status">وضعیت موتور فعلی مشخص نیست. اتصال به سرور را بررسی کنید.</p>
          {/if}
          {#if selectedEngine && !selectedEngine.installed}
            <p class="help" role="note">{selectedEngine.ui_fix_hint ?? selectedEngine.fix}</p>
          {/if}
          {#if selectedEngine && selectedEngine.commercial_use === false}
            <p class="help" role="note">{selectedEngine.license} · غیرتجاری</p>
          {/if}
          {#if values['tts.engine'] === 'speech_http'}<p>{values['tts.profile_label']}</p>{/if}
          {#if ttsOptions.some(e => e.location === 'cloud') && !ttsOptions.some(e => e.location === 'cloud' && e.installed)}
            <p class="help" role="note">هیچ موتور ابری آماده نیست. اگر نسخهٔ آفلاین را باز کرده‌اید، برای استفاده از کلیدها و سابقهٔ شخصی، نسخهٔ شخصی را اجرا کنید.</p>
          {/if}
          <ProviderDirectory kind="tts" profiles={directory.tts} {builtin} engines={ttsOptions} selected={selectedEngineId}
            active={selectedEngineId === 'speech_http' ? values['tts.profile_id'] : ''}
            open={target => openProviderManager('tts', target)} retry={() => loadDirectory('tts')} />
        </div>
        <div class="engine-detail mono" aria-live="polite">
          {#if (values['tts.engine'] ?? 'qwen_tts') === 'voxtral'}
            <div class="detail-badge"><span class="badge-tag">ابر اروپا</span> · بدون نیاز به حافظهٔ گرافیکی محلی</div>
            <p class="detail-body">
              صدای چندزبانهٔ میسترال
            </p>
            <p class="detail-body note">
              مناسب برای گفت‌وگوی احساسی
            </p>
          {:else if (values['tts.engine'] ?? 'qwen_tts') === 'qwen_tts'}
            <div class="detail-badge"><span class="badge-tag">پردازندهٔ گرافیکی محلی</span> · صدای استودیویی</div>
            <p class="detail-body">
              تولید صدا روی دستگاه
            </p>
            <p class="detail-body note">
              مناسب برای ساخت آفلاین
            </p>
          {:else if (values['tts.engine'] ?? 'qwen_tts') === 'kokoro'}
            <div class="detail-badge"><span class="badge-tag">محلی با ONNX</span> · سبک و سریع</div>
            <p class="detail-body">
              مدل فشردهٔ کوکورو
            </p>
            <p class="detail-body note">
              مناسب برای گفت‌وگوی سریع با حافظهٔ کم
            </p>
          {:else if selectedEngine}
            <div class="detail-badge"><span class="badge-tag">{badgeText(selectedEngine.ui_badge || 'موتور')}</span> · {selectedEngine.license || 'مجوز نامشخص'}{selectedEngine.commercial_use === false ? ' · غیرتجاری' : ''} · {selectedEngine.installed ? 'آماده' : selectedEngine.location === 'cloud' ? 'نیاز به تنظیم' : 'نصب نشده'}</div>
            <p class="detail-body">
              {engineName(selectedEngine.label)} · {selectedEngine.license ?? ''}{selectedEngine.commercial_use === false ? ' (غیرتجاری)' : ''}. {selectedEngine.installed ? '' : (selectedEngine.ui_fix_hint ?? selectedEngine.fix)}
            </p>
            {#if selectedEngine.commercial_use === false}
              <p class="detail-body note">
                مجوز غیرتجاری؛ محدودیت پرداخت در حالت فعال
              </p>
            {:else}
              <p class="detail-body note">
                مناسب برای تبدیل متن به گفتار با {badgeText(selectedEngine.ui_badge || 'موتور')}.
              </p>
            {/if}
          {:else}
            <div class="detail-badge"><span class="badge-tag">پردازندهٔ محلی</span> · سبک و متن‌باز</div>
            <p class="detail-body">
              پایپر، موتور سبک برای پردازندهٔ مرکزی
            </p>
            <p class="detail-body note">
              مناسب برای ساخت سریع در پس‌زمینه
            </p>
          {/if}
        </div>
      </section>

      <section aria-labelledby="delivery-h">
        <div class="sec-head">
          <h3 id="delivery-h" class="mono"><Icon name="pacing" size={18} /> سرعت و زمان‌بندی</h3>
          <button class="link mono" onclick={() => resetSection(['voice.speed', 'voice.gap_ms'])}>بازنشانی</button>
        </div>
        <div class="opt">
          <div class="ctl-row">
            <label class="lab mono" for="s-speed">سرعت گفتار</label>
            <span class="mono readout">{speed.toFixed(2)}x</span>
          </div>
          <input
            id="s-speed"
            type="range"
            min="0.7"
            max="1.4"
            step="0.05"
            value={values['voice.speed']}
            oninput={(e) => set('voice.speed', e.currentTarget.value)}
          />
          <p class="help">سرعت نهایی؛ ۱ سرعت طبیعی است.</p>
        </div>
        <div class="opt">
          <div class="ctl-row">
            <label class="lab mono" for="s-gap">مکث بین نوبت‌ها</label>
            <span class="mono readout">{values['voice.gap_ms']} میلی‌ثانیه</span>
          </div>
          <input
            id="s-gap"
            type="range"
            min="50"
            max="1200"
            step="10"
            value={values['voice.gap_ms']}
            oninput={(e) => set('voice.gap_ms', e.currentTarget.value)}
          />
          <p class="help">سکوت میان دو نوبت گفت‌وگو</p>
        </div>
      </section>

      <section aria-labelledby="music-h">
        <h3 id="music-h" class="mono"><Icon name="music" size={18} /> استودیوی موسیقی</h3>
        <MusicStudio onSimple={(simple) => simpleMusic = simple} />
        {#if simpleMusic}
        <div class="sec-head">
          <h3 class="mono">تیتراژ ساده</h3>
          <button class="link mono" onclick={() => resetSection(['music.enabled', 'music.intro', 'music.outro', 'music.duck_db', 'music.style'])}>بازنشانی</button>
        </div>
        <div class="opt">
          <div class="ctl-row">
            <label class="lab mono" for="s-music-enable">موسیقی زمینه</label>
            <span class="mono readout">{values['music.enabled'] === '1' ? 'فعال' : 'غیرفعال'}</span>
          </div>
          <div id="s-music-enable" class="seg" role="radiogroup" aria-label="فعال‌سازی موسیقی">
            <button
              type="button"
              role="radio"
              aria-checked={values['music.enabled'] === '1'}
              class:sel={values['music.enabled'] === '1'}
              onclick={() => set('music.enabled', '1')}
            >
              برای
            </button>
            <button
              type="button"
              role="radio"
              aria-checked={values['music.enabled'] === '0'}
              class:sel={values['music.enabled'] === '0'}
              onclick={() => set('music.enabled', '0')}
            >
              خاموش
            </button>
          </div>
          <p class="help">فعال کردن موسیقی آغاز و پایان</p>
        </div>
        {#if values['music.enabled'] === '1'}
          <div class="opt">
            <label class="lab mono" for="s-jingle-style">سبک موسیقی</label>
            <select
              id="s-jingle-style"
              class="mono"
              value={values['music.style'] ?? 'auto'}
              onchange={(e) => set('music.style', e.currentTarget.value)}
            >
              <option value="auto">خودکار (هماهنگ با سبک قسمت)</option>
              <option value="jazz_calm">جاز آرام</option>
              <option value="tech_pulse">ضرباهنگ الکترونیک</option>
              <option value="dramatic_swell">اوج نمایشی</option>
              <option value="lofi_chill">آرام و ملایم</option>
              <option value="energetic_brass">پرنشاط</option>
            </select>
            <p class="help">موسیقی تولیدی برای آغاز و پایان</p>
          </div>
          <div class="opt">
            <div class="ctl-row">
              <span class="lab mono">انتخاب تیتراژ</span>
            </div>
            <div class="jingle-toggles mono">
              <label class="toggle-label">
                <input
                  type="checkbox"
                  checked={values['music.intro'] !== '0'}
                  onchange={(e) => set('music.intro', e.currentTarget.checked ? '1' : '0')}
                />
                <span>آغاز (با شروع گفتار آرام می‌شود)</span>
              </label>
              <label class="toggle-label">
                <input
                  type="checkbox"
                  checked={values['music.outro'] !== '0'}
                  onchange={(e) => set('music.outro', e.currentTarget.checked ? '1' : '0')}
                />
                <span>پایان (پس از خداحافظی اوج می‌گیرد)</span>
              </label>
            </div>
          </div>
          <div class="opt">
            <div class="ctl-row">
              <label class="lab mono" for="s-duck-db">کاهش موسیقی هنگام گفتار</label>
              <span class="mono readout">{duckDb.toFixed(1)} دسی‌بل</span>
            </div>
            <input
              id="s-duck-db"
              type="range"
              min="-30.0"
              max="-3.0"
              step="1.0"
              value={values['music.duck_db']}
              oninput={(e) => set('music.duck_db', e.currentTarget.value)}
            />
            <p class="help">مقدار متداول منفی ۱۲ دسی‌بل است.</p>
          </div>
          <div class="engine-detail mono" aria-live="polite">
            <div class="detail-badge"><span class="badge-tag">یافتن فایل‌های صوتی</span> · تولیدی یا فایل</div>
            <p class="detail-body">
              پخش موسیقی داخلی یا فایل‌های جایگزین در <span class="mono">media/music/</span> (<span class="mono">intro.mp3</span>, <span class="mono">outro.mp3</span>).
            </p>
          </div>

          <div class="opt custom-music-opt">
            <div class="ctl-row">
              <label class="lab mono" for="s-custom-music">فایل‌های صوتی اختصاصی</label>
              {#if musicStatus?.intro?.active || musicStatus?.outro?.active}
                <button type="button" class="link mono" onclick={() => doResetMusic('all')}>بازگشت به موسیقی داخلی</button>
              {/if}
            </div>

            <!-- Current tracks status & probe buttons -->
            <div class="music-status-rows mono">
              <div class="music-track-row">
                <span class="track-tag">آغاز:</span>
                <span class="track-desc">{musicStatus?.intro?.label?.replace('built-in harmonic jazz', 'جاز پیش‌فرض') ?? 'جاز پیش‌فرض'} {musicStatus?.intro?.duration ? `(${musicStatus.intro.duration}s)` : ''}</span>
                <button
                  type="button"
                  class="probe-btn mono"
                  class:active={playingMusic === 'intro'}
                  onclick={() => togglePlayMusic('intro')}
                  aria-label="شنیدن موسیقی آغاز"
                >
                  <Icon name={playingMusic === 'intro' ? 'pausebars' : 'playtri'} size={13} />
                  <span>{playingMusic === 'intro' ? 'توقف' : 'شنیدن نمونه'}</span>
                </button>
              </div>

              <div class="music-track-row">
                <span class="track-tag">پایان:</span>
                <span class="track-desc">{musicStatus?.outro?.label?.replace('built-in harmonic jazz', 'جاز پیش‌فرض') ?? 'جاز پیش‌فرض'} {musicStatus?.outro?.duration ? `(${musicStatus.outro.duration}s)` : ''}</span>
                <button
                  type="button"
                  class="probe-btn mono"
                  class:active={playingMusic === 'outro'}
                  onclick={() => togglePlayMusic('outro')}
                  aria-label="شنیدن موسیقی پایان"
                >
                  <Icon name={playingMusic === 'outro' ? 'pausebars' : 'playtri'} size={13} />
                  <span>{playingMusic === 'outro' ? 'توقف' : 'شنیدن نمونه'}</span>
                </button>
              </div>
            </div>

            <!-- Safe URL Import Box -->
            <div class="music-import-box">
              <div class="import-kind-row">
                <span class="lab mono">افزودن به:</span>
                <div class="seg" role="radiogroup" aria-label="مقصد موسیقی">
                  <button
                    type="button"
                    role="radio"
                    aria-checked={musicImportKind === 'intro'}
                    class:sel={musicImportKind === 'intro'}
                    onclick={() => (musicImportKind = 'intro')}
                  >
                    آغاز
                  </button>
                  <button
                    type="button"
                    role="radio"
                    aria-checked={musicImportKind === 'outro'}
                    class:sel={musicImportKind === 'outro'}
                    onclick={() => (musicImportKind = 'outro')}
                  >
                    پایان
                  </button>
                </div>
              </div>

              <div class="import-input-row">
                <input
                  id="s-custom-music"
                  type="url"
                  class="mono music-url-input"
                  placeholder="نشانی فایل موسیقی مجاز شما"
                  bind:value={musicImportUrl}
                  disabled={musicImportBusy}
                />
                <button
                  type="button"
                  class="import-btn mono"
                  disabled={musicImportBusy || !musicImportUrl.trim()}
                  onclick={doImportMusic}
                >
                  {musicImportBusy ? 'در حال دریافت…' : 'دریافت از نشانی'}
                </button>
              </div>

              {#if musicImportMsg}
                <p class="mono import-msg ok" role="status">// {musicImportMsg}</p>
              {/if}
              {#if musicImportError}
                <p class="mono import-msg err" role="alert">خطا: {musicImportError}</p>
              {/if}
              <p class="help">
                دریافت فایل صوتی MP3، WAV یا OGG از نشانی عمومی
              </p>
            </div>
          </div>
        {/if}
        {/if}
      </section>

      <section aria-labelledby="pronunciation-h">
        <div class="sec-head">
          <h3 id="pronunciation-h" class="mono"><Icon name="voices" size={18} /> تلفظ</h3>
        </div>
        <PronunciationCard />
      </section>
    </div>

    <!-- SECTION 4: SHOWS & DISTRIBUTION (each show with its identity and reach; operator 2026-10-02) -->
    <div id="sec-shows" class="settings-group">
      <div class="group-title mono">
        <span class="group-kicker">// 04</span>
        <h2>برنامه‌ها و انتشار</h2>
      </div>
      <p class="help group-help">تنظیم مشخصات و مقصد انتشار هر برنامه</p>

      <section aria-labelledby="address-h">
        <div class="sec-head">
          <h3 id="address-h" class="mono"><Icon name="link" size={18} /> نشانی پایه</h3>
        </div>
        {#if dist}
          <AddressCard address={dist.address} onchange={loadDistribution} />
        {/if}
        {#if anyFeed && dist}
          <div class="dir-accordion">
            <button
              type="button"
              class="dir-toggle-btn link-unstyled mono"
              onclick={() => (showDirHelp = !showDirHelp)}
              aria-expanded={showDirHelp}
            >
              <Icon name={showDirHelp ? 'chevron-down' : 'chevron-right'} size={14} />
              <span>ثبت خوراک در برنامه‌های پادکست</span>
            </button>
            {#if showDirHelp}
              <div class="dir-content">
                <p class="help">نشانی خوراک را از پایین کپی و یک بار در هر برنامه ثبت کنید.</p>
                <ul class="dir-links mono">
                  <li>اپل پادکست</li>
                  <li>اسپاتیفای برای سازندگان</li>
                  <li>نمایهٔ پادکست <span class="help">(برای برنامه‌هایی مانند فانتین و آنتناپاد)</span></li>
                </ul>
              </div>
            {/if}
          </div>
        {/if}
      </section>

      <section aria-labelledby="reach-h">
        <div class="sec-head">
          <h3 id="reach-h" class="mono"><Icon name="share" size={18} /> برنامه‌ها و خوراک‌ها</h3>
          <button type="button" class="link mono new-show-trigger" onclick={() => { creatingShow = !creatingShow; newShowError = '' }}>
            <Icon name={creatingShow ? 'close' : 'plus'} size={14} /> {creatingShow ? 'انصراف' : 'برنامهٔ تازه'}
          </button>
        </div>
        {#if distError}
          <p class="mono help err" role="alert">{distError}</p>
        {/if}
        {#if creatingShow}
          <div class="opt show-reach new-show-card">
            <div class="ctl-row">
              <span class="lab mono show-name">ساخت برنامهٔ تازه</span>
            </div>
            <div class="show-fields">
              <label class="lab mono" for="new-show-name">نام *</label>
              <input id="new-show-name" class="mono text-in" type="text" maxlength="80" placeholder="مثلاً فناوری هفته"
                bind:value={newShowName} disabled={newShowBusy} />
              <label class="lab mono" for="new-show-author">نویسنده</label>
              <input id="new-show-author" class="mono text-in" type="text" maxlength="80" placeholder="نام سازنده"
                bind:value={newShowAuthor} disabled={newShowBusy} />
              <label class="lab mono" for="new-show-category">دسته</label>
              <input id="new-show-category" class="mono text-in" type="text" maxlength="60" placeholder="فناوری"
                bind:value={newShowCategory} disabled={newShowBusy} />
            </div>
            {#if newShowError}
              <p class="mono help err" role="alert">// {newShowError}</p>
            {/if}
            <div class="new-show-actions">
              <button type="button" class="probe-btn mono active" disabled={newShowBusy || !newShowName.trim()} onclick={() => void doCreateShow()}>
                {newShowBusy ? 'در حال ساخت…' : 'ساخت برنامه'}
              </button>
              <button type="button" class="link mono" disabled={newShowBusy} onclick={() => { creatingShow = false; newShowError = '' }}>
                انصراف
              </button>
            </div>
          </div>
        {/if}
        {#if !dist && !distError}
          <p class="help">در حال بارگیری…</p>
        {:else if dist && distShows.length === 0}
          <p class="help">هنوز برنامه‌ای ندارید. برنامه‌ای بسازید یا نام برنامهٔ اصلی را تعیین کنید.</p>
        {/if}
        {#each distShows as show (show.slug)}
          {@const isExpanded = expandedShows[show.slug] ?? show.fixed}
          {@const isRss = show.rss === '1'}
          {@const isNostr = show.nostr === '1'}
          {@const isPublic = show.public === '1'}
          {@const reachLabel = (isNostr || (isRss && isPublic)) ? 'فهرست عمومی' : isRss ? 'پیوند خصوصی' : 'فقط داخلی'}
          <div class="show-reach show-card-boxed">
            <div class="show-card-head">
              <div class="show-title-group">
                <button type="button" class="link-unstyled show-toggle-btn mono" onclick={() => { expandedShows = { ...expandedShows, [show.slug]: !isExpanded } }} aria-expanded={isExpanded}>
                  <Icon name={isExpanded ? 'chevron-down' : 'chevron-right'} size={14} />
                  <span class="show-name">{show.name}</span>
                </button>
                {#if show.fixed}
                  <span class="show-type-badge mono">برنامهٔ اصلی (پیش‌فرض)</span>
                {/if}
              </div>
              <div class="show-meta-actions">
                <span class="show-status-pill mono" class:active-feed={isRss || isNostr}>
                  <Icon name={isRss ? 'rss' : isNostr ? 'radio' : 'lock'} size={12} /> {reachLabel}
                </span>
                <div class="show-ctl-actions">
                  <button type="button" class="link mono" onclick={() => { expandedShows = { ...expandedShows, [show.slug]: !isExpanded } }} aria-label={isExpanded ? `پایان ویرایش ${show.name}` : `ویرایش ${show.name}`}>
                    <Icon name={isExpanded ? 'check' : 'sliders'} size={13} /> {isExpanded ? 'تأیید' : 'ویرایش'}
                  </button>
                  {#if !show.fixed}
                    <button type="button" class="link mono delete-show-trigger" onclick={() => (deleteShowAsk = show)} aria-label={`حذف ${show.name}`}>
                      <Icon name="trash" size={13} /> حذف
                    </button>
                  {/if}
                </div>
              </div>
            </div>

            {#if isExpanded}
              <div class="show-card-body">
                {#if show.fixed}
                  <p class="help show-desc-help">قسمت‌های بدون نام برنامه در این برنامه قرار می‌گیرند.</p>
                  <div class="show-fields">
                    <label class="lab mono" for="s-show-name">نام</label>
                    <input id="s-show-name" class="mono text-in" type="text" maxlength="80" placeholder="عنوان برنامه"
                      value={values['show.name']} onchange={(e) => { set('show.name', e.currentTarget.value); void loadDistribution() }} />
                    <label class="lab mono" for="s-show-author">نویسنده</label>
                    <input id="s-show-author" class="mono text-in" type="text" maxlength="80" placeholder="نام سازنده"
                      value={values['show.author']} onchange={(e) => set('show.author', e.currentTarget.value)} />
                    <label class="lab mono" for="s-show-category">دسته</label>
                    <input id="s-show-category" class="mono text-in" type="text" maxlength="60" placeholder="فناوری"
                      value={values['show.category']} onchange={(e) => set('show.category', e.currentTarget.value)} />
                    <label class="lab mono" for="s-show-owner-email">ایمیل مالک</label>
                    <input id="s-show-owner-email" class="mono text-in" type="email" maxlength="200" placeholder="برای فهرست‌های پادکست"
                      value={values['show.owner_email']} onchange={(e) => set('show.owner_email', e.currentTarget.value)} />
                    <label class="lab mono desc-lab" for="s-show-desc">توضیحات</label>
                    <textarea id="s-show-desc" class="mono text-in desc-ta" rows="3" maxlength="4000" spellcheck="false"
                      placeholder="موضوع برنامه" value={values['show.description']}
                      onchange={(e) => set('show.description', e.currentTarget.value)}></textarea>
                  </div>
                  <p class="help show-fields-help">نام و نویسنده در فایل صوتی و پخش‌کننده نیز ثبت می‌شوند.</p>
                {:else}
                  <div class="show-fields">
                    <label class="lab mono" for={`s-${show.slug}-name`}>نام</label>
                    <input id={`s-${show.slug}-name`} class="mono text-in" type="text" maxlength="80" value={show.name}
                      onchange={(e) => saveShow(show, { name: e.currentTarget.value })} />
                    <label class="lab mono" for={`s-${show.slug}-author`}>نویسنده</label>
                    <input id={`s-${show.slug}-author`} class="mono text-in" type="text" maxlength="80" value={show.author ?? ''}
                      onchange={(e) => saveShow(show, { author: e.currentTarget.value })} />
                    <label class="lab mono" for={`s-${show.slug}-category`}>دسته</label>
                    <input id={`s-${show.slug}-category`} class="mono text-in" type="text" maxlength="60" placeholder="فناوری"
                      value={show.category ?? ''} onchange={(e) => saveShow(show, { category: e.currentTarget.value })} />
                    <label class="lab mono desc-lab" for={`s-${show.slug}-desc`}>توضیحات</label>
                    <textarea id={`s-${show.slug}-desc`} class="mono text-in desc-ta" rows="2" maxlength="4000" spellcheck="false"
                      placeholder="موضوع برنامه" value={show.description ?? ''}
                      onchange={(e) => saveShow(show, { description: e.currentTarget.value })}></textarea>
                  </div>
                {/if}

                <PronunciationCard slug={show.slug} inShow={true} />

                {#if dist}
                  <ReachCard {show} address={dist.address} busy={reachBusy === show.slug}
                    onchoose={(target) => void applyReach(show, target)} />
                {/if}

                {#if show.feed_url}
                  <div class="feed-url-block">
                    <span class="feed-url-label mono">خوراک خبری</span>
                    <div class="feed-url-box">
                      <code class="feed-url-code mono">{show.feed_url}</code>
                      <button type="button" class="feed-copy-btn mono" onclick={() => copyText(`feed-${show.slug}`, show.feed_url ?? '')} aria-label={`کپی نشانی خوراک ${show.name}`}>
                        <Icon name={copiedKey === `feed-${show.slug}` ? 'check' : 'copy'} size={13} />
                        <span>{copiedKey === `feed-${show.slug}` ? 'کپی شد' : 'کپی'}</span>
                      </button>
                    </div>
                  </div>
                {/if}

                {#if show.feed_url}
                  {@const txtKey = p20Key(show, 'txt')}
                  {@const lockedKey = p20Key(show, 'locked')}
                  {@const guid = feedGuid(show.feed_url)}
                  <div class="show-fields index-fields">
                    <label class="lab mono" for={`s-${show.slug}-verify`}>توکن نمایه</label>
                    <input id={`s-${show.slug}-verify`} class="mono text-in" type="text" maxlength="500" spellcheck="false"
                      placeholder="از podcastindex.org برای تأیید مالکیت" value={verifyToken(txtKey)}
                      onchange={(e) => setVerifyToken(txtKey, e.currentTarget.value)} />
                    {#if guid}
                      <span class="lab mono">شناسهٔ یکتای خوراک</span>
                      <code class="feed-url-code mono">{guid}</code>
                    {/if}
                  </div>
                  <label class="toggle-label mono">
                    <input type="checkbox" checked={values[lockedKey] === '1'}
                      onchange={(e) => set(lockedKey, e.currentTarget.checked ? '1' : '0')} />
                    <span>قفل خوراک: درخواست از میزبان‌های دیگر برای وارد نکردن آن</span>
                  </label>
                {/if}

                {#if !show.fixed && show.nostr === '1'}
                  {@const ns = nostrStatus[show.slug]}
                  <div class="kv mono nostr-kv">
                    <span class="kv-key">نوستر</span>
                    {#if ns?.npub}
                      <code class="kv-val">{ns.npub}</code>
                      <button type="button" class="link mono" onclick={() => copyText(`npub-${show.slug}`, ns.npub ?? '')} aria-label={`کپی شناسهٔ عمومی ${show.name}`}>
                        <Icon name={copiedKey === `npub-${show.slug}` ? 'check' : 'copy'} size={13} /> {copiedKey === `npub-${show.slug}` ? 'کپی شد' : 'کپی'}
                      </button>
                    {:else}
                      <span class="kv-val help">کلید برنامه هنگام اولین انتشار ساخته می‌شود.</span>
                    {/if}
                  </div>
                  {#if ns?.npub}
                    {#if nsecShown[show.slug]}
                      <div class="confirm-box">
                        <p class="mono confirm-title">کلید محرمانهٔ {show.name}</p>
                        <code class="kv-val secret">{nsecShown[show.slug]}</code>
                        <p class="help">همین حالا در مدیر گذرواژه ذخیره کنید. فقط یک بار نمایش داده می‌شود.</p>
                        <div class="confirm-actions">
                          <button type="button" class="link mono" onclick={() => copyText(`nsec-${show.slug}`, nsecShown[show.slug] ?? '')}>
                            <Icon name={copiedKey === `nsec-${show.slug}` ? 'check' : 'copy'} size={13} /> {copiedKey === `nsec-${show.slug}` ? 'کپی شد' : 'کپی'}
                          </button>
                          <button type="button" class="link mono" onclick={() => { const n = { ...nsecShown }; delete n[show.slug]; nsecShown = n }}>ذخیره کردم؛ پنهان کن</button>
                        </div>
                      </div>
                    {:else if nsecAsk === show.slug}
                      <div class="confirm-box" role="dialog" aria-modal="false" aria-label="نمایش کلید محرمانه" tabindex="-1"
                        onkeydown={(e) => { if (e.key === 'Escape') nsecAsk = null }}>
                        <p class="help">کلید محرمانه کنترل برنامه در نوستر را در اختیار دارنده می‌گذارد. آن را به اشتراک نگذارید.</p>
                        <div class="confirm-actions">
                          <button type="button" class="probe-btn mono" onclick={() => revealNsec(show.slug)}>نمایش یک‌باره</button>
                          <button type="button" class="link mono" onclick={() => (nsecAsk = null)}>انصراف</button>
                        </div>
                      </div>
                    {:else}
                      <button type="button" class="link mono key-link" onclick={() => (nsecAsk = show.slug)}>
                        <Icon name="key" size={13} /> پشتیبان‌گیری از کلید
                      </button>
                    {/if}
                  {/if}
                {/if}
              </div>
            {/if}

            {#if deleteShowAsk?.slug === show.slug}
              <div
                class="confirm-box delete-confirm-box"
                role="dialog"
                aria-modal="false"
                aria-labelledby={`confirm-del-show-${show.slug}`}
                tabindex="-1"
                onkeydown={(e) => { if (e.key === 'Escape') deleteShowAsk = null }}
              >
                <p id={`confirm-del-show-${show.slug}`} class="mono confirm-title">حذف {show.name}?</p>
                <p class="help">مشخصات برنامه و خوراک آن حذف می‌شوند.</p>
                <div class="confirm-actions">
                  <button type="button" class="probe-btn mono active danger" disabled={deleteShowBusy} onclick={() => void confirmDeleteShow()}>
                    {deleteShowBusy ? 'در حال حذف…' : 'حذف همیشگی'}
                  </button>
                  <button type="button" class="link mono" disabled={deleteShowBusy} onclick={() => (deleteShowAsk = null)}>انصراف</button>
                </div>
              </div>
            {/if}

            {#if confirmNostr?.show.slug === show.slug}
              <div
                class="confirm-box"
                role="dialog"
                aria-modal="false"
                aria-labelledby={`confirm-h-${show.slug}`}
                tabindex="-1"
                onkeydown={(e) => { if (e.key === 'Escape') confirmNostr = null }}
              >
                <p id={`confirm-h-${show.slug}`} class="mono confirm-title">انتشار {show.name} در نوستر؟</p>
                <p class="help">هر قسمت تازه به‌صورت عمومی در رله‌های نوستر منتشر می‌شود.</p>
                <div class="confirm-actions">
                  <button type="button" class="probe-btn mono active" bind:this={confirmBtn} onclick={confirmPublish}>انتشار عمومی</button>
                  <button type="button" class="link mono" onclick={() => (confirmNostr = null)}>انصراف</button>
                </div>
              </div>
            {/if}
          </div>
        {/each}
      </section>

      <section aria-labelledby="v4v-h">
        <div class="sec-head">
          <h3 id="v4v-h" class="mono"><Icon name="v4v" size={18} /> حمایت مالی</h3>
          <button class="link mono" onclick={() => resetSection(['feed.creator.address', 'feed.creator.split', 'feed.source.address', 'feed.source.split', 'feed.app.address', 'feed.app.split'])}>بازنشانی</button>
        </div>

        <!-- Single unified multi-recipient breakdown bar -->
        <div class="opt v4v-breakdown-card">
          <div class="ctl-row">
            <label class="lab mono" for="v4v-breakdown">تقسیم سهم پادکست</label>
            <span class="mono readout">{creatorSplit}٪ سازنده · {sourceSplit}٪ منبع · {appSplit}٪ برنامه</span>
          </div>
          <div id="v4v-breakdown" class="split-bar-wrap" aria-label="نمودار تقسیم سهم">
            <div class="split-bar-creator" style="width: {creatorSplit}%" title="سازنده {creatorSplit}%"></div>
            <div class="split-bar-source" style="width: {sourceSplit}%" title="منبع {sourceSplit}%"></div>
            <div class="split-bar-app" style="width: {appSplit}%" title="برنامه {appSplit}%"></div>
          </div>
          <div class="split-presets mono">
            <button type="button" class="preset-btn" class:active={creatorSplit === 70 && sourceSplit === 20 && appSplit === 10} onclick={() => applySplitPreset(70, 20, 10)}>سهم سه‌گانه ۷۰/۲۰/۱۰</button>
            <button type="button" class="preset-btn" class:active={creatorSplit === 50 && sourceSplit === 0 && appSplit === 50} onclick={() => applySplitPreset(50, 0, 50)}>سازنده و برنامه ۵۰/۵۰</button>
            <button type="button" class="preset-btn" class:active={creatorSplit === 34 && sourceSplit === 33 && appSplit === 33} onclick={() => applySplitPreset(34, 33, 33)}>تقریباً برابر ۳۴/۳۳/۳۳</button>
          </div>
          <p class="help">تقسیم سهم میان چند گیرنده</p>
        </div>

        <!-- Recipient 1: Creator -->
        <div class="v4v-recipient-card">
          <div class="v4v-card-head">
            <label class="v4v-card-title mono" for="s-creator">۱. نشانی لایتنینگ سازنده</label>
            <div class="split-pct-box mono">
              <input
                id="s-creator-split"
                class="pct-in mono"
                type="number"
                min="0"
                max="100"
                value={creatorSplit}
                oninput={(e) => updateSplit('creator', e.currentTarget.value)}
                aria-label="درصد سازنده"
              />
              <span class="pct-unit">%</span>
            </div>
          </div>
          <input
            id="s-creator"
            class="mono text-in v4v-input"
            type="text"
            placeholder="cipherfox@rizful.com"
            value={values['feed.creator.address']}
            onchange={(e) => set('feed.creator.address', e.currentTarget.value)}
          />
          <p class="help v4v-help">دریافت‌کنندهٔ اصلی حمایت</p>
        </div>

        <!-- Recipient 2: Source Author -->
        <div class="v4v-recipient-card">
          <div class="v4v-card-head">
            <label class="v4v-card-title mono" for="s-source">۲. نشانی نویسندهٔ منبع</label>
            <div class="split-pct-box mono">
              <input
                id="s-source-split"
                class="pct-in mono"
                type="number"
                min="0"
                max="100"
                value={sourceSplit}
                oninput={(e) => updateSplit('source', e.currentTarget.value)}
                aria-label="سهم نویسندهٔ منبع"
              />
              <span class="pct-unit">%</span>
            </div>
          </div>
          <input
            id="s-source"
            class="mono text-in v4v-input"
            type="text"
            placeholder="نشانی نویسنده یا تشخیص از منبع"
            value={values['feed.source.address']}
            onchange={(e) => set('feed.source.address', e.currentTarget.value)}
          />
          <p class="help v4v-help">برای حمایت از پدیدآورندهٔ منبع اصلی</p>
        </div>

        <!-- Recipient 3: App / Node -->
        <div class="v4v-recipient-card locked">
          <div class="v4v-card-head">
            <div class="v4v-title-wrap">
              <label class="v4v-card-title mono" for="s-app">۳. نشانی لایتنینگ برنامه</label>
              <span class="v4v-badge-locked mono"><Icon name="lock" size={12} /> گره ثابت میزبان</span>
            </div>
            <div class="split-pct-box mono">
              <input
                id="s-app-split"
                class="pct-in mono"
                type="number"
                min="0"
                max="100"
                value={appSplit}
                oninput={(e) => updateSplit('app', e.currentTarget.value)}
                aria-label="درصد برنامه"
              />
              <span class="pct-unit">%</span>
            </div>
          </div>
          <input
            id="s-app"
            class="mono text-in v4v-input readonly-input"
            type="text"
            value={values['feed.app.address'] || 'vozonda@rizful.com'}
            disabled
            readonly
            aria-readonly="true"
          />
          <p class="help v4v-help">
            سهم پروژهٔ متن‌باز
          </p>
        </div>

        <!-- Feed URL Card -->
        <div class="v4v-recipient-card">
          <label class="v4v-card-title mono" for="master-feed-code">خوراک اصلی پادکست</label>
          <div class="feed-url-box">
            <code id="master-feed-code" class="feed-url-code">{feedXmlUrl}</code>
            <button type="button" class="feed-copy-btn mono" onclick={() => void copyFeed()}>
              {copiedFeed ? 'کپی شد' : 'کپی'}
            </button>
          </div>
          <p class="help v4v-help">شامل همهٔ قسمت‌های دستی و خودکار</p>
        </div>
      </section>



      <section aria-labelledby="dist-defaults-h">
        <div class="sec-head">
          <h3 id="dist-defaults-h" class="mono"><Icon name="sliders" size={18} /> پیش‌فرض‌های خوراک و شفافیت</h3>
          <button class="link mono" onclick={() => resetSection(['distribution.rss_default', 'nostr.publish_default', 'disclosure.ai_label'])}>بازنشانی</button>
        </div>
        <p class="help">دسترسی پیش‌فرض برنامه‌های تازه و تنظیمات عمومی</p>
        {#each [{ key: 'distribution.rss_default', label: 'خوراک برای پخش‌کننده‌ها' }, { key: 'nostr.publish_default', label: 'انتشار در نوستر' }] as d (d.key)}
          {@const on = (values[d.key] ?? defaults[d.key]) === '1'}
          <div class="opt">
            <div class="ctl-row">
              <label class="lab mono" for={`s-dist-${d.key.replace(/\./g, '-')}`}>{d.label}</label>
              <span class="mono readout">{on ? 'روشن' : 'خاموش'}</span>
            </div>
            <div id={`s-dist-${d.key.replace(/\./g, '-')}`} class="seg" role="radiogroup" aria-label={`${d.label} برای برنامه‌های تازه`}>
              <button type="button" role="radio" aria-checked={on} class:sel={on} onclick={() => set(d.key, '1')}>برای</button>
              <button type="button" role="radio" aria-checked={!on} class:sel={!on} onclick={() => set(d.key, '0')}>خاموش</button>
            </div>
          </div>
        {/each}
        <div class="opt">
          <div class="ctl-row">
            <label class="lab mono" for="s-disclosure">برچسب ساخت با هوش مصنوعی در خوراک، صفحه و فایل صوتی</label>
            <span class="mono readout">{values['disclosure.ai_label'] === '1' ? 'فعال' : 'غیرفعال'}</span>
          </div>
          <div id="s-disclosure" class="seg" role="radiogroup" aria-label="اعلام استفاده از هوش مصنوعی">
            <button
              type="button"
              role="radio"
              aria-checked={values['disclosure.ai_label'] === '1'}
              class:sel={values['disclosure.ai_label'] === '1'}
              onclick={() => set('disclosure.ai_label', '1')}
            >
              برای
            </button>
            <button
              type="button"
              role="radio"
              aria-checked={values['disclosure.ai_label'] === '0'}
              class:sel={values['disclosure.ai_label'] === '0'}
              onclick={() => set('disclosure.ai_label', '0')}
            >
              خاموش
            </button>
          </div>
          <p class="help">مشخصات نویسنده و موتور صدا به اطلاعات قسمت اضافه می‌شود.</p>
        </div>
      </section>

      <section aria-labelledby="podping-h">
        <div class="sec-head">
          <h3 id="podping-h" class="mono"><Icon name="radio" size={18} /> پادپینگ</h3>
        </div>
        <p class="help">پادپینگ انتشار قسمت‌های عمومی را به برنامه‌های پادکست اعلام می‌کند.</p>
        <div class="opt">
          <div class="ctl-row">
            <label class="lab mono" for="s-podping">اعلام قسمت‌های تازه در خوراک‌های عمومی</label>
            <span class="mono readout">{values['podping.enabled'] === '1' ? 'روشن' : 'خاموش'}</span>
          </div>
          <div id="s-podping" class="seg" role="radiogroup" aria-label="اعلام از طریق پادپینگ">
            <button type="button" role="radio" aria-checked={values['podping.enabled'] === '1'}
              class:sel={values['podping.enabled'] === '1'} onclick={() => set('podping.enabled', '1')}>برای</button>
            <button type="button" role="radio" aria-checked={values['podping.enabled'] !== '1'}
              class:sel={values['podping.enabled'] !== '1'} onclick={() => set('podping.enabled', '0')}>خاموش</button>
          </div>
        </div>
        <div class="opt">
          <label class="lab mono" for="s-podping-token">توکن</label>
          <input id="s-podping-token" class="mono text-in" type="password" autocomplete="off"
            placeholder="از podping.cloud" value={values['podping.token'] ?? ''}
            onchange={(e) => set('podping.token', e.currentTarget.value)} />
          {#if podpingLast}
            <p class="help mono">آخرین اعلان: {podpingLast}</p>
          {/if}
        </div>
      </section>

      <section aria-labelledby="servers-h">
        <div class="sec-head">
          <h3 id="servers-h" class="mono"><Icon name="radio" size={18} /> رله‌های نوستر و سرورهای بلوسوم</h3>
          <button class="link mono" onclick={() => { resetSection(['nostr.relays', 'nostr.blossom_servers']); relayError = ''; blossomError = '' }}>بازنشانی</button>
        </div>
        <div class="opt">
          <label class="lab mono" for="s-relays">رله‌ها (قسمت‌ها و اطلاعات برنامه)</label>
          <textarea id="s-relays" class="mono text-in list-ta" rows="3" spellcheck="false"
            value={asLines(values['nostr.relays'] ?? defaults['nostr.relays'])}
            oninput={(e) => setList('nostr.relays', e.currentTarget.value, 'wss://')}></textarea>
          {#if relayError}<p class="mono help err" role="alert">{relayError}</p>{/if}
          <p class="help">هر خط یک نشانی با پیشوند wss://</p>
        </div>
        <div class="opt">
          <label class="lab mono" for="s-blossom">سرورهای بلوسوم (صدا، متن و فصل‌ها)</label>
          <textarea id="s-blossom" class="mono text-in list-ta" rows="3" spellcheck="false"
            value={asLines(values['nostr.blossom_servers'] ?? defaults['nostr.blossom_servers'])}
            oninput={(e) => setList('nostr.blossom_servers', e.currentTarget.value, 'https://')}></textarea>
          {#if blossomError}<p class="mono help err" role="alert">{blossomError}</p>{/if}
          <p class="help">هر خط یک نشانی با پیشوند https://</p>
        </div>
      </section>
    </div>

    <!-- SECTION 5: PLAYER (how episodes play and read) -->
    <div id="sec-player" class="settings-group">
      <div class="group-title mono">
        <span class="group-kicker">// 05</span>
        <h2>پخش</h2>
      </div>

      <section aria-labelledby="player-defaults-h">
        <div class="sec-head">
          <h3 id="player-defaults-h" class="mono"><Icon name="playtri" size={18} /> پیش‌فرض‌های پخش و خواندن</h3>
          <button class="link mono" onclick={() => resetSection(['player.default_speed', 'player.default_text_size', 'player.karaoke', 'player.chapters', 'player.autoscroll', 'player.boost_placement'])}>بازنشانی</button>
        </div>

        <div class="opt">
          <div class="ctl-row">
            <label class="lab mono" for="s-player-speed">سرعت پیش‌فرض پخش</label>
            <span class="mono readout">{values['player.default_speed'] ?? '1.0'}x</span>
          </div>
          <div id="s-player-speed" class="seg" role="radiogroup" aria-label="سرعت پیش‌فرض پخش">
            {#each ['0.8', '1.0', '1.25', '1.5', '2.0'] as spd}
              <button
                type="button"
                role="radio"
                aria-checked={(values['player.default_speed'] ?? '1.0') === spd}
                class:sel={(values['player.default_speed'] ?? '1.0') === spd}
                onclick={() => set('player.default_speed', spd)}
              >
                {spd}x
              </button>
            {/each}
          </div>
          <p class="help">سرعت پخش مستقل از سرعت تولید صداست.</p>
        </div>

        <div class="opt">
          <div class="ctl-row">
            <label class="lab mono" for="s-text-size">اندازهٔ پیش‌فرض متن</label>
            <span class="mono readout">{values['player.default_text_size'] === 'large' ? 'درشت' : values['player.default_text_size'] === 'compact' ? 'فشرده' : 'معمولی'}</span>
          </div>
          <div id="s-text-size" class="seg" role="radiogroup" aria-label="اندازهٔ پیش‌فرض متن">
            {#each ['compact', 'normal', 'large'] as sz}
              <button
                type="button"
                role="radio"
                aria-checked={(values['player.default_text_size'] ?? 'normal') === sz}
                class:sel={(values['player.default_text_size'] ?? 'normal') === sz}
                onclick={() => set('player.default_text_size', sz)}
              >
                {sz === 'compact' ? 'فشرده' : sz === 'normal' ? 'معمولی' : 'درشت'}
              </button>
            {/each}
          </div>
          <p class="help">اندازه و فاصلهٔ خطوط متن</p>
        </div>

        <div class="opt">
          <div class="ctl-row">
            <label class="lab mono" for="s-karaoke">برجسته‌سازی همگام</label>
            <span class="mono readout">{(values['player.karaoke'] ?? '1') === '1' ? 'روشن' : 'خاموش'}</span>
          </div>
          <div id="s-karaoke" class="seg" role="radiogroup" aria-label="برجسته‌سازی واژه‌ها">
            <button
              type="button"
              role="radio"
              aria-checked={(values['player.karaoke'] ?? '1') === '1'}
              class:sel={(values['player.karaoke'] ?? '1') === '1'}
              onclick={() => set('player.karaoke', '1')}
            >
              برای
            </button>
            <button
              type="button"
              role="radio"
              aria-checked={(values['player.karaoke'] ?? '1') === '0'}
              class:sel={(values['player.karaoke'] ?? '1') === '0'}
              onclick={() => set('player.karaoke', '0')}
            >
              خاموش
            </button>
          </div>
          <p class="help">هنگام پخش، واژهٔ جاری مشخص می‌شود.</p>
        </div>

        <div class="opt">
          <div class="ctl-row">
            <label class="lab mono" for="s-autoscroll">پیمایش خودکار متن</label>
            <span class="mono readout">{values['player.autoscroll'] === 'free' ? 'آزاد' : 'دنبال کردن'}</span>
          </div>
          <div id="s-autoscroll" class="seg" role="radiogroup" aria-label="پیمایش خودکار متن">
            <button
              type="button"
              role="radio"
              aria-checked={(values['player.autoscroll'] ?? 'follow') === 'follow'}
              class:sel={(values['player.autoscroll'] ?? 'follow') === 'follow'}
              onclick={() => set('player.autoscroll', 'follow')}
            >
              دنبال کردن
            </button>
            <button
              type="button"
              role="radio"
              aria-checked={(values['player.autoscroll'] ?? 'follow') === 'free'}
              class:sel={(values['player.autoscroll'] ?? 'follow') === 'free'}
              onclick={() => set('player.autoscroll', 'free')}
            >
              آزاد
            </button>
          </div>
          <p class="help">بخش در حال پخش در دید می‌ماند.</p>
        </div>

        <div class="opt">
          <div class="ctl-row">
            <label class="lab mono" for="s-chapters">جداسازی فصل‌ها</label>
            <span class="mono readout">{(values['player.chapters'] ?? '0') === '1' ? 'روشن' : 'خاموش'}</span>
          </div>
          <div id="s-chapters" class="seg" role="radiogroup" aria-label="جداسازی فصل‌ها در متن">
            <button
              type="button"
              role="radio"
              aria-checked={(values['player.chapters'] ?? '0') === '1'}
              class:sel={(values['player.chapters'] ?? '0') === '1'}
              onclick={() => set('player.chapters', '1')}
            >
              برای
            </button>
            <button
              type="button"
              role="radio"
              aria-checked={(values['player.chapters'] ?? '0') === '0'}
              class:sel={(values['player.chapters'] ?? '0') === '0'}
              onclick={() => set('player.chapters', '0')}
            >
              خاموش
            </button>
          </div>
          <p class="help">عنوان فصل‌ها و مرز موضوع‌ها نمایش داده می‌شوند.</p>
        </div>

        <div class="opt">
          <div class="ctl-row">
            <label class="lab mono" for="s-boost-placement">محل دکمهٔ حمایت</label>
            <span class="mono readout">{(values['player.boost_placement'] ?? 'meta') === 'meta' ? 'کنار تاریخ (۱۰۰ ساتوشی)' : 'نوار پایین'}</span>
          </div>
          <div id="s-boost-placement" class="seg" role="radiogroup" aria-label="انتخاب محل حمایت">
            <button
              type="button"
              role="radio"
              aria-checked={(values['player.boost_placement'] ?? 'meta') === 'meta'}
              class:sel={(values['player.boost_placement'] ?? 'meta') === 'meta'}
              onclick={() => set('player.boost_placement', 'meta')}
            >
              کنار تاریخ
            </button>
            <button
              type="button"
              role="radio"
              aria-checked={(values['player.boost_placement'] ?? 'meta') === 'strip'}
              class:sel={(values['player.boost_placement'] ?? 'meta') === 'strip'}
              onclick={() => set('player.boost_placement', 'strip')}
            >
              نوار پایین
            </button>
          </div>
          <p class="help">نمایش در مشخصات قسمت یا پایین صفحه</p>
        </div>
      </section>
    </div>

    <!-- SECTION 6: SYSTEM & STORAGE -->
    <div id="sec-system" class="settings-group">
      <div class="group-title mono">
        <span class="group-kicker">// 06</span>
        <h2>سیستم و حافظه</h2>
      </div>

      <section aria-labelledby="storage-h">
        <div class="sec-head">
          <h3 id="storage-h" class="mono"><Icon name="storage" size={18} /> فضای ذخیرهٔ صدا</h3>
          {#if storageStats}
            <span class="mono readout">{formatBytes(storageStats.total_bytes)}</span>
          {/if}
        </div>
        <p class="help">
          فایل‌های صوتی ساخته‌شده روی این دستگاه ذخیره می‌شوند.
        </p>
        {#if storageStats}
          <p class="mono readout engine-line">
            {storageStats.audio_files} فایل صوتی · {formatBytes(storageStats.total_bytes)} در مجموع · {storageStats.prunable_files} قدیمی‌تر از ۳۶۰ روز
          </p>
        {/if}
        <div class="opt">
          <button
            type="button"
            class="link mono"
            disabled={purging}
            onclick={() => void handlePurge()}
          >
            {purging ? 'در حال پاک‌سازی…' : 'حذف صداهای قدیمی‌تر از ۳۶۰ روز'}
          </button>
          {#if purgeMsg}
            <p class="mono save-note ok" role="status" aria-live="polite">
              {purgeMsg}
            </p>
          {/if}
        </div>
      </section>

      <section aria-labelledby="telemetry-h">
        <h3 id="telemetry-h" class="mono"><Icon name="engine" size={18} /> وضعیت اجرا و سرویس‌ها</h3>
        <p class="help">
          پیکربندی فعال و موتورهای نصب‌شده
        </p>
        {#if meta?.runtime}
          <p class="mono readout engine-line" title="موتورهای اجرا">فعال: {meta.runtime.tts_engine} · نویسنده: {writerLabel(meta.runtime.llm)}{meta.version ? ` · v${meta.version}` : ''}</p>
        {/if}
        {#if meta}
          <p class="mono readout engine-line">
            {meta.timbres.length} صدا · {meta.styles.length} سبک · {meta.languages ? Object.keys(meta.languages).length : 10} زبان‌ها
          </p>
        {/if}
        {#if discoveryFailed}
          <p role="alert">بررسی موتورها انجام نشد. <button onclick={discover}>تلاش دوباره</button></p>
        {/if}
        <ProviderStrip {providers} />
      </section>

      <section aria-labelledby="plugins-h">
        <div class="sec-head">
          <h3 id="plugins-h" class="mono"><Icon name="layers" size={18} /> افزونه‌ها</h3>
          <button type="button" class="mono plugin-drawer-btn" onclick={() => (pluginsOpen = true)} aria-haspopup="dialog" aria-expanded={pluginsOpen}>
            <Icon name="sliders" size={13} /> مدیریت افزونه‌ها
          </button>
        </div>
        <p class="help">فعال یا غیرفعال کردن افزونه‌های پردازش و فیلترهای صدا</p>
      </section>
    </div>
  {/if}
  <PluginsDrawer open={pluginsOpen} onClose={() => (pluginsOpen = false)} />
  {#if providerManagerOpen}
    {#await import('./ProviderManager.svelte') then module}
      <module.default kind={providerManagerTab} target={providerTarget}
        engines={ttsOptions}
        active={providerManagerTab === 'llm' ? values['llm.profile_id'] : values['tts.engine'] === 'speech_http' ? values['tts.profile_id'] : ''}
        onClose={() => (providerManagerOpen = false)}
        onChanged={providerChanged} />
    {:catch}
      <p role="alert">بارگذاری مدیریت سرویس‌ها ممکن نشد. صفحه را تازه کنید.</p>
    {/await}
  {/if}
</div>

<style>
  .settings-screen {
    /* page width comes from main (--content-max-width), like every page */
    display: grid;
    gap: var(--space-4);
  }

  .settings-head {
    display: flex;
    align-items: baseline;
    gap: var(--space-3);
    flex-wrap: wrap;
  }

  .provider-links { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 216px), 1fr)); gap: var(--space-2) }
  .provider-links a { display: flex; align-items: center; justify-content: center; gap: var(--space-2); min-height: 48px; padding: var(--space-2); color: var(--ink); background: color-mix(in srgb, var(--green) 12%, var(--paper)); border: 1px solid var(--green); border-radius: var(--radius); text-decoration: none }
  .provider-links a:hover, .provider-links a:focus-visible { text-decoration: underline }

  .settings-nav {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    flex-wrap: wrap;
    padding: var(--space-2) 0;
    border-bottom: 1px solid var(--line);
    margin-bottom: var(--space-3);
    position: sticky;
    top: 0;
    background: var(--paper);
    z-index: 10;
  }

  .nav-pill {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    background: color-mix(in srgb, var(--ink) 4%, var(--paper));
    border: 1px solid color-mix(in srgb, var(--ink) 16%, var(--line));
    border-radius: var(--radius);
    color: var(--ink);
    padding: var(--space-2) var(--space-3);
    min-height: 42px;
    font-size: var(--ui-size);
    font-family: var(--font-mono);
    font-weight: 500;
    cursor: pointer;
    text-transform: lowercase;
    box-shadow: 0 1px 2px rgba(0, 0, 0, 0.04);
    transition: all var(--dur-fast) ease-out;
  }

  .nav-pill:hover:not(.active) {
    color: var(--ink);
    border-color: var(--ink);
    background: color-mix(in srgb, var(--ink) 8%, var(--paper));
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.08);
  }

  .nav-pill.active {
    color: var(--ink);
    border-color: var(--green);
    background: color-mix(in srgb, var(--green) 12%, var(--paper));
    font-weight: 600;
    box-shadow: 0 2px 4px rgba(0, 0, 0, 0.09);
  }

  .nav-pill.active:hover {
    color: var(--ink);
    border-color: var(--green);
    background: color-mix(in srgb, var(--green) 20%, var(--paper));
  }

  .nav-pill:focus-visible {
    outline: 2px solid var(--green);
    outline-offset: 2px;
  }

  .settings-group {
    display: grid;
    gap: var(--space-4);
    margin-bottom: var(--space-6);
    scroll-margin-top: 76px;
  }

  .group-title {
    display: flex;
    align-items: baseline;
    gap: var(--space-2);
    border-bottom: 1.5px solid color-mix(in srgb, var(--green) 35%, var(--line));
    padding-bottom: var(--space-3);
    margin-top: var(--space-5);
    margin-bottom: var(--space-3);
  }

  .group-kicker {
    color: var(--green);
    font-size: var(--ui-size);
    font-weight: 700;
    letter-spacing: 0.05em;
  }

  .group-title h2 {
    font-size: var(--ui-size);
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    margin: 0;
    color: var(--ink);
  }

  .sec-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-3);
  }

  .sec-head .link {
    flex: none;
  }

  .seg {
    display: inline-flex;
    border: 1px solid var(--line);
    border-radius: var(--radius);
    overflow: hidden;
    width: fit-content;
  }

  .seg button {
    background: color-mix(in srgb, var(--ink) 4%, var(--paper));
    border: none;
    border-right: 1px solid var(--line);
    padding: var(--space-2) var(--space-3);
    min-height: 44px;
    font-family: var(--font-mono);
    font-size: var(--ui-size);
    font-weight: 500;
    color: var(--ink-soft);
    cursor: pointer;
    transition: background var(--dur-fast) ease-out, color var(--dur-fast) ease-out, border-color var(--dur-fast) ease-out;
  }
  .seg button:last-child {
    border-right: none;
  }
  .seg button:hover:not(.sel):not([aria-checked="true"]) {
    color: var(--ink);
    background: color-mix(in srgb, var(--ink) 8%, var(--paper));
  }
  .seg button.sel,
  .seg button[aria-checked="true"] {
    background: var(--green);
    color: var(--paper);
    border-color: var(--green);
    font-weight: 600;
  }
  .seg button.sel:hover,
  .seg button[aria-checked="true"]:hover {
    background: color-mix(in srgb, var(--green) 90%, var(--ink));
    color: var(--paper);
  }

  .jingle-toggles {
    display: grid;
    gap: var(--space-2);
    margin-top: var(--space-1);
  }

  .toggle-label {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    font-size: var(--ui-size);
    color: var(--ink);
    cursor: pointer;
  }

  .toggle-label input[type='checkbox'] {
    accent-color: var(--green);
    width: 16px;
    height: 16px;
    cursor: pointer;
  }

  .back {
    display: inline-flex;
    align-items: center;
    gap: var(--space-1);
    background: transparent;
    border: 1px solid var(--line);
    border-radius: var(--radius);
    color: var(--ink-soft);
    padding: var(--space-1) var(--space-2);
    cursor: pointer;
    font-size: var(--ui-size);
  }

  .back:hover {
    color: var(--ink);
    border-color: var(--ink-soft);
  }

  .save-note {
    color: var(--ink-soft);
    font-size: var(--ui-size);
    margin: var(--space-2) 0 0;
  }
  .save-note.ok {
    color: var(--green);
  }
  .save-note.err {
    color: var(--danger);
  }

  section {
    border: 1px solid var(--line);
    border-radius: var(--radius);
    padding: var(--space-5);
    display: grid;
    gap: var(--space-4);
    background: color-mix(in srgb, var(--paper) 4%, transparent);
  }

  h3 {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    font-size: var(--ui-size);
    color: var(--ink);
    text-transform: lowercase;
    margin: 0;
  }

  .opt {
    display: grid;
    gap: var(--space-2);
    padding: var(--space-1) 0;
  }

  .opt + .opt {
    border-top: 1px solid color-mix(in srgb, var(--line) 40%, transparent);
    padding-top: var(--space-3);
  }

  .ctl-row {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: var(--space-2);
  }

  .lab {
    color: var(--ink-soft);
  }

  .readout {
    color: var(--ink);
  }

  .feed-url {
    display: block;
    font-size: var(--ui-size);
    color: var(--ink);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .link {
    background: transparent;
    border: none;
    padding: 0;
    cursor: pointer;
    min-height: 28px;
    color: var(--ink-soft);
    font-family: var(--font-mono);
    font-size: var(--ui-size);
    text-decoration: underline;
    text-decoration-color: var(--line);
  }
  .link:hover { color: var(--green); }

  .key-readout {
    font-size: var(--ui-size);
    color: var(--ink-soft);
    display: block;
    margin: var(--space-2) 0;
  }

  .help {
    color: var(--ink-soft);
    font-size: var(--ui-size);
    line-height: 1.45;
    margin: 0;
  }

  select,
  .text-in {
    font-family: var(--font-mono);
    font-size: var(--ui-size);
    background-color: color-mix(in srgb, var(--ink) 4%, transparent);
    color: var(--ink);
    border: 1px solid var(--line);
    border-radius: var(--radius);
    padding: var(--space-1) var(--space-2);
    max-width: 100%;
    width: 100%;
    box-sizing: border-box;
    transition: border-color var(--dur-fast) ease-out, background-color var(--dur-fast) ease-out;
  }

  select {
    padding-right: 28px;
    cursor: pointer;
  }

  select:hover,
  .text-in:hover {
    border-color: var(--ink-soft);
    background-color: color-mix(in srgb, var(--ink) 7%, transparent);
  }

  .text-in::placeholder {
    color: var(--ink-soft);
  }

  .prompt-box {
    font-family: var(--font-mono);
    font-size: var(--ui-size);
    line-height: 1.5;
    background: transparent;
    color: var(--ink);
    border: 1px solid var(--line);
    border-radius: var(--radius);
    padding: var(--space-2);
    resize: vertical;
    width: 100%;
  }

  select:focus-visible,
  .text-in:focus-visible,
  .prompt-box:focus-visible {
    outline: 2px solid var(--green);
    outline-offset: 2px;
  }

  input[type='range']:focus-visible {
    outline: 2px solid var(--green);
    outline-offset: 2px;
  }

  .back:focus-visible,
  .link:focus-visible {
    outline: 2px solid var(--green);
    outline-offset: 2px;
  }

  .engine-line {
    color: var(--ink-soft);
  }

  .engine-detail {
    margin-top: var(--space-2);
    padding: var(--space-2) var(--space-3);
    border-left: 2px solid var(--line);
    display: grid;
    gap: var(--space-1);
    animation: fadein 180ms ease-out;
  }

  .detail-badge {
    font-size: var(--ui-size);
    color: var(--ink-soft);
    display: flex;
    align-items: center;
    gap: var(--space-1);
  }

  .badge-tag {
    color: var(--ink);
    border: 1px solid var(--line);
    padding: 1px 6px;
    border-radius: var(--radius);
  }

  .detail-body {
    font-size: var(--ui-size);
    color: var(--ink-soft);
    line-height: 1.45;
    margin: 0;
  }

  .detail-body.note {
    font-style: italic;
    color: var(--ink-soft);
  }

  .llm-status {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    margin-top: var(--space-1);
    font-size: var(--ui-size);
    color: var(--ink-soft);
  }

  .status-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    border: 1px solid var(--line);
    background: transparent;
    flex: none;
    transition: background var(--dur-fast) ease-out, border-color var(--dur-fast) ease-out;
  }

  .llm-status.checking .status-dot {
    background: var(--ink-soft);
    border-color: var(--ink-soft);
    animation: pulse 1.2s ease-in-out infinite;
  }

  .llm-status.ok .status-dot {
    background: var(--green);
    border-color: var(--green);
  }

  .llm-status.offline .status-dot {
    background: var(--danger);
    border-color: var(--danger);
  }

  .llm-status.unknown .status-dot {
    background: var(--ink-soft);
    border-color: var(--ink-soft);
  }

  .status-text {
    font-size: var(--ui-size);
  }

  @keyframes pulse {
    0%, 100% { opacity: 1; }
    50% { opacity: 0.4; }
  }

  @keyframes fadein {
    from {
      opacity: 0;
      transform: translateY(-2px);
    }
    to {
      opacity: 1;
      transform: translateY(0);
    }
  }

  .v4v-breakdown-card {
    background: color-mix(in srgb, var(--ink) 2%, var(--paper));
    border: 1px solid color-mix(in srgb, var(--ink) 12%, var(--line));
    border-radius: var(--radius);
    padding: var(--space-3);
    margin-bottom: var(--space-3);
    display: grid;
    gap: var(--space-2);
  }

  .v4v-recipient-card {
    background: color-mix(in srgb, var(--ink) 2%, var(--paper));
    border: 1px solid var(--line);
    border-radius: var(--radius);
    padding: var(--space-3);
    display: grid;
    gap: var(--space-2);
    margin-bottom: var(--space-3);
    box-shadow: 0 1px 2px rgba(0, 0, 0, 0.03);
  }

  .v4v-card-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-2);
  }

  .v4v-title-wrap {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    flex-wrap: wrap;
  }

  .v4v-badge-locked {
    font-size: calc(var(--ui-size) * 0.78);
    font-weight: 500;
    color: var(--green);
    border: 1px solid color-mix(in srgb, var(--green) 35%, var(--line));
    background: color-mix(in srgb, var(--green) 8%, transparent);
    padding: 1px 6px;
    border-radius: var(--radius);
    display: inline-flex;
    align-items: center;
    gap: 4px;
    letter-spacing: 0.02em;
  }

  .readonly-input {
    opacity: 0.85;
    background: color-mix(in srgb, var(--ink) 2%, var(--paper)) !important;
    border-style: dashed !important;
    cursor: not-allowed;
  }

  .v4v-card-title {
    font-size: var(--ui-size);
    font-weight: 600;
    color: var(--ink);
    letter-spacing: 0.01em;
  }

  .v4v-input {
    width: 100%;
    min-height: 44px;
    background: color-mix(in srgb, var(--ink) 4%, var(--paper));
    border: 1px solid color-mix(in srgb, var(--ink) 18%, var(--line));
    border-radius: var(--radius);
    padding: var(--space-2) var(--space-3);
    font-size: var(--ui-size);
    color: var(--ink);
    box-shadow: inset 0 1px 2px rgba(0, 0, 0, 0.05);
  }

  .v4v-input:focus-visible {
    outline: 2px solid var(--green);
    outline-offset: 2px;
    border-color: var(--green);
  }

  .v4v-help {
    color: color-mix(in srgb, var(--ink) 75%, transparent);
    font-size: calc(var(--ui-size) * 0.85);
    line-height: 1.4;
    margin: 0;
  }

  .pct-unit {
    color: var(--ink-soft);
    font-size: calc(var(--ui-size) * 0.9);
    font-weight: 500;
  }

  .split-bar-wrap {
    display: flex;
    width: 100%;
    height: 8px;
    border-radius: var(--radius);
    overflow: hidden;
    background: var(--line);
    margin: var(--space-1) 0;
  }

  .split-bar-creator {
    background: var(--green);
    transition: width var(--dur-fast) ease-out;
  }

  .split-bar-source {
    background: var(--paper-warm, #d97706);
    opacity: 0.85;
    transition: width var(--dur-fast) ease-out;
  }

  .split-bar-app {
    background: var(--ink-soft);
    opacity: 0.6;
    transition: width var(--dur-fast) ease-out;
  }

  .split-pct-box {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: color-mix(in srgb, var(--ink) 4%, var(--paper));
    border: 1px solid color-mix(in srgb, var(--ink) 18%, var(--line));
    border-radius: var(--radius);
    padding: var(--space-1) var(--space-2);
    min-height: 38px;
  }

  .pct-in {
    width: 58px;
    min-width: 58px;
    text-align: right;
    background: transparent;
    border: none;
    color: var(--ink);
    font-weight: 600;
    font-size: var(--ui-size);
    padding: 2px 4px;
  }

  .pct-in:focus-visible {
    outline: 2px solid var(--green);
    outline-offset: 2px;
  }

  .split-presets {
    display: flex;
    gap: var(--space-2);
    flex-wrap: wrap;
    margin-top: var(--space-1);
  }

  .preset-btn {
    font-size: calc(var(--ui-size) * 0.9);
    background: color-mix(in srgb, var(--ink) 4%, var(--paper));
    color: var(--ink);
    border: 1px solid color-mix(in srgb, var(--ink) 16%, var(--line));
    border-radius: var(--radius);
    padding: var(--space-1) var(--space-2);
    min-height: 36px;
    cursor: pointer;
    font-weight: 500;
    transition: all var(--dur-fast) ease-out;
  }

  .preset-btn:hover:not(.active) {
    border-color: var(--ink);
    background: color-mix(in srgb, var(--ink) 8%, var(--paper));
  }

  .preset-btn.active {
    color: var(--ink);
    border-color: var(--green);
    background: color-mix(in srgb, var(--green) 12%, var(--paper));
    font-weight: 600;
  }

  .preset-btn.active:hover {
    color: var(--ink);
    border-color: var(--green);
    background: color-mix(in srgb, var(--green) 20%, var(--paper));
  }

  .style-section {
    display: grid;
    gap: var(--space-3);
  }

  .style-group {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    margin-bottom: var(--space-2);
  }

  .group-label {
    font-size: calc(var(--ui-size) * 0.8);
    color: var(--ink-soft);
    min-width: 3.5rem;
  }

  .seg-wrap {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(7.5em, 1fr));
    gap: var(--space-2);
    flex: 1;
  }

  .seg-wrap button {
    text-align: center;
  }

  .g-learn .seg button.sel { color: var(--paper); border-color: var(--style-learn); background: var(--style-learn); }
  .g-mood .seg button.sel { color: var(--paper); border-color: var(--style-mood); background: var(--style-mood); }
  .g-drama .seg button.sel { color: var(--paper); border-color: var(--style-drama); background: var(--style-drama); }
  .g-play .seg button.sel { color: var(--paper); border-color: var(--style-play); background: var(--style-play); }
  .g-solo .seg button.sel { color: var(--paper); border-color: var(--ink); background: var(--ink); }
  .g-custom .seg button.sel { color: var(--paper); border-color: var(--green); background: var(--green); }
  .style-section.g-custom .styledoc-box { border-color: var(--green); }

  .custom-row .custom-name {
    color: var(--ink);
    font-weight: 600;
  }
  .custom-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--space-3);
  }

  .styledoc-box {
    display: grid;
    justify-items: center;
    gap: var(--space-2);
    border: 1px solid var(--line);
    border-radius: var(--radius);
    padding: var(--space-4);
    margin-top: var(--space-3);
    animation: styledocFade var(--dur-slow) ease-out;
    background: color-mix(in srgb, var(--paper) 4%, transparent);
  }

  .styledoc-text {
    margin: 0;
    font-family: var(--font-serif);
    font-style: italic;
    font-size: calc(var(--ui-size) * 1.08);
    color: var(--ink);
    text-align: center;
    max-width: 34em;
    line-height: 1.45;
  }

  @keyframes styledocFade {
    from { opacity: 0; transform: translateY(2px); }
    to { opacity: 1; transform: translateY(0); }
  }

  .style-section.g-learn .styledoc-box { border-color: var(--style-learn); }
  .style-section.g-mood .styledoc-box { border-color: var(--style-mood); }
  .style-section.g-drama .styledoc-box { border-color: var(--style-drama); }
  .style-section.g-play .styledoc-box { border-color: var(--style-play); }

  .note {
    color: var(--ink-soft);
  }

  .model-chips {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .model-chip {
    font-size: var(--ui-size);
    border-radius: var(--radius-sm);
    max-width: 100%;
    overflow-wrap: anywhere;
    white-space: normal;
    padding: 3px 8px;
    border: 1px solid var(--line);
    background: transparent;
    color: inherit;
    cursor: pointer;
  }
  .plugin-drawer-btn {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: transparent;
    border: 1px solid var(--line);
    border-radius: var(--radius);
    color: var(--ink-soft);
    padding: 6px 12px;
    cursor: pointer;
    min-height: 36px;
    font-size: var(--ui-size);
  }

  .plugin-drawer-btn:hover {
    border-color: var(--ink);
    color: var(--ink);
  }

  .plugin-drawer-btn:focus-visible {
    outline: 2px solid var(--green);
    outline-offset: 2px;
  }

  .music-status-rows {
    display: grid;
    gap: var(--space-2);
    margin-top: var(--space-1);
  }

  .music-track-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-2);
    padding: var(--space-2) var(--space-3);
    background: color-mix(in srgb, var(--ink) 4%, var(--paper));
    border: 1px solid color-mix(in srgb, var(--ink) 12%, var(--line));
    border-radius: var(--radius);
  }

  .track-tag {
    color: var(--ink-soft);
    font-size: var(--ui-size);
    font-weight: 600;
    min-width: 3.5rem;
  }

  .track-desc {
    color: var(--ink);
    font-size: var(--ui-size);
    flex: 1;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .probe-btn {
    display: inline-flex;
    align-items: center;
    gap: var(--space-1);
    background: color-mix(in srgb, var(--ink) 6%, var(--paper));
    border: 1px solid var(--line);
    border-radius: var(--radius);
    color: var(--ink);
    padding: var(--space-1) var(--space-2);
    font-size: calc(var(--ui-size) * 0.85);
    font-family: var(--font-mono);
    cursor: pointer;
    transition: all var(--dur-fast) ease-out;
  }

  .probe-btn:hover:not(.active) {
    color: var(--ink);
    border-color: var(--green);
    background: color-mix(in srgb, var(--green) 8%, var(--paper));
  }

  .probe-btn.active {
    color: var(--ink);
    border-color: var(--green);
    background: color-mix(in srgb, var(--green) 12%, var(--paper));
    font-weight: 600;
  }

  .probe-btn.active:hover {
    color: var(--ink);
    border-color: var(--green);
    background: color-mix(in srgb, var(--green) 20%, var(--paper));
  }

  .music-import-box {
    display: grid;
    gap: var(--space-2);
    margin-top: var(--space-2);
    padding: var(--space-3);
    border: 1px dashed color-mix(in srgb, var(--ink) 20%, var(--line));
    border-radius: var(--radius);
    background: color-mix(in srgb, var(--paper) 2%, transparent);
  }

  .import-kind-row {
    display: flex;
    align-items: center;
    gap: var(--space-3);
  }

  .import-input-row {
    display: flex;
    gap: var(--space-2);
    align-items: center;
    flex-wrap: wrap;
  }

  .music-url-input {
    flex: 1;
    min-width: 14rem;
    min-height: 38px;
    padding: var(--space-1) var(--space-3);
    border: 1px solid var(--line);
    border-radius: var(--radius);
    background: var(--paper);
    color: var(--ink);
    font-size: var(--ui-size);
  }

  .music-url-input:focus {
    outline: 2px solid var(--green);
    border-color: var(--green);
  }

  .import-btn {
    background: var(--green);
    color: var(--paper);
    border: 1px solid var(--green);
    border-radius: var(--radius);
    padding: var(--space-1) var(--space-3);
    min-height: 38px;
    cursor: pointer;
    font-size: var(--ui-size);
    font-family: var(--font-mono);
    font-weight: 500;
    transition: all var(--dur-fast) ease-out;
  }

  .import-btn:hover:not(:disabled) {
    background: color-mix(in srgb, var(--green) 85%, var(--ink));
    border-color: var(--green);
    color: var(--paper);
  }

  .import-btn:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }

  .import-msg {
    font-size: var(--ui-size);
    margin: var(--space-1) 0 0;
  }

  .import-msg.ok {
    color: var(--green);
  }

  .import-msg.err {
    color: var(--danger);
  }

  @media (max-width: 600px) {
    .settings-screen {
      min-width: 0;
      max-width: 100%;
      width: 100%;
    }
    .settings-screen * {
      min-width: 0;
    }
    .ctl-row {
      flex-direction: column;
      align-items: flex-start;
      gap: var(--space-2);
    }
    .seg {
      flex-wrap: wrap;
      max-width: 100%;
    }
    .seg button {
      flex: 1 1 auto;
      border-bottom: 1px solid var(--line);
    }
    .music-track-row {
      flex-wrap: wrap;
      gap: var(--space-2);
    }
    .import-input-row {
      flex-direction: column;
      align-items: stretch;
      gap: var(--space-2);
    }
    .music-url-input {
      min-width: 0;
      width: 100%;
    }
    .import-btn {
      width: 100%;
      text-align: center;
      justify-content: center;
    }
  }

  /* ---- distribution (section 04) ---- */
  .group-help {
    margin: calc(var(--space-2) * -1) 0 0;
  }
  .new-show-trigger {
    display: inline-flex;
    align-items: center;
    gap: var(--space-1);
    font-size: calc(var(--ui-size) * 0.88);
  }
  .new-show-card {
    border-left: 3px solid var(--green);
    margin-bottom: var(--space-3);
  }
  .new-show-actions {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    margin-top: var(--space-2);
  }
  .show-ctl-actions {
    display: inline-flex;
    align-items: center;
    gap: var(--space-3);
  }
  .delete-show-trigger {
    color: var(--danger);
    font-size: calc(var(--ui-size) * 0.85);
    display: inline-flex;
    align-items: center;
    gap: 3px;
  }
  .delete-show-trigger:hover {
    color: var(--danger-fill);
    text-decoration: underline;
  }
  .confirm-box.delete-confirm-box {
    border-left: 3px solid var(--danger);
  }
  .probe-btn.danger {
    background: var(--danger);
    border-color: var(--danger);
    color: #ffffff;
  }
  .probe-btn.danger:hover:not(:disabled) {
    background: var(--danger-fill);
    border-color: var(--danger-fill);
    color: #ffffff;
  }
  .show-card-boxed {
    border: 1px solid var(--line) !important;
    border-radius: var(--radius);
    padding: var(--space-4);
    margin-bottom: var(--space-3);
    background: color-mix(in srgb, var(--ink) 2%, var(--paper));
  }
  .show-card-head {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    flex-wrap: wrap;
    gap: var(--space-2) var(--space-3);
  }
  .show-title-group {
    display: flex;
    align-items: flex-start;
    gap: var(--space-2);
    flex: 1 1 260px;
    min-width: 0;
    flex-wrap: wrap;
  }
  .show-meta-actions {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    flex-wrap: wrap;
    margin-left: auto;
  }
  .show-card-body {
    margin-top: var(--space-3);
    padding-top: var(--space-3);
    border-top: 1px solid color-mix(in srgb, var(--line) 30%, transparent);
    display: grid;
    gap: var(--space-3);
  }
  .show-desc-help {
    margin: 0;
  }
  .show-fields-help {
    margin: 0;
  }
  .show-type-badge {
    display: inline-flex;
    align-items: center;
    font-size: calc(var(--ui-size) * 0.78);
    padding: 1px 6px;
    border-radius: var(--radius);
    border: 1px solid var(--line);
    background: color-mix(in srgb, var(--ink) 5%, var(--paper));
    color: var(--ink-soft);
    font-weight: 500;
    white-space: nowrap;
    margin-top: 2px;
  }
  .show-fields label.desc-lab {
    align-self: start;
    padding-top: var(--space-2);
  }
  .feed-url-block {
    display: grid;
    gap: var(--space-1);
    margin-top: var(--space-3);
    padding-top: var(--space-3);
    border-top: 1px solid color-mix(in srgb, var(--line) 30%, transparent);
  }
  .feed-url-label {
    color: var(--ink-soft);
    font-size: calc(var(--ui-size) * 0.9);
  }
  .feed-url-box {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    border: 1px solid var(--line);
    border-radius: var(--radius);
    padding: var(--space-1) var(--space-2);
    background: var(--paper);
    min-width: 0;
  }
  .feed-url-code {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--ink);
    font-family: var(--font-mono);
    font-size: calc(var(--ui-size) * 0.9);
  }
  .feed-copy-btn {
    min-width: 28px;
    display: inline-flex;
    align-items: center;
    gap: 4px;
    background: transparent;
    border: none;
    padding: 0;
    cursor: pointer;
    color: var(--ink-soft);
    font-family: var(--font-mono);
    font-size: calc(var(--ui-size) * 0.9);
    text-decoration: underline;
    text-decoration-color: var(--line);
    flex: none;
    min-height: 24px;
  }
  .feed-copy-btn:hover {
    color: var(--green);
  }
  .link-unstyled {
    background: none;
    border: none;
    padding: 0;
    cursor: pointer;
    text-align: left;
    color: inherit;
    font: inherit;
  }
  .show-toggle-btn {
    display: inline-flex;
    align-items: flex-start;
    gap: var(--space-2);
    font-size: var(--ui-size);
  }
  .show-toggle-btn :global(.lucide) {
    margin-top: 2px;
    flex-shrink: 0;
  }
  .show-status-pill {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    font-size: calc(var(--ui-size) * 0.85);
    padding: 1px 6px;
    border-radius: var(--radius);
    border: 1px solid var(--line);
    color: var(--ink-soft);
    background: var(--paper);
  }
  .show-status-pill.active-feed {
    border-color: var(--green);
    color: var(--green);
    background: color-mix(in srgb, var(--green) 8%, var(--paper));
  }
  .dir-accordion {
    margin-top: var(--space-2);
    border: 1px solid var(--line);
    border-radius: var(--radius);
    padding: var(--space-2) var(--space-3);
    background: color-mix(in srgb, var(--paper) 4%, transparent);
  }
  .dir-toggle-btn {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    font-size: var(--ui-size);
    color: var(--ink-soft);
    cursor: pointer;
    width: 100%;
    text-align: left;
  }
  .dir-toggle-btn:hover {
    color: var(--ink);
  }
  .dir-content {
    margin-top: var(--space-2);
    display: grid;
    gap: var(--space-2);
    padding-top: var(--space-2);
    border-top: 1px solid color-mix(in srgb, var(--line) 40%, transparent);
  }
  .show-reach .show-name {
    color: var(--ink);
    font-weight: 600;
  }
  .confirm-box {
    display: grid;
    gap: var(--space-2);
    padding: var(--space-3);
    border: 1px solid var(--line);
    border-left: 3px solid var(--green);
    border-radius: var(--radius);
    background: color-mix(in srgb, var(--ink) 3%, var(--paper));
  }
  .confirm-box:focus-visible {
    outline: 2px solid var(--green);
    outline-offset: 2px;
  }
  .confirm-title {
    margin: 0;
    color: var(--ink);
    font-weight: 600;
  }
  .confirm-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--space-3);
  }
  .kv {
    display: grid;
    grid-template-columns: 5.5rem minmax(0, 1fr) auto;
    align-items: baseline;
    gap: var(--space-2);
    font-size: calc(var(--ui-size) * 0.9);
  }
  .kv-key {
    color: var(--ink-soft);
  }
  .kv-val {
    color: var(--ink);
    overflow-wrap: anywhere;
    font-family: var(--font-mono);
  }
  .kv-val.secret {
    padding: var(--space-2);
    border: 1px dashed var(--line);
    border-radius: var(--radius);
  }
  .key-link {
    justify-self: start;
  }
  .readout.ok {
    color: var(--green);
  }
  .readout.bad {
    color: var(--danger);
  }
  .dir-links {
    margin: 0;
    padding-left: var(--space-4);
    display: grid;
    gap: var(--space-1);
  }
  .list-ta {
    resize: vertical;
    line-height: 1.5;
  }
  .err {
    color: var(--danger);
  }
  @media (max-width: 520px) {
    .kv {
      grid-template-columns: minmax(0, 1fr) auto;
    }
    .kv-key {
      grid-column: 1 / -1;
    }
  }

  .show-fields {
    display: grid;
    grid-template-columns: 7rem minmax(0, 1fr);
    align-items: center;
    gap: var(--space-2) var(--space-3);
  }
  .show-fields .desc-ta {
    resize: vertical;
    line-height: 1.5;
  }
  @media (max-width: 520px) {
    .show-fields {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>

