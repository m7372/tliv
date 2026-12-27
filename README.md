# الأميري لايف

مشغل IPTV عربي أسود بواجهة RTL، مبني من بيانات ExoTV المستخرجة، مع بدء تشغيل من أقل جودة متاحة وعرض **الجودة الفعلية** أثناء البث.

- APK جاهز: [`amirilive.apk`](amirilive.apk) — الحزمة `com.mh.amirilive`، الإصدار 1.0، Android 6+ (minSdk 23)، يدعم شاشات اللمس وAndroid TV.
- الأيقونة: من الملف المرفق `icon.jpg` مع توليد `icon-192.png` و`icon-512.png` و`banner.png`.
- الكتالوج: 24 تصنيفاً و345 قناة (320 قناة لها مصدر، 25 قناة بدون مصدر حالياً في بيانات ExoTV).

## المميزات

- واجهة عربية RTL سوداء/ذهبية، بحث فوري، تصنيفات، وبطاقات قنوات مع الأيقونات.
- مشغل HLS.js داخل التطبيق مع:
  - بدء تلقائي من **أقل جودة متاحة** للقناة.
  - شارة **الجودة الفعلية** بجانب اسم القناة (480p / 720p / 1080p حسب المستوى الفعلي).
  - زر **الجودة**: اختيار جودات القناة (480 SD / 720 HD / 1080 FHD ...) أو مستويات البث الداخلية أو الوضع التلقائي.
  - زر **التمديد**: تمديد الصورة لملء الشاشة (stretch) وإيقافه.
  - زر **المسارات**: اختيار المسار الصوتي عند توفر أكثر من مسار.
  - زر **القنوات**: قنوات نفس المجموعة/التصنيف مع إمكانية تبديل التصنيف أثناء التشغيل.
  - إعادة المحاولة تلقائياً عند فشل مصدر: يجرب روابط/جودات/مضيفين بدلاء.
- وضع Android TV: `LEANBACK_LAUNCHER`، تنقّل بالريموت، إخفاء شريط النظام، منع قفل الشاشة أثناء التشغيل.
- إعادة توجيه الرابط عبر `/proxy` مع إعادة كتابة m3u8 وتمرير Range، حتى تعمل الروابط المحمية بـ Referer/User-Agent/Token.
- مصدر O يتم فك تشفيره وتجديده تلقائياً (AES-256-CBC) عند قرب انتهاء الرابط.

## التثبيت على Android

1. انقل `amirilive.apk` إلى الهاتف/الرسيفر.
2. فعّل «تثبيت تطبيقات غير معروفة» ثم ثبّت الملف.
3. التطبيق موقّع بـ v1 + v2 + v3.

## التشغيل على Samsung/LG/Smart TV أو الكمبيوتر

هذه الأجهزة لا تقبل حزم APK. شغّل سيرفر TV/PWA من أي جهاز على نفس الشبكة:

```bash
cd tliv
python3 tools/tv_server.py --host 0.0.0.0 --port 8080
```

ثم من متصفح التلفاز افتح:

```text
http://<IP-الجهاز-الذي-يشغّل-السيرفر>:8080/
```

- على Tizen/webOS استخدم «إضافة إلى الشاشة الرئيسية» لتحويله إلى PWA.
- السيرفر يشمل نفس الواجهة ونفس `/api/resolve` و`/proxy` (بايثون stdlib فقط، بدون مكتبات خارجية).
- ملاحظة: التطبيقات الأصلية بصيغة Tizen WGT / webOS IPK تحتاج SDK وشهادات نشر خاصة بكل متجر؛ استخدام PWA هو الحل العملي بدون ذلك.

## البناء من المصدر

المتطلبات: JDK (`javac`/`java`)، `keytool`، وSDK يحتوي `platforms/android-34/android.jar` و`build-tools` مع `d8.jar` و`apksigner.jar`، إضافة إلى Python 3 و`Pillow` لتوليد الأيقونات.

```bash
cd tliv
./build.sh /tmp/opencode/sdk
```

خطوات البناء: `build_catalog.py` → `make_icon.py` → `build_apk.py` (javac → d8 → AXML/ARSC يدوي → zip → apksigner).

- `app/src/main/assets/catalog.json`: الكتالوج المولد من `data/exotv_extraction.json`.
- `app/src/main/java/com/mh/amirilive/Core.java`: أدوات m3u8 والتشفير والتوقيع.
- `app/src/main/java/com/mh/amirilive/Engine.java`: resolver، بروكسي، O refresh، IP، Range.
- `app/src/main/java/com/mh/amirilive/MainActivity.java`: WebView، جسر JavaScript، الوضع المملوء للشاشة.
- `app/src/main/assets/index.html`: الواجهة والمشغل.
- `tools/tv_server.py`: سيرفر TV/PWA مع AES-256 نقي بايثون. اختبار ذاتي:
  ```bash
  python3 tools/tv_server.py --selftest
  ```

## مصادر القنوات والمنطق

- **multi-host (Gen)**: `token = md5(ip + ":" + streamKey)` ثم `host + path + ?token=...&ip=...`، مع تجربة عدة مضيفين وUser-Agents.
- **cdn-signed**: توقيع `sha1(sid + ip + a + b + key + rnd)` مع `a = now-1062` و`b = now+9738`.
- **direct/backup**: روابط m3u8 مباشرة من بيانات ExoTV.
- **O**: جلب API، فك Base64، ثم AES-256-CBC/PKCS7، واختيار العنصر المطلوب وتجديده.
- IP العام يُجلب من `g1.notnowplz.workers.dev` ثم `api.ipify.org` مع IP احتياطي من التقرير.

## قيود معروفة

- 25 قناة (12 Gen + 13 YTV) بدون رابط في بيانات ExoTV المصدرية؛ تظهر «غير متاحة».
- بعض روابط Backup قد تنتهي أو ترفض الطلبات؛ التطبيق ينتقل لبديل تلقائياً.
- Tizen/webOS الأصليان غير مبنيين كحزم متجر؛ استخدم PWA.
- بعد تحديث الكتالوج أعد تشغيل `./build.sh` لإعادة تضمينه في APK.
