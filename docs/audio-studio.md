# استودیوی موسیقی و خوانش مستقیم

در ساخت قسمت، «خوانش عین متن» یک متن با زبان خودش را می‌خواند. مثلاً «سلام، امروز از باران می‌گوییم.» یا “Today we talk about rain.” گزینهٔ `verbatim: true` همراه با `text` در `POST /jobs` همین کار را می‌کند. ترکیب متن با درخواست نگارش یا ترجمه رد می‌شود. از اولین خط عنوان محلی ساخته می‌شود. با کنار هم گذاشتن `text` سطرهای متن نهایی باید ورودی اولیه به دست آید. تلفظ عددها، نشانه‌ها و مکث‌ها به موتور صوتی بستگی دارد. در صورت انتخاب موتور ابری، متن به آن موتور فرستاده می‌شود.

## مبنای انتخاب و تدوین، ۲۸ دسامبر ۲۰۲۶

| منبع غیرفارسی | کاربرد و محدودیت |
|---|---|
| [MIDiA: Sounds of 2026](https://midiaresearch.com/sounds-of-2026) و [دورهٔ نمونه‌گیری](https://midiaresearch.com/reports/splice-x-midia-sounds-of-2026) | گزارش ژانویهٔ ۲۰۲۶، رشد افروهاوس را در داده‌های ژانویه تا سپتامبر ۲۰۲۵ گزارش می‌کند. ریتم چندلایه برای افتتاحیه، نسخهٔ خلوت‌تر زیر گفتار. این آمار مصرف پادکست نیست. |
| [Splice: outlook 2027](https://splice.com/blog/edm-trends-music-producers-should-watch-in-2027) و [روش](https://splice.com/blog/wp-json/wp/v2/posts/41971) | دادهٔ جست‌وجو و دانلود سپتامبر ۲۰۲۵ تا اوت ۲۰۲۶ در مقایسه با سال قبل؛ ریتم شکسته و سنکوپ گاراژ برای گذارهای کوتاه. گرایش احتمالی ۲۰۲۷ است، نه اندازه‌گیری آینده. |
| [Epidemic Sound](https://www.epidemicsound.com/data-trends/) | جست‌وجوهای متغیر یک کاتالوگ، از جمله فضای آرام، برای طراحی بافت‌های کم‌تراکم. رتبهٔ جهانی نیست. |
| [Soundstripe](https://www.soundstripe.com/podcasts) و [فیلترها](https://soundstripe.com/knowledge/how-do-i-search-for-songs-using-filters) | تمپو، حس، شدت و کاربرد را جدا نشان بده تا یک قطعهٔ پرضرب با صدای بلند اشتباه نشود. |
| [Artlist: podcast](https://help.artlist.io/hc/en-us/articles/6185519579165-Using-the-assets-in-a-podcast)، [standalone](https://help.artlist.io/hc/en-us/articles/6185409352349-Using-the-music-in-a-playlist)، [Soundstripe: license](https://www.soundstripe.com/knowledge/licensing-usage/podcast-licensing) | اجازهٔ همگام‌سازی با پادکست به‌معنی اجازهٔ بازتوزیع فایل خام نیست. شرایط اشتراک و زمان انتشار را برای هر فایل شخصی بررسی کنید. هیچ فایل یا نمونهٔ کاتالوگ در بسته نیست. |
| [Adobe: ducking](https://helpx.adobe.com/lt/premiere-pro/how-to/automatic-audio-ducking.html)، [Auphonic: multitrack](https://auphonic.com/help/algorithms/multitrack.html) | اول فعالیت گفتار را جداگانه بسنج، سپس موسیقی را نرم پایین بیاور. بلندی نهایی پس از ترکیب تنظیم می‌شود. |
| [Apple: levels](https://podcasters.apple.com/support/893-audio-requirements) | پیشنهاد حدود ‎-16 LKFS ±1 و حداکثر ‎-1 dB true peak پیش از کدگذاری. هدف فعلی فیلتر نهایی ‎-16 و ‎-1.5 است؛ تضمین تک‌تک خروجی‌های فشرده نیست. |
| [Apple: chapters](https://podcasters.apple.com/support/5482-using-chapters-on-apple-podcasts) | توصیهٔ حداکثر شش فصل در ساعت و حداقل دو دقیقه برای هر فصل. نشانهٔ گذار موسیقایی فصل جدید نمی‌سازد. |

آغاز هویت برنامه را معرفی می‌کند، زمینه زیر گفتار قرار می‌گیرد، میان‌پرده برای تنفس بین دو بخش است، گذار تغییر موضوع را علامت می‌زند، فصل از نشانه‌های ساختاری استفاده می‌کند، تأکید کوتاه است و پایان روی آخرین جمله فرود می‌آید. هیچ‌کدام نباید زمان شروع گفتار یا زیرنویس را جابه‌جا کند.
