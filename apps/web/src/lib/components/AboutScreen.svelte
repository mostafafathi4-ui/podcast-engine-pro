<script lang="ts">
  import { onMount } from 'svelte'
  import { fetchMeta, type Meta } from '../api'

  interface Props {
    onback: () => void
  }

  let { onback }: Props = $props()

  let meta: Meta | null = $state(null)
  let activeSection = $state('story')

  const SECTIONS = [
    { id: 'story', label: 'معرفی' },
    { id: 'rooms', label: 'بخش‌ها' },
    { id: 'clips', label: 'برش صدا' },
    { id: 'shows', label: 'برنامه‌ها' },
    { id: 'identity', label: 'نوستر و حمایت' },
    { id: 'engines', label: 'موتورها' },
    { id: 'manifesto', label: 'دیدگاه' }
  ]

  onMount(() => {
    fetchMeta().then((m) => (meta = m)).catch(() => {})

    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            activeSection = entry.target.id
          }
        }
      },
      { rootMargin: '-80px 0px -60% 0px', threshold: 0.1 }
    )

    for (const sec of SECTIONS) {
      const el = document.getElementById(sec.id)
      if (el) observer.observe(el)
    }

    return () => observer.disconnect()
  })

  function scrollToSection(e: MouseEvent, id: string) {
    e.preventDefault()
    const el = document.getElementById(id)
    if (!el) return
    const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches
    el.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' })
  }

  function scrollToTop() {
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }
</script>

<div class="about-page">
  <!-- Sticky Quick-Jump & Breadcrumb Bar -->
  <nav class="sticky-nav" aria-label="دسترسی سریع">
    <div class="sticky-nav-inner">
      <div class="sticky-breadcrumb mono">
        <span class="sticky-app">پادکست سازیتو</span>
        <span class="sticky-sep">/</span>
        <span class="sticky-cur">حدود</span>
        <span class="sticky-sep">/</span>
        <span class="sticky-sec">{activeSection}</span>
      </div>
      <div class="sticky-pills mono">
        {#each SECTIONS as sec}
          <button
            type="button"
            class="jump-pill"
            class:active={activeSection === sec.id}
            onclick={(e) => scrollToSection(e, sec.id)}
          >
            {sec.label}
          </button>
        {/each}
      </div>
      <button type="button" class="jump-top-btn mono" onclick={scrollToTop} title="بالای صفحه" aria-label="↑ بالا، رفتن به ابتدای صفحه">
        ↑ بالا
      </button>
    </div>
  </nav>

  <div class="about-content">
    <section id="story" class="about-sec">
      <p class="hook">مقاله، پژوهش یا یادداشت خود را به پادکست تبدیل کنید.</p>

      <p>لینک‌ها، فایل‌های PDF، تصویر و یادداشت را کنار هم بگذارید.</p>

      <p>برای دریافت قسمت‌های تازه، خوراک اضافه کنید.</p>
    </section>

    <section id="rooms" class="about-sec">
      <h2>بخش‌های پادکست سازیتو</h2>

      <p><a class="nav-link" href="/">صفحهٔ ساخت</a> برای افزودن منبع، انتخاب سبک و ساخت پادکست است.</p>

      <p><a class="nav-link" href="#watchlist">پایش خوراک‌ها</a> مطالب تازه را خودکار به قسمت تبدیل می‌کند.</p>

      <p><a class="nav-link" href="#library">کتابخانه</a> قسمت‌ها و متن گفت‌وگوها را نگه می‌دارد.</p>

      <p><a class="nav-link" href="#settings">تنظیمات پیشرفته</a> پیش‌فرض‌های نگارش، صدا و انتشار را کنترل می‌کند.</p>
      <p><a class="nav-link" href="#agents">صفحهٔ دستیارها</a> راهنمای اتصال از طریق MCP و رابط برنامه‌نویسی است.</p>
    </section>

    <section id="dialogue" class="about-sec feature-box">
      <h2>گفت‌وگویی طبیعی</h2>
      <p>هر سبک، نقش و ریتم خاص خودش را دارد.</p>
      <p class="deep-link-row mono">
        <a class="faq-link" href="#faq#natural-dialogue">راهنمای نقش‌ها و ریتم ←</a>
      </p>
    </section>

    <section id="clips" class="about-sec feature-box">
      <h2>برش و اشتراک صدا</h2>
      <p>بخش دلخواه را از متن انتخاب و به برش صوتی تبدیل کنید.</p>
      <p class="deep-link-row mono">
        <a class="faq-link" href="#faq#audio-clips">راهنمای برش صدا ←</a>
      </p>
    </section>


    <section id="shows" class="about-sec feature-box">
      <h2>برنامه‌ها و خوراک‌های شخصی</h2>
      <p>قسمت‌ها را در مجموعه‌ها مرتب کنید و با برنامهٔ پادکست خود بشنوید.</p>
      <p class="deep-link-row mono">
        <a class="faq-link" href="#faq#podcast-channels">راهنمای خوراک ←</a>
      </p>
    </section>

    <section id="identity" class="about-sec">
      <h2>هویت مستقل و حمایت مالی</h2>
      <p>با کلید عمومی نوستر می‌توانید هویت خود را متصل کنید.</p>
      <p class="deep-link-row mono">
        <a class="faq-link" href="#faq#nostr-section">راهنمای نوستر ←</a>
      </p>
    </section>

    <section id="engines" class="about-sec feature-box">
      <h2>انتخاب محل پردازش</h2>
      <p>موتور محلی متناسب با زبان و سخت‌افزار خود را انتخاب کنید.</p>
      <p class="deep-link-row mono">
        <a class="faq-link" href="#faq#voice-engines">راهنمای انتخاب موتور ←</a>
      </p>
    </section>

    <section id="manifesto" class="about-sec">
      <h2>چرا میزبانی شخصی؟</h2>
      <p>منابع و خروجی‌ها در اختیار خودتان است.</p>

      <h2>روی یک دستگاه</h2>
      <p>برای استفادهٔ محلی، رایانه و موتور سازگار کافی است.</p>

      <h2>هزینهٔ ساخت</h2>
      <p>پردازش محلی هزینهٔ درخواست ابری ندارد؛ خدمات ابری ممکن است هزینه داشته باشند.</p>

      <h2>شفافیت</h2>
      <p>می‌توانید متن را پیش از تولید صدا بررسی کنید.</p>
    </section>

    <p class="mono backline">
      <button class="link mono" onclick={onback}>بازگشت</button>
      <a class="link mono" href="#faq">راهنمای فنی ←</a>
    </p>
  </div>
</div>

<style>
  .about-page {
    width: 100%;
    min-height: 100vh;
  }

  .sticky-nav {
    position: sticky;
    top: 0;
    z-index: 50;
    background: color-mix(in srgb, var(--paper) 92%, transparent);
    backdrop-filter: blur(12px);
    -webkit-backdrop-filter: blur(12px);
    border-bottom: 1px solid var(--line);
    padding: var(--space-2) var(--space-4);
  }

  .sticky-nav-inner {
    max-width: var(--content-max-width);
    margin: 0 auto;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-3);
  }

  .sticky-breadcrumb {
    font-size: calc(var(--ui-size) * 0.85);
    color: var(--ink-soft);
    display: flex;
    align-items: center;
    gap: var(--space-1);
    white-space: nowrap;
  }

  .sticky-app {
    color: var(--ink);
    font-weight: 500;
  }

  .sticky-sep {
    color: var(--line);
  }

  .sticky-sec {
    color: var(--green);
    font-weight: 500;
  }

  .sticky-pills {
    display: flex;
    align-items: center;
    gap: var(--space-1);
    overflow-x: auto;
    scrollbar-width: none;
    -webkit-overflow-scrolling: touch;
    padding: 2px 0;
  }

  .sticky-pills::-webkit-scrollbar {
    display: none;
  }

  .jump-pill {
    background: transparent;
    border: 1px solid transparent;
    color: var(--ink-soft);
    font-size: calc(var(--ui-size) * 0.78);
    padding: 3px 8px;
    border-radius: var(--radius);
    cursor: pointer;
    white-space: nowrap;
    transition: all 120ms ease;
  }

  .jump-pill:hover {
    color: var(--ink);
    background: color-mix(in srgb, var(--ink) 6%, transparent);
    border-color: var(--line);
  }

  .jump-pill.active {
    color: var(--ink);
    background: color-mix(in srgb, var(--green) 12%, transparent);
    border-color: color-mix(in srgb, var(--green) 30%, transparent);
    font-weight: 600;
  }

  .jump-top-btn {
    background: color-mix(in srgb, var(--ink) 6%, transparent);
    border: 1px solid var(--line);
    color: var(--ink);
    font-size: calc(var(--ui-size) * 0.78);
    padding: 4px 10px;
    border-radius: var(--radius);
    cursor: pointer;
    white-space: nowrap;
    flex: none;
  }

  .jump-top-btn:hover {
    color: var(--green);
    border-color: var(--green);
    background: color-mix(in srgb, var(--green) 10%, transparent);
  }

  .about-content {
    max-width: var(--content-max-width);
    margin: 0 auto;
    padding: var(--space-6) var(--space-4);
  }

  .about-sec {
    scroll-margin-top: 60px;
    margin-bottom: var(--space-6);
  }

  .feature-box {
    border-left: 2px solid var(--green);
    padding-left: var(--space-4);
    margin: var(--space-5) 0;
  }

  .deep-link-row {
    margin-top: var(--space-2);
  }

  .faq-link {
    color: var(--green);
    font-size: calc(var(--ui-size) * 0.88);
    text-decoration: underline;
    text-decoration-color: color-mix(in srgb, var(--green) 40%, transparent);
    text-underline-offset: 3px;
  }

  .faq-link:hover {
    text-decoration-color: var(--green);
  }

  .hook {
    color: var(--lede-color, var(--ink-soft));
    font-size: var(--lede-size, clamp(0.8rem, 2.2vw, 1.12rem));
    margin: 0 0 1.6rem;
  }

  .nav-link {
    color: var(--ink);
    text-decoration: underline;
    text-decoration-color: var(--ink-soft);
    text-underline-offset: 3px;
  }

  .nav-link:hover {
    color: var(--green);
    text-decoration-color: var(--green);
  }

  h2 {
    font-size: var(--h2-size);
    margin: var(--h2-margin);
    font-weight: var(--h2-weight);
    line-height: var(--h2-line-height);
    text-wrap: var(--h2-text-wrap);
  }

  .backline {
    margin-top: var(--space-6);
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding-top: var(--space-4);
    border-top: 1px solid var(--line);
  }

  .link {
    background: none;
    border: none;
    padding: 0;
    cursor: pointer;
    color: var(--ink-soft);
    text-decoration: underline;
    text-decoration-color: var(--line);
  }

  .link:hover {
    color: var(--green);
  }


  @media (max-width: 640px) {
    .sticky-breadcrumb {
      display: none;
    }
    .sticky-nav-inner {
      gap: var(--space-2);
    }
  }
</style>