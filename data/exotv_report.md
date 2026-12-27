# ExoTV / com.exotv.net 1.4.0 — استخراج القنوات والمصادر

- وقت التوليد: `2026-12-26T23:53:51Z` (epoch `1798329231`)
- IP المستخدم لتوقيع روابط Gen: `9.246.151.149`
- المصدر: APK المرفق فقط.

## الملخص

- التصنيفات: **24** — القنوات: **345**
- تم حل مصدر/روابط: **320** قناة — غير محلولة: **25** قناة
- قنوات عليها رابط HLS متحقق منه فعليًا: **256**
- Backup: **216** قناة / **240** رابط؛ متحقق: **159** رابط في **159** قناة
- Gen: **88** قناة؛ مطابقة API: **76**؛ streams متحقق منها: **70**
- YTV: **40** قناة؛ محوّلة إلى Gen: **27**؛ streams متحقق منها: **26**
- O: **1** قناة؛ محلولة ومتحقق منها: **1**

## خريطة resolver kinds

| kind | العدد | ملاحظة |
|---|---:|---|
| backup | 216 | روابط مباشرة من `backupURLs` بهيدراتها |
| gen | 88 | Gen API الحديثة + اختيار السيرفر العكسي |
| ytv | 40 | Legacy API؛ 27 قناة beIN مربوطة ببديل Gen؛ 13 بلا رابط |
| o | 1 | O API — category 333 / id 4128 |

## القنوات حسب التصنيف

| التصنيف | القنوات | resolver kinds | متحقق |
|---|---:|---|---:|
| beIN FHD | 19 | gen=10, ytv=9 | 17 |
| beIN HD | 19 | gen=10, ytv=9 | 19 |
| beIN SD | 19 | gen=10, ytv=9 | 19 |
| Alwan Group | 26 | gen=26 | 24 |
| Thmanyah Sport | 6 | gen=6 | 6 |
| Alkass Sports | 8 | backup=7, gen=1 | 4 |
| Sports Channels | 8 | gen=8 | 0 |
| beIN Entertainment | 16 | backup=4, ytv=12 | 0 |
| Films Channels | 15 | backup=2, gen=13 | 10 |
| News Channels | 13 | backup=13 | 11 |
| Algeria | 16 | backup=15, ytv=1 | 14 |
| Egypt | 25 | backup=22, gen=3 | 9 |
| France | 17 | backup=17 | 15 |
| Iraq | 21 | backup=21 | 19 |
| Italy | 10 | backup=10 | 9 |
| Lebanon | 9 | backup=9 | 8 |
| Morocco | 14 | backup=13, gen=1 | 11 |
| Palestine | 7 | backup=7 | 6 |
| Syria | 8 | backup=8 | 7 |
| Tunisia | 11 | backup=11 | 4 |
| MBC SHAHID | 17 | backup=17 | 17 |
| MBC Group | 15 | backup=15 | 15 |
| Rotana Group | 12 | backup=12 | 11 |
| StarzPlay | 14 | backup=13, o=1 | 1 |

## أدلة تحقق مختارة

- **multi-host** — `beIN 2 FHD S1` — HTTP `200` — HLS=`True` — Content-Type=`image/png`
  - URL: `https://d12xh5ppj9sxwj.cloudfront.net/b2_1080/tracks-v1a1/mono.json?token=82edc2a22c85ea9b5f707314a5fd228a&ip=9.246.151.149`
  - Headers: `-H "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.3699"`
- **cdn-signed** — `beIN 7 FHD S1` — HTTP `200` — HLS=`True` — Content-Type=`application/vnd.apple.mpegurl`
  - URL: `https://j1.gen-cdn-akamaizd.sbs/b7/index.m3u8?token=6afef7086d1135679849200fcabd9f5b0d035acd-7bdc19223d86ec15-1798338969-1798328169&remote=9.246.151.149`
  - Headers: `-H "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36"`
- **o-direct** — `ostTest` — HTTP `200` — HLS=`True` — Content-Type=`application/vnd.apple.mpegurl`
  - URL: `https://www.my1oo.shop/x1/1_42.json?token=8d96933da03f358cfb126f43499efa9eb7dc4b42fbc5477149cdeac2f834dbe7&expires=1798346835&exp=167155605`
  - Headers: `-H "Referer: https://www2.maziika.shop/" -H "User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36"`

## القنوات غير المحلولة

العدد: **25**

| التصنيف | القناة | id | id_gen | parent | kind |
|---|---|---|---|---|---|
| Alkass Sports | Alkass 5 | none547 | 155 | الكاس | gen |
| Sports Channels | Sky Sport MAX | S.TV | 111 | sky_sport_italy | gen |
| Sports Channels | Sky Sport Mix | TSN489 | 119 | sky_sport_germany | gen |
| Sports Channels | Sky Sport Premier Legue | none11 | 120 | sky_sport_germany | gen |
| Sports Channels | Sky Sport Top Event | TSN493 | 122 | sky_sport_germany | gen |
| Sports Channels | ESPN | TSN492 | 78 | espn | gen |
| Sports Channels | ESPN 2 | TSN491 | 79 | espn | gen |
| Sports Channels | RMC SPORTS 1 | TNT | 63 | rmc_sports | gen |
| Sports Channels | RMC SPORTS 2 | TSN490 | 64 | rmc_sports | gen |
| Egypt | ON Sport | onnsspoo | 2 | اون_تايم | gen |
| Egypt | ON Sport Plus | plsonsport | 3 | اون_تايم | gen |
| Egypt | ON Sport Max | nonemud5k1ft | 173 | اون_تايم | gen |
| beIN Entertainment | beIN Movies 1 | 68 |  |  | ytv |
| beIN Entertainment | beIN Movies 2 | 69 |  |  | ytv |
| beIN Entertainment | beIN Movies 3 | 70 |  |  | ytv |
| beIN Entertainment | beIN Movies 4 | 71 |  |  | ytv |
| beIN Entertainment | beIN Series 1 | 66 |  |  | ytv |
| beIN Entertainment | beIN Series 2 | 67 |  |  | ytv |
| beIN Entertainment | beIN Drama | 64 |  |  | ytv |
| beIN Entertainment | beIN Gourmet | 65 |  |  | ytv |
| beIN Entertainment | beIN Fatafeat | 63 |  |  | ytv |
| beIN Entertainment | beIN Baraem | 62 |  |  | ytv |
| beIN Entertainment | beIN JEEM | 61 |  |  | ytv |
| beIN Entertainment | beIN Boomerang | 60 |  |  | ytv |
| Algeria | El Fadjr TV | 528 |  |  | ytv |

## ملاحظات روابط Gen المؤقتة

- روابط CDN signed تتضمن `now-1062` و`now+9738` وتُبنى من `base` و`id` و`key` وIP العام؛ أعد توليدها من `exotv_extraction.json` عند الاستخدام.
- روابط multi-host تعتمد `md5(ip + ":" + stream_key)`؛ اختُبرت مع UA المتصفح/بدون UA ورفضت `okhttp/5.4.0`، بينما CDN signed نجح مع `okhttp/5.4.0` ورفض UA الكروم.
- بعض السيرفرات أعادت 403 لاختبار UA معين؛ الملف يحفظ `app_headers` ونتيجة الاختبار لكل رابط منتخب.

## المخرجات

- `exotv_extraction.json`: كل التصنيفات والقنوات والخيارات والهيدرات ونتائج الفحص.
- `exotv_verified_links.json`: الروابط المتحقق منها فقط مع الهيدرات.
- `exotv_verified.m3u`: قائمة M3U للروابط المتحقق منها.
- `build_exotv_report.py`: سكربت إعادة البناء والفحص.
- `render_reports.py`: سكربت توليد التقرير وM3U من JSON.
