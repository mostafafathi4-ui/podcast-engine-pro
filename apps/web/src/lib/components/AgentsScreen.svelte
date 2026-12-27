<script lang="ts">
  import Icon from './Icon.svelte'

  interface Props {
    onback: () => void
  }

  let { onback }: Props = $props()

  let viewMode = $state<'all' | 'people' | 'agents'>('all')
  let copiedId = $state<string | null>(null)
  let copyTimer: ReturnType<typeof setTimeout> | null = null

  async function copySnippet(id: string, text: string) {
    try {
      await navigator.clipboard.writeText(text)
      if (copyTimer) clearTimeout(copyTimer)
      copiedId = id
      copyTimer = setTimeout(() => {
        copiedId = null
      }, 2000)
    } catch {
      // clipboard access might be unavailable
    }
  }

  const claudeCodeCmd =
    'claude mcp add vozonda -e VOZONDA_API=http://127.0.0.1:8787 -- /path/to/vozonda/apps/api/.venv/bin/python -m vozonda_api.mcp_server'

  const claudeDesktopSnippet = JSON.stringify(
    {
      mcpServers: {
        vozonda: {
          command: '/path/to/vozonda/apps/api/.venv/bin/python',
          args: ['-m', 'vozonda_api.mcp_server'],
          env: {
            VOZONDA_API: 'http://127.0.0.1:8787',
            VOZONDA_TOKEN: ''
          }
        }
      }
    },
    null,
    2
  )

  const httpStartCmd = 'python -m vozonda_api.mcp_server --http --port 8790 --host 127.0.0.1'

  const httpClientSnippet = JSON.stringify(
    {
      mcpServers: {
        vozonda: {
          url: 'http://127.0.0.1:8790/mcp'
        }
      }
    },
    null,
    2
  )

  const prompt1 = 'از این مقاله یک قسمت ده دقیقه‌ای بساز: https://example.com/article'
  const prompt2 =
    'از این سه پیوند یک قسمت بساز: https://example.com/part1, https://example.com/part2, https://example.com/part3'
  const prompt3 = 'امروز چه قسمت‌هایی ساختی؟'
  const prompt4 =
    'خوراک https://example.com/feed.xml را پایش کن و روزهای کاری ساعت ۷ صبح به وقت برلین یک گزیده بساز.'
</script>

<div class="agents-page">
  <div class="top-nav">
    <button type="button" class="link mono back-link" onclick={onback}>
      <Icon name="back" size={13} />
      <span>بازگشت به ساخت</span>
    </button>

    <div class="seg-wrap" role="group" aria-label="فیلتر بخش‌ها">
      <div class="seg">
        <button
          type="button"
          class:sel={viewMode === 'all'}
          onclick={() => (viewMode = 'all')}
        >
          همه
        </button>
        <button
          type="button"
          class:sel={viewMode === 'people'}
          onclick={() => (viewMode = 'people')}
        >
          برای کاربران
        </button>
        <button
          type="button"
          class:sel={viewMode === 'agents'}
          onclick={() => (viewMode = 'agents')}
        >
          برای دستیارها
        </button>
      </div>
    </div>
  </div>

  <div class="scope-banner mono">
    <span class="scope-tag">میزبانی شخصی</span>
    <p class="scope-text">
      پادکست سازیتو روی دستگاه یا سرور خصوصی شما اجرا می‌شود.
    </p>
  </div>

  {#if viewMode === 'all' || viewMode === 'people'}
    <section class="part-sec" id="for-people" aria-labelledby="h-for-people">
      <div class="sec-header">
        <h2 id="h-for-people" class="mono sec-title">برای کاربران</h2>
        <span class="mono sec-tag">ساخت پادکست با دستیار</span>
      </div>

      <p class="lede-copy">
        با دستیار خود لینک‌ها را به قسمت تبدیل کنید.
      </p>

      <div class="sub-block">
        <h3 class="mono sub-title">روش اتصال</h3>
        <p class="sub-help mono">
          راهنمای ابزار خود را انتخاب کنید.
        </p>

        <div class="client-tabs">
          <div class="code-box">
            <div class="code-head">
              <span class="code-label mono">خط فرمان Claude Code</span>
              <button
                type="button"
                class="copy-btn mono"
                onclick={() => copySnippet('claude-code', claudeCodeCmd)}
                aria-label="کپی دستور پیکربندی"
              >
                {#if copiedId === 'claude-code'}
                  <Icon name="check" size={13} />
                  <span>کپی شد</span>
                {:else}
                  <Icon name="copy" size={13} />
                  <span>کپی</span>
                {/if}
              </button>
            </div>
            <pre><code>{claudeCodeCmd}</code></pre>
          </div>

          <div class="code-box">
            <div class="code-head">
              <span class="code-label mono">کلاینت‌های JSON و Claude Desktop</span>
              <button
                type="button"
                class="copy-btn mono"
                onclick={() => copySnippet('claude-desktop', claudeDesktopSnippet)}
                aria-label="کپی تنظیمات JSON"
              >
                {#if copiedId === 'claude-desktop'}
                  <Icon name="check" size={13} />
                  <span>کپی شد</span>
                {:else}
                  <Icon name="copy" size={13} />
                  <span>کپی</span>
                {/if}
              </button>
            </div>
            <pre><code>{claudeDesktopSnippet}</code></pre>
          </div>

          <div class="code-box">
            <div class="code-head">
              <span class="code-label mono">راه‌اندازی سرور HTTP جریانی</span>
              <button
                type="button"
                class="copy-btn mono"
                onclick={() => copySnippet('http-start', httpStartCmd)}
                aria-label="کپی دستور اجرا"
              >
                {#if copiedId === 'http-start'}
                  <Icon name="check" size={13} />
                  <span>کپی شد</span>
                {:else}
                  <Icon name="copy" size={13} />
                  <span>کپی</span>
                {/if}
              </button>
            </div>
            <pre><code>{httpStartCmd}</code></pre>
          </div>

          <div class="code-box">
            <div class="code-head">
              <span class="code-label mono">پیکربندی کلاینت HTTP جریانی (نشانی:</span>
              <button
                type="button"
                class="copy-btn mono"
                onclick={() => copySnippet('http-client', httpClientSnippet)}
                aria-label="کپی پیکربندی کلاینت"
              >
                {#if copiedId === 'http-client'}
                  <Icon name="check" size={13} />
                  <span>کپی شد</span>
                {:else}
                  <Icon name="copy" size={13} />
                  <span>کپی</span>
                {/if}
              </button>
            </div>
            <pre><code>{httpClientSnippet}</code></pre>
          </div>
        </div>
      </div>

      <div class="sub-block">
        <h3 class="mono sub-title">نمونهٔ درخواست</h3>
        <p class="sub-help mono">
          پس از اتصال، درخواست خود را به دستیار بگویید.
        </p>

        <div class="prompt-grid">
          <div class="prompt-card">
            <div class="prompt-body">
              <span class="prompt-label mono">یک مقاله</span>
              <p class="prompt-text mono">{prompt1}</p>
            </div>
            <button
              type="button"
              class="copy-btn mono"
              onclick={() => copySnippet('p1', prompt1)}
              aria-label="کپی درخواست مقاله"
            >
              {#if copiedId === 'p1'}
                <Icon name="check" size={13} />
                <span>کپی شد</span>
              {:else}
                <Icon name="copy" size={13} />
                <span>کپی</span>
              {/if}
            </button>
          </div>

          <div class="prompt-card">
            <div class="prompt-body">
              <span class="prompt-label mono">ترکیب چند منبع</span>
              <p class="prompt-text mono">{prompt2}</p>
            </div>
            <button
              type="button"
              class="copy-btn mono"
              onclick={() => copySnippet('p2', prompt2)}
              aria-label="کپی درخواست ترکیب منابع"
            >
              {#if copiedId === 'p2'}
                <Icon name="check" size={13} />
                <span>کپی شد</span>
              {:else}
                <Icon name="copy" size={13} />
                <span>کپی</span>
              {/if}
            </button>
          </div>

          <div class="prompt-card">
            <div class="prompt-body">
              <span class="prompt-label mono">نمایش آخرین قسمت‌ها</span>
              <p class="prompt-text mono">{prompt3}</p>
            </div>
            <button
              type="button"
              class="copy-btn mono"
              onclick={() => copySnippet('p3', prompt3)}
              aria-label="کپی درخواست فهرست"
            >
              {#if copiedId === 'p3'}
                <Icon name="check" size={13} />
                <span>کپی شد</span>
              {:else}
                <Icon name="copy" size={13} />
                <span>کپی</span>
              {/if}
            </button>
          </div>

          <div class="prompt-card">
            <div class="prompt-body">
              <span class="prompt-label mono">تبدیل خوراک به پادکست</span>
              <p class="prompt-text mono">{prompt4}</p>
            </div>
            <button
              type="button"
              class="copy-btn mono"
              onclick={() => copySnippet('p4', prompt4)}
              aria-label="کپی درخواست پایش"
            >
              {#if copiedId === 'p4'}
                <Icon name="check" size={13} />
                <span>کپی شد</span>
              {:else}
                <Icon name="copy" size={13} />
                <span>کپی</span>
              {/if}
            </button>
          </div>
        </div>
      </div>

      <div class="sub-block">
        <h3 class="mono sub-title">قسمت‌ها کجا هستند؟</h3>
        <p class="fact-body">
          قسمت‌های تکمیل‌شده بلافاصله در <a href="#library" class="link mono">کتابخانه</a>
          همراه متن و ابزار پخش نمایش داده می‌شوند.
          <code>/feed.xml</code>. نشانی خوراک را به برنامهٔ شنیدن پادکست بدهید.
        </p>
      </div>

      <div class="sub-block">
        <h3 class="mono sub-title">حریم خصوصی</h3>
        <p class="fact-body">
          در حالت محلی، پردازش روی دستگاه شماست.
        </p>
      </div>
    </section>
  {/if}

  {#if viewMode === 'all' || viewMode === 'agents'}
    <section class="part-sec" id="for-agents" aria-labelledby="h-for-agents">
      <div class="sec-header">
        <h2 id="h-for-agents" class="mono sec-title">برای دستیارها</h2>
        <span class="mono sec-tag">ابزارها و قرارداد HTTP</span>
      </div>

      <p class="lede-copy">
        ساختار ورودی و خروجی ابزارها
      </p>

      <div class="sub-block">
        <h3 class="mono sub-title">تنظیمات محیطی</h3>
        <p class="sub-help mono">سرور MCP تنظیمات را از محیط می‌خواند.</p>
        <dl class="mono spec-dl">
          <div>
            <dt>VOZONDA_API</dt>
            <dd>نشانی پایهٔ رابط (پیش‌فرض: <code>http://127.0.0.1:8787</code>)</dd>
          </div>
          <div>
            <dt>VOZONDA_TOKEN</dt>
            <dd>توکن احراز هویت در سرآیند درخواست</dd>
          </div>
        </dl>
      </div>

      <div class="sub-block">
        <h3 class="mono sub-title">فهرست ابزارهای MCP</h3>
        <div class="tools-grid">
          <div class="tool-card">
            <div class="tool-head mono">
              <span class="tool-name">create_episode</span>
              <span class="tool-kind">ابزار</span>
            </div>
            <p class="tool-desc">ساخت قسمت از یک یا چند منبع</p>
            <div class="param-group mono">
              <span class="param-title">پارامترها:</span>
              <ul class="param-list">
                <li><code>sources: list[str] | null</code>: یک یا چند نشانی منبع</li>
                <li><code>text: str | null</code>: متن مقاله، حداقل ۱۵۰ نویسه</li>
                <li><code>minutes: float | null</code>: مدت هدف به دقیقه</li>
                <li><code>style: str</code>: شناسهٔ سبک</li>
                <li><code>language: str</code>: کد زبان خروجی یا تشخیص خودکار</li>
                <li><code>focus: str | null</code>: تعیین تمرکز بر مبنای منبع</li>
              </ul>
            </div>
            <div class="param-group mono">
              <span class="param-title">خروجی:</span>
              <pre><code>{`{
  "id": "2026-09-25-example-id",
  "state": "queued",
  "status_hint": "تا زمانی که مقدار state برابر done شود، get_episode(id) را فراخوانی کنید."
}`}</code></pre>
            </div>
          </div>

          <div class="tool-card">
            <div class="tool-head mono">
              <span class="tool-name">get_episode</span>
              <span class="tool-kind">ابزار</span>
            </div>
            <p class="tool-desc">دریافت وضعیت، زمان و مشخصات قسمت</p>
            <div class="param-group mono">
              <span class="param-title">پارامترها:</span>
              <ul class="param-list">
                <li><code>job_id: str</code>: شناسهٔ یکتای کار</li>
              </ul>
            </div>
            <div class="param-group mono">
              <span class="param-title">خروجی:</span>
              <pre><code>{`{
  "id": "2026-09-25-example-id",
  "state": "done",
  "title": "چرا کامپایلرها مهم‌اند؟",
  "duration_ms": 482000,
  "error": "",
  "audio_url": "http://127.0.0.1:8787/audio/2026-09-25-example-id.mp3"
}`}</code></pre>
            </div>
            <p class="sub-help mono">پیوند صوت پس از تکمیل در دسترس است.</p>
          </div>

          <div class="tool-card">
            <div class="tool-head mono">
              <span class="tool-name">list_episodes</span>
              <span class="tool-kind">ابزار</span>
            </div>
            <p class="tool-desc">فهرست قسمت‌های اخیر همراه عنوان و وضعیت</p>
            <div class="param-group mono">
              <span class="param-title">پارامترها:</span>
              <ul class="param-list">
                <li><code>limit: int</code>: حداکثر تعداد، پیش‌فرض ۱۰</li>
              </ul>
            </div>
            <div class="param-group mono">
              <span class="param-title">خروجی:</span>
              <pre><code>{`[
  {
    "id": "2026-09-25-example-id",
    "title": "چرا کامپایلرها مهم‌اند؟",
    "state": "done",
    "created_at": 1790322600
  }
]`}</code></pre>
            </div>
          </div>

          <div class="tool-card">
            <div class="tool-head mono">
              <span class="tool-name">list_styles</span>
              <span class="tool-kind">ابزار</span>
            </div>
            <p class="tool-desc">سبک‌های قابل انتخاب و شرح آن‌ها</p>
            <div class="param-group mono">
              <span class="param-title">خروجی:</span>
              <pre><code>{`[
  {"id": "balanced", "description": "مرور متعادل با مجری کنجکاو و مهمان متخصص."},
  {"id": "debate", "description": "موافق و مخالف از یک منبع بحث می‌کنند و به نقاط مشترک می‌رسند."},
  {"id": "eli5", "description": "اصلاح برداشت کودک با مثالی ساده و بدون سرزنش."}
]`}</code></pre>
            </div>
          </div>

          <div class="tool-card">
            <div class="tool-head mono">
              <span class="tool-name">get_feed_url</span>
              <span class="tool-kind">ابزار</span>
            </div>
            <p class="tool-desc">نشانی خوراک پادکست</p>
            <div class="param-group mono">
              <span class="param-title">خروجی:</span>
              <pre><code>"http://127.0.0.1:8787/feed.xml"</code></pre>
            </div>
          </div>

          <div class="tool-card">
            <div class="tool-head mono">
              <span class="tool-name">list_watchlists</span>
              <span class="tool-kind">ابزار</span>
            </div>
            <p class="tool-desc">فهرست خوراک‌های تحت پایش و زمان‌بندی</p>
            <div class="param-group mono">
              <span class="param-title">خروجی:</span>
              <pre><code>[&#123; id, feed_url, style, language, schedule, schedule_tz, enabled, last_checked &#125;]</code></pre>
            </div>
          </div>

          <div class="tool-card">
            <div class="tool-head mono">
              <span class="tool-name">create_watchlist</span>
              <span class="tool-kind">ابزار</span>
            </div>
            <p class="tool-desc">افزودن خوراک برای ساخت خودکار قسمت</p>
            <div class="param-group mono">
              <span class="param-title">پارامترها:</span>
              <ul class="param-list">
                <li><code>feed_url: str</code>: نشانی خوراک</li>
                <li><code>style: str</code>: شناسهٔ سبک</li>
                <li><code>language: str</code>: خودکار یا کد زبان</li>
                <li><code>digest_mode / digest_count: int | null</code>: ترکیب مطالب در یک قسمت</li>
                <li><code>schedule: str | null</code>: برنامهٔ روزانه یا هفتگی</li>
                <li><code>schedule_tz: str</code>: منطقهٔ زمانی استاندارد</li>
              </ul>
            </div>
          </div>

          <div class="tool-card">
            <div class="tool-head mono">
              <span class="tool-name">set_watchlist_schedule</span>
              <span class="tool-kind">ابزار</span>
            </div>
            <p class="tool-desc">تعیین یا لغو زمان‌بندی خوراک</p>
            <div class="param-group mono">
              <span class="param-title">پارامترها:</span>
              <ul class="param-list">
                <li><code>watchlist_id: str</code>: شناسهٔ خوراک</li>
                <li><code>schedule: str | null</code>: برنامهٔ روزانه یا هفتگی</li>
                <li><code>schedule_tz: str</code>: منطقهٔ زمانی استاندارد</li>
              </ul>
            </div>
          </div>

          <div class="tool-card">
            <div class="tool-head mono">
              <span class="tool-name">check_watchlist</span>
              <span class="tool-kind">ابزار</span>
            </div>
            <p class="tool-desc">بررسی فوری مطالب تازه</p>
            <div class="param-group mono">
              <span class="param-title">پارامترها:</span>
              <ul class="param-list">
                <li><code>watchlist_id: str</code>: شناسهٔ خوراک</li>
              </ul>
            </div>
            <div class="param-group mono">
              <span class="param-title">خروجی:</span>
              <pre><code>&#123; checked: watchlist_id, created: [job_id, ...], error?: str &#125;</code></pre>
            </div>
          </div>

          <div class="tool-card">
            <div class="tool-head mono">
              <span class="tool-name">render_digest</span>
              <span class="tool-kind">ابزار</span>
            </div>
            <p class="tool-desc">ساخت یک قسمت از جدیدترین مطالب</p>
            <div class="param-group mono">
              <span class="param-title">پارامترها:</span>
              <ul class="param-list">
                <li><code>watchlist_id: str</code>: شناسهٔ خوراک</li>
              </ul>
            </div>
          </div>

          <div class="tool-card">
            <div class="tool-head mono">
              <span class="tool-name">delete_watchlist</span>
              <span class="tool-kind">ابزار</span>
            </div>
            <p class="tool-desc">توقف پایش با حفظ قسمت‌های قبلی</p>
            <div class="param-group mono">
              <span class="param-title">پارامترها:</span>
              <ul class="param-list">
                <li><code>watchlist_id: str</code>: شناسهٔ خوراک</li>
              </ul>
            </div>
          </div>
        </div>
      </div>

      <div class="sub-block">
        <h3 class="mono sub-title">چرخهٔ کار دستیار</h3>
        <ol class="flow-steps mono">
          <li>
            <span class="step-num">۱. ایجاد</span>
            <span class="step-desc">فراخوانی <code>create_episode(...)</code> با نشانی یا متن برای دریافت شناسهٔ کار.</span>
          </li>
          <li>
            <span class="step-num">۲. بررسی وضعیت</span>
            <span class="step-desc">فراخوانی <code>get_episode(job_id)</code> هر ۵ تا ۱۰ ثانیه تا پایان ساخت.</span>
          </li>
          <li>
            <span class="step-num">۳. صدا</span>
            <span class="step-desc">پس از تکمیل، مقدار <code>audio_url</code> را برای پخش یا دریافت استفاده کنید.</span>
          </li>
        </ol>
      </div>

      <div class="sub-block">
        <h3 class="mono sub-title">اعلان وب‌هوک</h3>
        <p class="fact-body">
          هنگام فراخوانی مستقیم <code>POST /jobs</code> می‌توانید پارامتر <code>callback_url</code>را برای اعلان پایان کار مشخص کنید.
        </p>
        <p class="fact-body">
          در صورت تنظیم <code>VOZONDA_WEBHOOK_SECRET</code> در سرور، امضا با <code>X-Vozonda-Signature: sha256=&lt;hmac&gt;</code> روی بدنهٔ خام درخواست محاسبه می‌شود.
        </p>
      </div>

      <div class="sub-block">
        <h3 class="mono sub-title">جلوگیری از اجرای تکراری</h3>
        <p class="fact-body">
          برای <code>POST /jobs</code>، از سرآیند <code>Idempotency-Key: &lt;unique-key&gt;</code> با حداکثر ۲۰۰ نویسه استفاده کنید.
        </p>
      </div>

      <div class="sub-block">
        <h3 class="mono sub-title">کدهای خطا</h3>
        <dl class="mono spec-dl">
          <div>
            <dt>۴۰۲ نیاز به پرداخت</dt>
            <dd>هنگام فعال بودن صورتحساب و کافی نبودن اعتبار</dd>
          </div>
          <div>
            <dt>۴۲۲ دادهٔ نامعتبر</dt>
            <dd>ورودی را از نظر طول متن و نشانی‌ها بررسی کنید.</dd>
          </div>
          <div>
            <dt>۴۰۴ پیدا نشد</dt>
            <dd>شناسهٔ کار وجود ندارد.</dd>
          </div>
        </dl>
      </div>

      <div class="sub-block">
        <h3 class="mono sub-title">مراجع ماشینی</h3>
        <p class="fact-body">
          دستیارها می‌توانند قراردادها را مستقیماً بخوانند.
        </p>
        <div class="links-row mono">
          <a href="/llms.txt" class="doc-link">
            <Icon name="file-text" size={14} />
            <span>راهنمای متنی</span>
          </a>
          <a href="/openapi.json" class="doc-link">
            <Icon name="link" size={14} />
            <span>مشخصات OpenAPI</span>
          </a>
        </div>
      </div>
    </section>
  {/if}

  <div class="bottom-bar">
    <button type="button" class="link mono" onclick={onback}>
      <Icon name="back" size={13} />
      <span>بازگشت به ساخت</span>
    </button>
  </div>
</div>

<style>
  .agents-page {
    display: flex;
    flex-direction: column;
    gap: var(--space-5);
    width: 100%;
    max-width: 100%;
    box-sizing: border-box;
  }

  .top-nav {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: var(--space-3);
    flex-wrap: wrap;
  }

  .back-link {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    cursor: pointer;
  }

  .seg-wrap {
    display: inline-flex;
  }

  .seg {
    display: inline-flex;
    gap: 2px;
    align-items: center;
    background: color-mix(in srgb, var(--ink) 4%, var(--paper));
    border: 1px solid color-mix(in srgb, var(--ink) 14%, var(--line));
    border-radius: var(--radius);
    padding: 2px;
  }

  .seg button {
    background: transparent;
    border: 1px solid transparent;
    border-radius: calc(var(--radius) - 1px);
    color: var(--ink-soft);
    font-family: var(--font-mono);
    font-size: calc(var(--ui-size) * 0.88);
    font-weight: 500;
    min-height: 32px;
    padding: 3px var(--space-3);
    cursor: pointer;
    text-transform: lowercase;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    transition: color var(--dur-fast) ease-out, background var(--dur-fast) ease-out, border-color var(--dur-fast) ease-out;
  }

  .seg button:hover:not(.sel):not([aria-checked="true"]) {
    color: var(--ink);
    background: color-mix(in srgb, var(--ink) 8%, var(--paper));
  }

  .seg button.sel {
    background: var(--green);
    color: var(--paper);
    border: 1px solid var(--green);
    font-weight: 600;
  }

  .scope-banner {
    border: 1px solid var(--line);
    border-radius: var(--radius);
    padding: var(--space-3) var(--space-4);
    background: color-mix(in srgb, var(--paper) 4%, transparent);
    font-size: calc(var(--ui-size) * 0.85);
    display: flex;
    flex-direction: column;
    gap: var(--space-1);
  }

  .scope-tag {
    color: var(--ink-soft);
  }

  .scope-text {
    margin: 0;
    color: var(--ink);
    line-height: 1.5;
  }

  .part-sec {
    border: 1px solid var(--line);
    border-radius: var(--radius);
    padding: var(--space-5);
    background: color-mix(in srgb, var(--paper) 4%, transparent);
    display: flex;
    flex-direction: column;
    gap: var(--space-5);
    width: 100%;
    max-width: 100%;
    box-sizing: border-box;
    min-width: 0;
  }

  .sec-header {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: var(--space-2);
    border-bottom: 1px solid var(--line);
    padding-bottom: var(--space-2);
    flex-wrap: wrap;
  }

  .sec-title {
    margin: 0;
    font-size: var(--h2-size);
    font-weight: var(--h2-weight);
    color: var(--ink);
    text-transform: lowercase;
  }

  .sec-tag {
    font-size: calc(var(--ui-size) * 0.82);
    color: var(--ink-soft);
  }

  .lede-copy {
    margin: 0;
    font-size: var(--lede-size);
    color: var(--ink);
    line-height: 1.6;
  }

  .sub-block {
    display: flex;
    flex-direction: column;
    gap: var(--space-2);
    min-width: 0;
  }

  .sub-title {
    margin: 0;
    font-size: var(--ui-size);
    color: var(--ink);
    text-transform: lowercase;
    font-weight: 600;
  }

  .sub-help {
    margin: 0;
    font-size: calc(var(--ui-size) * 0.82);
    color: var(--ink-soft);
    line-height: 1.5;
  }

  .fact-body {
    margin: 0;
    font-size: calc(var(--ui-size) * 0.95);
    color: var(--ink);
    line-height: 1.6;
  }

  .client-tabs {
    display: flex;
    flex-direction: column;
    gap: var(--space-3);
    margin-top: var(--space-1);
    min-width: 0;
  }

  .code-box {
    border: 1px solid var(--line);
    border-radius: var(--radius);
    background: color-mix(in srgb, var(--ink) 4%, var(--paper));
    overflow: hidden;
    width: 100%;
    max-width: 100%;
    box-sizing: border-box;
  }

  .code-head {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: var(--space-1) var(--space-3);
    border-bottom: 1px solid var(--line);
    background: color-mix(in srgb, var(--ink) 2%, var(--paper));
    min-height: 36px;
    gap: var(--space-2);
  }

  .code-label {
    font-size: calc(var(--ui-size) * 0.8);
    color: var(--ink-soft);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .code-box pre {
    margin: 0;
    padding: var(--space-3);
    overflow-x: auto;
    max-width: 100%;
    box-sizing: border-box;
    font-family: var(--font-mono);
    font-size: calc(var(--ui-size) * 0.85);
    line-height: 1.45;
    color: var(--ink);
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }

  .copy-btn {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    background: transparent;
    border: 1px solid var(--line);
    border-radius: var(--radius);
    color: var(--ink-soft);
    font-family: var(--font-mono);
    font-size: calc(var(--ui-size) * 0.78);
    padding: 2px 8px;
    min-height: 28px;
    cursor: pointer;
    white-space: nowrap;
    transition: color var(--dur-fast) ease-out, border-color var(--dur-fast) ease-out, background var(--dur-fast) ease-out;
  }

  .copy-btn:hover {
    color: var(--green);
    border-color: var(--green);
    background: color-mix(in srgb, var(--green) 6%, transparent);
  }

  .copy-btn:focus-visible {
    outline: 2px solid var(--green);
    outline-offset: 2px;
  }

  .prompt-grid {
    display: flex;
    flex-direction: column;
    gap: var(--space-2);
    margin-top: var(--space-1);
  }

  .prompt-card {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: var(--space-3);
    padding: var(--space-2) var(--space-3);
    border: 1px solid var(--line);
    border-radius: var(--radius);
    background: color-mix(in srgb, var(--ink) 2%, var(--paper));
    box-sizing: border-box;
  }

  .prompt-body {
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 0;
  }

  .prompt-label {
    font-size: calc(var(--ui-size) * 0.75);
    color: var(--ink-soft);
  }

  .prompt-text {
    margin: 0;
    font-size: calc(var(--ui-size) * 0.88);
    color: var(--ink);
    word-break: break-word;
  }

  .tools-grid {
    display: flex;
    flex-direction: column;
    gap: var(--space-3);
    margin-top: var(--space-1);
    min-width: 0;
  }

  .tool-card {
    border: 1px solid var(--line);
    border-radius: var(--radius);
    padding: var(--space-3);
    background: color-mix(in srgb, var(--ink) 2%, var(--paper));
    display: flex;
    flex-direction: column;
    gap: var(--space-2);
    min-width: 0;
    box-sizing: border-box;
  }

  .tool-head {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: var(--space-2);
    border-bottom: 1px solid color-mix(in srgb, var(--line) 60%, transparent);
    padding-bottom: 4px;
  }

  .tool-name {
    font-weight: 600;
    font-size: var(--ui-size);
    color: var(--green);
  }

  .tool-kind {
    font-size: calc(var(--ui-size) * 0.75);
    color: var(--ink-soft);
  }

  .tool-desc {
    margin: 0;
    font-size: calc(var(--ui-size) * 0.9);
    color: var(--ink);
    line-height: 1.5;
  }

  .param-group {
    display: flex;
    flex-direction: column;
    gap: 4px;
    margin-top: 2px;
    min-width: 0;
  }

  .param-title {
    font-size: calc(var(--ui-size) * 0.78);
    color: var(--ink-soft);
  }

  .param-list {
    margin: 0;
    padding-inline-start: var(--space-3);
    font-size: calc(var(--ui-size) * 0.82);
    color: var(--ink);
    line-height: 1.5;
    display: flex;
    flex-direction: column;
    gap: 4px;
  }

  .param-list code {
    color: var(--ink);
    background: color-mix(in srgb, var(--ink) 6%, var(--paper));
    padding: 1px 4px;
    border-radius: var(--radius);
  }

  .tool-card pre {
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    margin: 0;
    padding: var(--space-2) var(--space-3);
    background: color-mix(in srgb, var(--ink) 4%, var(--paper));
    border: 1px solid var(--line);
    border-radius: var(--radius);
    overflow-x: auto;
    max-width: 100%;
    box-sizing: border-box;
    font-size: calc(var(--ui-size) * 0.82);
    color: var(--ink);
    line-height: 1.4;
  }

  .flow-steps {
    margin: 0;
    padding: 0;
    list-style: none;
    display: flex;
    flex-direction: column;
    gap: var(--space-2);
  }

  .flow-steps li {
    display: flex;
    gap: var(--space-3);
    align-items: baseline;
    padding: var(--space-2) var(--space-3);
    border: 1px solid var(--line);
    border-radius: var(--radius);
    background: color-mix(in srgb, var(--ink) 2%, var(--paper));
  }

  .step-num {
    color: var(--green);
    font-weight: 600;
    min-width: 5.5em;
    flex: none;
    font-size: calc(var(--ui-size) * 0.88);
  }

  .step-desc {
    color: var(--ink);
    font-size: calc(var(--ui-size) * 0.85);
    line-height: 1.5;
  }

  .spec-dl {
    margin: 0;
    display: grid;
    gap: var(--space-2);
  }

  .spec-dl div {
    display: flex;
    gap: var(--space-3);
    align-items: baseline;
  }

  .spec-dl dt {
    min-width: 13em;
    flex: none;
    color: var(--ink-soft);
    font-size: calc(var(--ui-size) * 0.85);
  }

  .spec-dl dd {
    margin: 0;
    color: var(--ink);
    font-size: calc(var(--ui-size) * 0.85);
    line-height: 1.5;
  }

  .spec-dl code {
    background: color-mix(in srgb, var(--ink) 6%, var(--paper));
    padding: 1px 4px;
    border-radius: var(--radius);
  }

  .links-row {
    display: flex;
    gap: var(--space-3);
    flex-wrap: wrap;
    margin-top: var(--space-1);
  }

  .doc-link {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: var(--space-2) var(--space-3);
    border: 1px solid var(--line);
    border-radius: var(--radius);
    color: var(--ink);
    text-decoration: none;
    font-size: calc(var(--ui-size) * 0.85);
    background: color-mix(in srgb, var(--ink) 2%, var(--paper));
    transition: color var(--dur-fast) ease-out, border-color var(--dur-fast) ease-out;
  }

  .doc-link:hover {
    color: var(--green);
    border-color: var(--green);
  }

  .bottom-bar {
    padding-top: var(--space-3);
    border-top: 1px solid var(--line);
    display: flex;
    justify-content: flex-start;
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

  @media (max-width: 600px) {
    .part-sec {
      padding: var(--space-3);
      gap: var(--space-4);
    }
    .spec-dl div {
      flex-direction: column;
      gap: 2px;
      align-items: flex-start;
    }
    .spec-dl dt {
      min-width: 0;
    }
    .flow-steps li {
      flex-direction: column;
      gap: 4px;
    }
    .prompt-card {
      flex-direction: column;
      align-items: flex-start;
      gap: var(--space-2);
    }
    .prompt-card .copy-btn {
      align-self: flex-end;
    }
  }
</style>
