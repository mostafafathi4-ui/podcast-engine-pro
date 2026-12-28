<script lang="ts">
  import { writerLabel } from '../timbreHelp'
  import { onMount } from 'svelte'
  import { fetchMeta, type Meta } from '../api'

  let { meta, onback }: { meta: Meta | null; onback: () => void } = $props()

  let retried = $state<Meta | null>(null)
  let activeSection = $state('steps')

  $effect(() => {
    if (!meta && !retried) {
      fetchMeta()
        .then((m) => (retried = m))
        .catch(() => {})
    }
  })
  const info = $derived(meta ?? retried)

  const FAQ_NAV = [
    { id: 'steps', label: 'مراحل' },
    { id: 'templates-vs-styles', label: 'الگوها' },
    { id: 'audio-clips', label: 'برش صدا' },
    { id: 'watchlist-section', label: 'پایش خوراک‌ها' },
    { id: 'podcast-channels', label: 'برنامه‌ها' },
    { id: 'voices-hosts', label: 'صداها' },
    { id: 'voice-engines', label: 'موتورها' },
    { id: 'agents-mcp', label: 'دستیارها' },
    { id: 'nostr-section', label: 'نوستر' },
    { id: 'v4v-fairness', label: 'حمایت' },
    { id: 'bitcoin-vs-crypto', label: 'بیت‌کوین' },
    { id: 'numbers', label: 'ظرفیت‌ها' }
  ]

  const RANGE_LABELS: Record<string, string> = {
    'voice.dialog.count': 'گویندگان هر قسمت',
    'voice.speed': 'سرعت صدا',
    'voice.gap_ms': 'مکث بین نوبت‌ها (میلی‌ثانیه)',
  }

  function fmtRange(r: number[]): string {
    return `${r[0]} تا ${r[1]}`
  }

  onMount(() => {
    let ticking = false

    const updateActiveSection = () => {
      const allSections = Array.from(document.querySelectorAll('.faq-sections > section[id]')) as HTMLElement[]
      if (allSections.length === 0) return

      const nav = document.querySelector('.sticky-nav') as HTMLElement | null
      const navOffset = (nav ? nav.offsetHeight : 56) + 30
      const scrollPos = window.scrollY + navOffset

      const last = allSections[allSections.length - 1]
      if (last && window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 60) {
        activeSection = last.id
        return
      }

      const first = allSections[0]
      let current = first ? first.id : 'steps'
      for (const el of allSections) {
        const top = el.getBoundingClientRect().top + window.scrollY
        if (scrollPos >= top) {
          current = el.id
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

  $effect(() => {
    if (activeSection) {
      const activeBtn = document.querySelector('.jump-pill.active') as HTMLElement | null
      if (activeBtn) {
        activeBtn.scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'center' })
      }
    }
  })

  // in-page anchors must not hit the hash router: unknown hashes eject
  // the faq screen (App.svelte applyHash falls through to compose)
  function goToSection(e: MouseEvent, id: string) {
    e.preventDefault()
    activeSection = id
    const el = document.getElementById(id)
    if (!el) return
    const nav = document.querySelector('.sticky-nav') as HTMLElement | null
    const navHeight = nav ? nav.offsetHeight : 56
    const top = el.getBoundingClientRect().top + window.scrollY - navHeight - 16
    const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches
    window.scrollTo({ top: Math.max(0, top), behavior: reduce ? 'auto' : 'smooth' })
    el.setAttribute('tabindex', '-1')
    el.focus({ preventScroll: true })
  }

  function scrollToTop() {
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  const ranges = $derived(info?.limits?.setting_ranges ?? {})
  const rangeRows = $derived(Object.entries(ranges).filter(([k]) => k in RANGE_LABELS))
</script>

<div class="faq-page">
  <!-- Sticky Quick-Jump & Breadcrumb Bar -->
  <nav class="sticky-nav" aria-label="دسترسی سریع">
    <div class="sticky-nav-inner">
      <div class="sticky-breadcrumb mono">
        <span class="sticky-app">پادکست سازیتو</span>
        <span class="sticky-sep">/</span>
        <span class="sticky-cur">راهنما</span>
        <span class="sticky-sep">/</span>
        <span class="sticky-sec">{activeSection}</span>
      </div>
      <div class="sticky-pills mono">
        {#each FAQ_NAV as item}
          <button
            type="button"
            class="jump-pill"
            class:active={activeSection === item.id}
            onclick={(e) => goToSection(e, item.id)}
          >
            {item.label}
          </button>
        {/each}
      </div>
      <button type="button" class="jump-top-btn mono" onclick={scrollToTop} title="بالای صفحه" aria-label="↑ بالا، رفتن به ابتدای صفحه">
        ↑ بالا
      </button>
    </div>
  </nav>

  <div class="faq-sections">
    <section id="steps">
      <h2>شش مرحلهٔ ساخت</h2>
    <ol class="mono steps">
      <li><span>دریافت</span> خواندن نشانی یا دریافت متن</li>
      <li><span>استخراج</span> جداسازی متن اصلی از صفحه</li>
      <li><span>ترجمه</span> در صورت انتخاب زبان مقصد متفاوت</li>
      <li><span>متن</span> نویسنده، متن را در سبک انتخابی آماده می‌کند.</li>
      <li><span>گویندگی</span> تبدیل هر نوبت به صدای گویندهٔ تعیین‌شده</li>
      <li><span>تدوین</span> ترکیب نوبت‌ها در فایل صوتی نهایی</li>
    </ol>
  </section>

  <nav class="toc" aria-label="بخش‌های راهنما">
    <h2 class="mono toc-title">در این صفحه</h2>
    <ol class="mono toc-list">
      <li><a href="#templates-vs-styles" onclick={(e) => goToSection(e, 'templates-vs-styles')}>الگو و سبک</a></li>
      <li><a href="#current-templates" onclick={(e) => goToSection(e, 'current-templates')}>الگوهای آماده</a></li>
      <li><a href="#new-templates" onclick={(e) => goToSection(e, 'new-templates')}>ترکیب‌های پیشنهادی صدا</a></li>
      <li><a href="#natural-dialogue" onclick={(e) => goToSection(e, 'natural-dialogue')}>گفت‌وگوی طبیعی، نقش و ریتم</a></li>
      <li><a href="#custom-prompts" onclick={(e) => goToSection(e, 'custom-prompts')}>دستورهای دلخواه نگارش</a></li>
      <li><a href="#episode-vs-defaults" onclick={(e) => goToSection(e, 'episode-vs-defaults')}>این قسمت یا پیش‌فرض‌ها</a></li>
      <li><a href="#audio-clips" onclick={(e) => goToSection(e, 'audio-clips')}>ساخت و اشتراک برش</a></li>
      <li><a href="#watchlist-section" onclick={(e) => goToSection(e, 'watchlist-section')}>ساخت خودکار از خوراک</a></li>
      <li><a href="#podcast-channels" onclick={(e) => goToSection(e, 'podcast-channels')}>برنامه‌ها و خوراک‌ها</a></li>
      <li><a href="#listen-screen" onclick={(e) => goToSection(e, 'listen-screen')}>صفحهٔ پخش</a></li>
      <li><a href="#keyboard" onclick={(e) => goToSection(e, 'keyboard')}>میان‌برهای صفحه‌کلید</a></li>
      <li><a href="#content-language" onclick={(e) => goToSection(e, 'content-language')}>محتوا و زبان</a></li>
      <li><a href="#voices-hosts" onclick={(e) => goToSection(e, 'voices-hosts')}>صداها و گویندگان</a></li>
      <li><a href="#jargon" onclick={(e) => goToSection(e, 'jargon')}>اصطلاحات گفتار</a></li>
      <li><a href="#voice-engines" onclick={(e) => goToSection(e, 'voice-engines')}>راهنمای موتورهای صدا</a></li>
      <li><a href="#agents-mcp" onclick={(e) => goToSection(e, 'agents-mcp')}>دستیارها و رابط برنامه‌نویسی</a></li>
      <li><a href="#nostr-section" onclick={(e) => goToSection(e, 'nostr-section')}>هویت نوستر</a></li>
      <li><a href="#v4v-fairness" onclick={(e) => goToSection(e, 'v4v-fairness')}>حمایت مالی</a></li>
      <li><a href="#bitcoin-vs-crypto" onclick={(e) => goToSection(e, 'bitcoin-vs-crypto')}>بیت‌کوین و رمزارزها</a></li>
      <li><a href="#hybrid-engines" onclick={(e) => goToSection(e, 'hybrid-engines')}>پردازش محلی و ابری</a></li>
      <li><a href="#numbers" onclick={(e) => goToSection(e, 'numbers')}>ظرفیت‌ها</a></li>
      <li><a href="#whats-running" onclick={(e) => goToSection(e, 'whats-running')}>موتورهای فعال</a></li>
      <li><a href="#version-data" onclick={(e) => goToSection(e, 'version-data')}>نسخه و داده‌ها</a></li>
    </ol>
  </nav>

  <section id="templates-vs-styles">
    <h2>تفاوت الگو و سبک</h2>
    <dl class="mono facts">
      <div><dt>سبک</dt><dd>نقش‌ها، واژگان و ریتم گفت‌وگو را تعیین می‌کند.</dd></div>
      <div><dt>الگو</dt><dd>میان‌بری برای انتخاب هم‌زمان سبک، قالب و گویندگان است.</dd></div>
      <div><dt>کاربرد الگو</dt><dd>نیازی نیست ترکیب‌های مناسب را به خاطر بسپارید.</dd></div>
      <div><dt>آیا قابل تغییر است؟</dt><dd>بله؛ پس از انتخاب، گزینه‌ها را ویرایش کنید.</dd></div>
    </dl>
  </section>

  <section id="current-templates">
    <h2>الگوهای آماده</h2>
    <dl class="mono facts">
      <div><dt>کلاسیک</dt><dd>گفت‌وگوی متعادل دو نفره</dd></div>
      <div><dt>دوئل</dt><dd>مناظرهٔ دو نفره</dd></div>
      <div><dt>آرامش</dt><dd>روایت مراقبه با یک گوینده</dd></div>
      <div><dt>مرور خبر</dt><dd>گفت‌وگوی جدی دو نفره</dd></div>
      <div><dt>توضیح ساده</dt><dd>پرسش و پاسخ به زبان ساده</dd></div>
    </dl>
  </section>

  <section id="new-templates">
    <h2>ترکیب‌های ویژه</h2>
    <dl class="mono facts">
      <div><dt>مزیت الگو</dt><dd>شروع سریع با تنظیمات هماهنگ</dd></div>
      <div><dt>سه شخصیت</dt><dd>گفت‌وگوی دوستانه با سه گوینده</dd></div>
      <div><dt>جنایی</dt><dd>روایت معمایی دو نفره</dd></div>
      <div><dt>طنز فناوری</dt><dd>نقد طنزآمیز دو نفره</dd></div>
      <div><dt>مراقبه</dt><dd>روایت آرام تک‌نفره</dd></div>
      <div><dt>فراز و فرود احساسی</dt><dd>داستان‌گویی دو نفره</dd></div>
      <div><dt>نجوا</dt><dd>گفت‌وگوی دو نفره با صدای ملایم</dd></div>
    </dl>
  </section>

  <section id="natural-dialogue">
    <h2>گفت‌وگوی طبیعی، نقش و ریتم</h2>
    <dl class="mono facts">
      <div><dt>تقسیم نقش</dt><dd>سهم هر گوینده به سبک وابسته است.</dd></div>
      <div><dt>بازبینی متن</dt><dd>سهم نوبت‌ها پس از نگارش بررسی می‌شود.</dd></div>
      <div><dt>اصلاح توازن</dt><dd>اگر یک نفر بیش از حد صحبت کند، متن نیاز به بازبینی دارد.</dd></div>
      <div><dt>ریتم گفتار</dt><dd>نوبت‌های طولانی برای حفظ ریتم بررسی می‌شوند.</dd></div>
      <div><dt>واکنش‌های کوتاه</dt><dd>میان‌گویی‌ها بخشی از گفت‌وگوی طبیعی‌اند.</dd></div>
      <div><dt>استثناها</dt><dd>سبک‌های آرام مکث بیشتری دارند.</dd></div>
    </dl>
  </section>

  <section id="custom-prompts">
    <h2>دستورهای دلخواه نگارش</h2>
    <dl class="mono facts">
      <div><dt>دستور نگارش چیست؟</dt><dd>هر سبک دستور آماده‌ای دارد که در تنظیمات می‌توانید تغییر دهید.</dd></div>
      <div><dt>مزیت</dt><dd>برای هر سبک می‌توانید دستور مستقلی بنویسید.</dd></div>
      <div><dt>وفاداری به منبع</dt><dd>از نویسنده بخواهید فقط به اطلاعات منبع تکیه کند.</dd></div>
      <div><dt>پیشنهاد</dt><dd>متن پیش‌فرض را کپی و قسمت دلخواه را ویرایش کنید.</dd></div>
      <div><dt>برای هر سبک</dt><dd>تغییرات همان سبک را تحت تأثیر قرار می‌دهد.</dd></div>
    </dl>
  </section>

  <section id="episode-vs-defaults">
    <h2>تنظیمات قسمت و پیش‌فرض‌ها</h2>
    <dl class="mono facts">
      <div><dt>قاعدهٔ انتخاب</dt><dd>شخصی‌سازی در صفحهٔ ساخت تنها روی همان قسمت اثر دارد.</dd></div>
      <div><dt>نشانهٔ تغییر</dt><dd>کنار گزینهٔ تغییریافته امکان بازگشت به پیش‌فرض دارید.</dd></div>
      <div><dt>اولویت</dt><dd>انتخاب همین قسمت، سپس پیش‌فرض‌های شما.</dd></div>
    </dl>
  </section>

  <section id="audio-clips">
    <h2>ساخت و اشتراک برش</h2>
    <dl class="mono facts">
      <div><dt>برای شنوندگان</dt><dd>بخش دلخواه را از متن جدا کنید.</dd></div>
      <div><dt>روش برش</dt><dd>متن را با ماوس یا لمس طولانی انتخاب کنید و برش را بزنید.</dd></div>
      <div><dt>جزئیات فنی</dt><dd>برش بر پایهٔ زمان‌بندی گفتار تولید می‌شود <code>/e/:id/clip/:start-:end</code> و پیوند قابل اشتراک دارد.</dd></div>
      <div><dt>اشتراک در نوستر</dt><dd>پیش‌نویس نقل‌قول را پیش از انتشار بررسی کنید.</dd></div>
    </dl>
  </section>

  <section id="watchlist-section">
    <h2>ساخت خودکار از خوراک</h2>
    <dl class="mono facts">
      <div><dt>روش کار</dt><dd>نشانی خوراک را اضافه و قالب و سبک را مشخص کنید.</dd></div>
      <div><dt>زمان‌بندی</dt><dd>برای هر خوراک می‌توانید زمان ساخت گزیده را تعیین کنید.</dd></div>
      <div><dt>جلوگیری از تکرار</dt><dd>پارامترهای ردیابی از نشانی‌ها حذف می‌شوند.</dd></div>
      <div><dt>گزیده یا جداگانه</dt><dd>یک قسمت برای هر مطلب یا یک قسمت برای چند مطلب بسازید.</dd></div>
      <div><dt>صدای خوراک</dt><dd>برای هر خوراک می‌توانید صداها را جداگانه انتخاب کنید.</dd></div>
      <div><dt>رده‌بندی خوراک</dt><dd>محتوای بزرگسالان را برای هر خوراک جداگانه تعیین کنید.</dd></div>
      <div><dt>نشانی خوراک پادکست</dt><dd>هر خوراک پایش‌شده می‌تواند خروجی جدا داشته باشد.</dd></div>
    </dl>
  </section>


  <section id="podcast-channels">
    <h2>خوراک، مجموعه و خودکارسازی</h2>
    <dl class="mono facts">
      <div><dt>خوراک اصلی و مجموعه‌ها</dt><dd>خوراک اصلی در <code>/feed.xml</code> همهٔ قسمت‌ها را در یک‌جا جمع می‌کند. <code>/:creator/:show/feed.xml</code>.</dd></div>
      <div><dt>قسمت مستقل</dt><dd>نام مجموعه را خالی بگذارید.</dd></div>
      <div><dt>خوراک‌های ورودی</dt><dd>برای پایش خودکار، خوراک آر‌اس‌اس یا اتم اضافه کنید.</dd></div>
      <div><dt>روش اشتراک</dt><dd>در تنظیمات، نشانی خوراک را کپی و به پخش‌کننده بدهید.</dd></div>
      <div><dt>جزئیات فنی</dt><dd>خوراک استاندارد پادکست</dd></div>
    </dl>
  </section>

  <section id="listen-screen">
    <h2>صفحهٔ پخش</h2>
    <dl class="mono facts">
      <div><dt>پخش‌کننده</dt><dd>جلد قسمت و کنترل‌های پخش در دسترس‌اند.</dd></div>
      <div><dt>فصل‌ها</dt><dd>با انتخاب فصل، پخش از ابتدای آن شروع می‌شود.</dd></div>
      <div><dt>متن</dt><dd>هر نوبت با نام گوینده نمایش داده می‌شود. با انتخابش به همان بخش بروید.</dd></div>
      <div><dt>هنگام ساخت</dt><dd>پیشرفت هر مرحله نمایش داده می‌شود.</dd></div>
      <div><dt>پشت صحنه</dt><dd>در مشخصات، سبک و صداها را ببینید.</dd></div>
      <div><dt>پیوند منبع</dt><dd>مقالهٔ اصلی را در زبانهٔ تازه باز کنید.</dd></div>
    </dl>
  </section>

  <section id="keyboard">
    <h2>میان‌برهای صفحه‌کلید</h2>
    <dl class="mono facts">
      <div><dt>فاصله</dt><dd>پخش یا مکث</dd></div>
      <div><dt>پیکان چپ و راست</dt><dd>پنج ثانیه عقب یا جلو</dd></div>
      <div><dt>پیکان بالا و پایین</dt><dd>نوبت قبلی یا بعدی</dd></div>
      <div><dt>s</dt><dd>تغییر سرعت</dd></div>
      <div><dt>j / k</dt><dd>قسمت بعدی یا قبلی</dd></div>
      <div><dt>/</dt><dd>رفتن به ورودی منبع</dd></div>
      <div><dt>کلید خروج</dt><dd>بستن تنظیمات یا مشخصات</dd></div>
    </dl>
  </section>

  <section id="content-language">
    <h2>محتوا و زبان</h2>
    <dl class="mono facts">
      <div><dt>سبک محاوره‌ای</dt><dd>گفت‌وگویی خودمانی مانند دو دوست</dd></div>
      <div><dt>احساس</dt><dd>برای هر صدا جداگانه تعیین می‌شود.</dd></div>
      <div><dt>حالت بزرگسالان</dt><dd>اجازهٔ کاربرد زبان صریح و درج رده‌بندی بزرگسالان</dd></div>
    </dl>
  </section>

  <section id="voices-hosts">
    <h2>صداها و گویندگان</h2>
    <dl class="mono facts">
      <div><dt>تعداد گویندگان</dt><dd>یک راوی یا چند گوینده برای گفت‌وگو</dd></div>
      <div><dt>پخش نمونه</dt><dd>کنار صدای مورد نظر، شنیدن نمونه را بزنید.</dd></div>
      <div><dt>نام دلخواه</dt><dd>نام پیش‌فرض گوینده را تغییر دهید.</dd></div>
      <div><dt>موتور</dt><dd>از تنظیمات پیشرفته موتور مناسب را انتخاب کنید.</dd></div>
    </dl>
  </section>

  <section id="jargon">
    <h2>اصطلاحات گفتار</h2>
    <p class="mono note">مفاهیم پایهٔ گفتار</p>
    <dl class="mono facts">
      <div><dt>تفاوت جنس صدا و گوینده</dt><dd>ویژگی شنیداری یا <em>گویندگی</em> شخصیت صدا را مشخص می‌کند، <em>جنس صدا</em>شناسه‌ای برای موتور است و <em>گوینده</em> نامی است که در متن می‌بینید.</dd></div>
      <div><dt>مدل چیست؟</dt><dd>شبکه‌ای آموزش‌دیده برای نگارش یا تولید صدا</dd></div>
      <div><dt>ssml</dt><dd>زبان نشانه‌گذاری برای کنترل نحوهٔ بیان</dd></div>
      <div><dt>بررسی سلامت</dt><dd>وضعیت سیستم در <a href="#settings">تنظیمات پیشرفته</a> آمادگی سرویس‌ها را نشان می‌دهد.</dd></div>
      <div><dt>حمایت و تقسیم سهم</dt><dd>پرداخت اختیاری شنوندگان به سازنده</dd></div>
      <div><dt>چرا یک موتور؟</dt><dd>پردازش هم‌زمان می‌تواند حافظهٔ زیادی مصرف کند.</dd></div>
    </dl>
  </section>

  <section id="sources">
    <h2>منابع پشتیبانی‌شده</h2>
    <dl class="mono facts">
      <div><dt>مقالهٔ وب</dt><dd>متن اصلی از صفحه استخراج می‌شود.</dd></div>
      <div><dt>نوشته‌های نوستر</dt><dd>شناسه‌های عمومی و پیوندهای نوستر</dd></div>
      <div><dt>پیوند یوتیوب</dt><dd>متن ویدیو دریافت می‌شود، نه فایل ویدیویی.</dd></div>
      <div><dt>خوراک خبری</dt><dd>از بخش پایش خوراک‌ها اضافه کنید.</dd></div>
      <div><dt>متن</dt><dd>بدون دریافت از وب استفاده می‌شود.</dd></div>
      <div><dt>محدودیت حجم</dt><dd>تا {info?.limits?.max_sources ?? info?.max_sources ?? 10} منبع در هر قسمت، هر یک حدود {(info?.limits?.max_source_chars ?? info?.max_source_chars ?? 180000).toLocaleString('en-US')} نویسه؛ متن‌های طولانی خلاصه می‌شوند، نه بریده.</dd></div>
    </dl>
  </section>

  <section id="voice-engines">
    <h2>مقایسهٔ موتورهای صدا</h2>
    <dl class="mono facts">
      <div><dt>کوکورو</dt><dd>مدل محلی کم‌حجم برای زبان‌های پشتیبانی‌شده، بدون فارسی.</dd></div>
      <div><dt>qwen3_tts</dt><dd>مدل گفتاری با نیاز پردازشی بیشتر</dd></div>
      <div><dt>وکس‌ترال</dt><dd>سرویس گفتار ابری میسترال</dd></div>
      <div><dt>پایپر</dt><dd>موتور متن‌باز محلی با بستهٔ صدای مستقل برای هر زبان</dd></div>
      <div><dt>انتخاب مناسب</dt><dd>برای فارسی محلی، پایپر با بستهٔ صدای فارسی را انتخاب کنید.</dd></div>
    </dl>
  </section>

  <section id="music-ducking">
    <h2>تدوین و موسیقی زمینه</h2>
    <dl class="mono facts">
      <div><dt>کاهش نرم صدا</dt><dd>با آغاز گفتار، شدت موسیقی به‌تدریج کاهش می‌یابد.</dd></div>
      <div><dt>زمان‌بندی</dt><dd>کاهش شدت موسیقی آغاز حدود ۳ تا ۵ ثانیه طول می‌کشد.</dd></div>
      <div><dt>تولیدی یا فایل</dt><dd>از موسیقی داخلی یا فایل خود استفاده کنید.</dd></div>
    </dl>
  </section>

  <section id="agents-mcp">
    <h2>دستیارها و رابط برنامه‌نویسی</h2>
    <dl class="mono facts">
      <div><dt>سرور MCP</dt><dd>برای اتصال ابزارهای دستیار به پادکست سازیتو است.</dd></div>
      <div><dt>رابط برنامه‌نویسی</dt><dd>عملیات برنامه از طریق رابط وب در دسترس‌اند.</dd></div>
      <div><dt>از کجا شروع کنیم؟</dt><dd>در <a href="#agents" class="link">صفحهٔ دستیارها</a> تنظیمات کلاینت خود را کپی کنید.</dd></div>
    </dl>
  </section>

  <section id="nostr-section">
    <h2>هویت اجتماعی نوستر</h2>
    <p class="mono note">ارتباط بدون حساب مرکزی</p>
    <dl class="mono facts">
      <div>
        <dt>نوستر چیست؟</dt>
        <dd>
          پروتکل انتشار و تبادل پیام میان رله‌ها
        </dd>
      </div>
      <div>
        <dt>تفاوت کلید عمومی و خصوصی</dt>
        <dd>
          شناسهٔ <strong>npub</strong> کلید عمومی قابل اشتراک است و <strong>nsec</strong> کلید خصوصی امضای شماست؛ آن را به کسی ندهید.
        </dd>
      </div>
      <div>
        <dt>دریافت کلید عمومی</dt>
        <dd>
          با یک امضاکنندهٔ معتبر هویت بسازید.
          <br />
          راهنمای شروع: <a href="https://nostr.how" target="_blank" rel="noreferrer" class="link">nostr.how</a>
          <br />
          امضاکننده‌های مرورگر: <a href="https://getalby.com" target="_blank" rel="noreferrer" class="link">Alby</a> یا <a href="https://github.com/nostr-protocol/nos2x" target="_blank" rel="noreferrer" class="link">nos2x</a>
          <br />
          کلاینت‌های وب: <a href="https://primal.net" target="_blank" rel="noreferrer" class="link">Primal</a> و <a href="https://coracle.social" target="_blank" rel="noreferrer" class="link">Coracle</a>
          <br />
          برنامه‌های گوشی: <a href="https://damus.io" target="_blank" rel="noreferrer" class="link">Damus (iOS)</a> و <a href="https://amethyst.social" target="_blank" rel="noreferrer" class="link">Amethyst (Android)</a>
        </dd>
      </div>
      <div>
        <dt>در پادکست سازیتو</dt>
        <dd>
          با افزونهٔ مرورگر یا امضاکنندهٔ گوشی وصل شوید.
        </dd>
      </div>
      <div>
        <dt>حمایت</dt>
        <dd>
          حمایت اختیاری از طریق لایتنینگ
        </dd>
      </div>
    </dl>
  </section>

  <section id="v4v-fairness">
    <h2>حمایت مستقیم شنونده</h2>
    <p class="mono note">پرداخت متناسب با زمان شنیدن</p>
    <dl class="mono facts">
      <div>
        <dt>تبلیغات یا حمایت</dt>
        <dd>
          حمایت اختیاری جایگزینی برای تأمین هزینه از تبلیغات است.
        </dd>
      </div>
      <div>
        <dt>پرداخت پیوسته</dt>
        <dd>
          مبلغ هر دقیقه را شنونده تعیین می‌کند.
        </dd>
      </div>
      <div>
        <dt>تقسیم شفاف</dt>
        <dd>
          خوراک پادکست می‌تواند شامل مشخصات <code>&lt;podcast:value&gt;</code> تقسیم مبلغ میان سازنده، منبع و برنامه باشد.
        </dd>
      </div>
      <div>
        <dt>بیشتر بدانید</dt>
        <dd>
          راهنمای این روش در <a href="https://value4value.info" target="_blank" rel="noreferrer" class="link">value4value.info</a> و استانداردهای پادکست در <a href="https://podcasting20.com" target="_blank" rel="noreferrer" class="link">podcasting20.com</a>.
        </dd>
      </div>
    </dl>
  </section>

  <section id="bitcoin-vs-crypto">
    <h2>بیت‌کوین و رمزارزها</h2>
    <p class="mono note">زیرساخت پرداخت لایتنینگ</p>
    <dl class="mono facts">
      <div>
        <dt>محدودیت عرضه</dt>
        <dd>
          تعداد بیت‌کوین طبق قواعد شبکه محدود است.
        </dd>
      </div>
      <div>
        <dt>اثبات کار</dt>
        <dd>
          ثبت بلوک به توان پردازشی نیاز دارد.
        </dd>
      </div>
      <div>
        <dt>شبکه‌های دیگر</dt>
        <dd>
          این برنامه برای پرداخت از لایتنینگ استفاده می‌کند.
        </dd>
      </div>
      <div>
        <dt>پرداخت‌های کوچک</dt>
        <dd>
          لایه‌ای برای پرداخت سریع با بیت‌کوین
        </dd>
      </div>
      <div>
        <dt>مطالعهٔ بیشتر</dt>
        <dd>
          متن اصلی در <a href="https://bitcoin.org" target="_blank" rel="noreferrer" class="link">bitcoin.org</a>، مجموعهٔ مقاله‌ها در <a href="https://dergigi.com/21-lessons/" target="_blank" rel="noreferrer" class="link">dergigi.com/21-lessons</a>و مطالب اقتصادی در <a href="https://nakamotoinstitute.org" target="_blank" rel="noreferrer" class="link">nakamotoinstitute.org</a>.
        </dd>
      </div>
    </dl>
  </section>

  <section id="hybrid-engines">
    <h2>حریم خصوصی در پردازش محلی و ابری</h2>
    <dl class="mono facts">
      <div><dt>محلی</dt><dd>مرحلهٔ محلی روی دستگاه اجرا می‌شود.</dd></div>
      <div><dt>ابری</dt><dd>با انتخاب سرویس ابری، دادهٔ لازم برای آن سرویس ارسال می‌شود.</dd></div>
    </dl>
  </section>

  {#if info}
    <section id="numbers">
      <h2>ظرفیت‌ها</h2>
      <dl class="mono facts">
        <div><dt>متن منبع</dt><dd>تا {(info.limits?.max_source_chars ?? info.max_source_chars ?? 180000).toLocaleString('en-US')} نویسه برای هر منبع و تا {info.limits?.max_sources ?? info.max_sources ?? 10} منبع. متن طولانی خلاصه می‌شود، نه بریده.</dd></div>
        <div><dt>کار هم‌زمان</dt><dd>{info.limits?.max_parallel_jobs}؛ کارهای دیگر در صف می‌مانند.</dd></div>
        <div><dt>طول متن</dt><dd>با توجه به مدت انتخابی برآورد می‌شود.</dd></div>
        <div><dt>واژه در نوبت</dt><dd>حداکثر ۹۰ واژه</dd></div>
        {#each rangeRows as [key, r] (key)}
          <div><dt>{RANGE_LABELS[key]}</dt><dd>{fmtRange(r)}</dd></div>
        {/each}
        <div><dt>سبک‌ها</dt><dd>{info.styles.length} سبک با ریتم‌های متفاوت</dd></div>
        <div><dt>صداها</dt><dd>{info.timbres.length} گویندگان موتور فعال</dd></div>
        <div><dt>زبان‌ها</dt><dd>{Object.keys(info.languages).length - 1} زبان خروجی و تشخیص خودکار</dd></div>
      </dl>
        <p class="mono note">بیشتر این موارد در تنظیمات قابل تغییرند.</p>
    </section>

    <section id="whats-running">
      <h2>موتورهای فعال</h2>
      <dl class="mono facts">
        <div><dt>نویسنده</dt><dd>{writerLabel(info.runtime?.llm)}</dd></div>
        <div><dt>موتور صدا</dt><dd>{info.runtime?.tts_engine}</dd></div>
        <div><dt>امکان تعویض</dt><dd>بله؛ موتور نصب‌شده و سازگار را انتخاب کنید.</dd></div>
      </dl>
    </section>

    <section id="version-data">
      <h2>نسخه و داده‌ها</h2>
      <dl class="mono facts">
        <div><dt>پادکست سازیتو</dt><dd><a href="https://vozonda.com/changelog/" target="_blank" rel="noopener" class="dev-link">v{info.version}</a> · نسخهٔ کد {info.git_rev}</dd></div>
        <div><dt>داده‌ها</dt><dd>کارها، تنظیمات و صداها روی میزبان ذخیره می‌شوند.</dd></div>
      </dl>
    </section>
  {:else}
    <p class="mono note">اطلاعات سیستم اکنون در دسترس نیست.</p>
  {/if}

  <p class="mono backline">
    <button class="link mono" onclick={onback}>بازگشت</button>
    <a class="link mono" href="#about">دربارهٔ این پروژه ←</a>
  </p>
</div>
</div>

<style>
  .faq-page {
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
    scroll-behavior: smooth;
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

  .faq-sections {
    max-width: var(--content-max-width);
    margin: 0 auto;
    padding: var(--space-6) var(--space-4);
    width: 100%;
    box-sizing: border-box;
  }

  section {
    scroll-margin-top: 76px;
    margin-top: var(--space-5);
  }

  @media (max-width: 640px) {
    .sticky-breadcrumb {
      display: none;
    }
    .sticky-nav-inner {
      gap: var(--space-2);
    }
  }

  @media (max-width: 480px) {
    .faq-sections {
      padding: var(--space-4) var(--space-3);
    }
    .facts div {
      flex-direction: column;
      gap: var(--space-1);
      align-items: flex-start;
    }
    .facts dt {
      width: auto;
    }
    .toc {
      padding: var(--space-3);
    }
  }

  .toc {
    margin-top: var(--space-5);
    padding: var(--space-4);
    border: 1px solid var(--line);
    border-radius: var(--radius);
    background: color-mix(in srgb, var(--paper) 4%, transparent);
  }
  .toc-title {
    margin: 0 0 var(--space-3);
    font-size: var(--ui-size);
    color: var(--ink);
  }
  .toc-list {
    margin: 0;
    padding-left: var(--space-4);
    display: grid;
    gap: var(--space-1);
    font-size: calc(var(--ui-size) * 0.9);
  }
  .toc-list a {
    color: var(--ink-soft);
    text-decoration: underline;
    text-decoration-color: var(--line);
  }
  .toc-list a:hover {
    color: var(--green);
    text-decoration-color: var(--green);
  }

  /* scroll targets receive programmatic focus (tabindex set at runtime);
     the jump itself is the indicator, a full-width outline ring is noise */
  section:focus {
    outline: none;
  }

  h2 {
    font-size: var(--h2-size);
    margin: var(--h2-margin);
    font-weight: var(--h2-weight);
    line-height: var(--h2-line-height);
    text-wrap: var(--h2-text-wrap);
  }

  .steps {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    gap: var(--space-2);
  }

  .steps span {
    color: var(--ink-soft);
    display: inline-block;
    width: 6.5em;
  }

  .facts {
    margin: 0;
    display: grid;
    gap: var(--space-2);
  }

  .facts div {
    display: flex;
    gap: var(--space-3);
    align-items: baseline;
  }

  .facts dt {
    flex: none;
    width: 11em;
    color: var(--ink-soft);
  }

  .facts dd {
    margin: 0;
  }

  .facts dd a {
    color: var(--ink-soft);
    text-decoration: underline;
    text-decoration-color: var(--line);
  }

  .facts dd a:hover {
    color: var(--green);
    text-decoration-color: var(--green);
  }

  .note {
    color: var(--ink-soft);
    margin-top: var(--space-3);
  }

  .backline {
    margin-top: var(--space-5);
    display: flex;
    gap: var(--space-4);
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

</style>
