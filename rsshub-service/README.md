# YEMNEWS — تحويل حسابات إكس إلى RSS

خدمة RSSHub خاصة مع Redis للتخزين المؤقت، وأداة Python لإدارة الحسابات وتصدير الاشتراكات. لا تحتاج الأداة إلى مكتبات pip.

## الحسابات المجهزة

حسابك `@owasiann` والحسابات `@suhailchannel` و`@TaizTime` و`@taha_saleh_taiz` و`@FaresALhemyari` موجودة في `accounts.json`. التصفية الافتراضية تستبعد الردود وإعادة النشر من خلاصات الحسابات.

أضفنا أيضاً `/twitter/home` للخط الزمني للحساب الذي يخصه التوكن. كتابة اسم حسابك في الإعدادات **لا تغيّر هوية التوكن**. إن كان التوكن لحساب آخر فستظهر متابعات ذلك الحساب. هذه خلاصة حديثة محدودة وليست أرشيفاً كاملاً أو استيراداً لقائمة أسماء المتابَعين؛ وقد تختلف العناصر التي يعيدها إكس. الخلاصات المنفصلة للحسابات الأربعة أوضح للتحكم في المصادر.

## التشغيل على Windows

المتطلبات: Python 3.10+ وDocker Desktop يعمل بوضع Linux containers مع Docker Compose v2. نزّل Docker من [المصدر الرسمي](https://docs.docker.com/desktop/setup/install/windows-install/). قد يتطلب تفعيل WSL2 وإعادة التشغيل. افتح PowerShell جديداً بعد التثبيت ثم داخل مجلد المشروع:

```powershell
python manage.py init
python manage.py export
python manage.py start
python manage.py status
python manage.py check
```

`init` يستورد قيمة التوكن من الملف المحلي `athu_token.txt` دون طباعتها، أو يطلبها بإدخال مخفي إن لم يجد الملف. يقبل القيمة وحدها أو `auth_token=VALUE`. إذا كان `.env` موجوداً فلن يستبدله. التحقق من شكل التوكن لا يثبت صلاحيته لدى إكس.

`start` ينتظر فحوص صحة الحاويات. `check` يطلب كل خلاصة بـ GET، يتحقق من RSS/Atom وعدد العناصر، ويعرض تاريخ أول عنصر لتراجع حداثته. يفصل بين الطلبات بخمس ثوانٍ؛ ظهور HTML أو خلاصة فارغة لا يُعد نجاحاً. فحص `/healthz` وحده لا يثبت نجاح الاتصال بإكس.

## إضافة الحسابات التي تتابعها

```powershell
python manage.py add @ACCOUNT1 @ACCOUNT2
python manage.py add https://x.com/ACCOUNT3
python manage.py list
python manage.py remove @ACCOUNT2
```

استبدل الأسماء التجريبية بأسماء الحسابات. لا تحتاج إلى إعادة تشغيل RSSHub عند الإضافة. هذه الأوامر تضيف مصادر RSS فقط، ولا تضغط زر المتابعة على إكس. تتولد الملفات تلقائياً في `exports`:

- `feeds.txt`: رابط لكل سطر؛ انسخ المطلوب إلى بوت الأخبار.
- `feeds.json`: أسماء المصادر وروابطها لربطها برمجياً.
- `subscriptions.opml`: استيراد جميع الاشتراكات في قارئ RSS يدعم OPML.

لإضافة منشورات كل المتابَعين في رابط واحد استخدم:

```text
http://localhost:1200/twitter/home/includeRts=0&readable=1&showAuthorInTitle=1
```

هذا يعتمد على حساب التوكن. استخدم توكناً واحداً عندما تريد خطاً زمنياً محدداً؛ تعدد التوكنات قد يغيّر الحساب المستخدم. لا توجد مزامنة تلقائية لأسماء المتابَعين إلى `accounts.json`.

لجمع مجموعة محددة في مصدر واحد أنشئ List على إكس وأضف أعضاءها هناك، ثم انسخ الرقم من `https://x.com/i/lists/123456789`:

```powershell
python manage.py add-list 123456789
```

هذا لا ينشئ القائمة ولا يضيف أعضاء إليها على إكس. تغييرات عضويتها تدار هناك. لتضمين الردود أو إعادة النشر في خلاصات الحسابات عدّل `include_replies` أو `include_retweets` إلى `true` في `accounts.json` ثم نفذ `python manage.py export`. خيار الردود مخصص لخلاصة المستخدم، وليس مرشحاً مضموناً لخلاصة home أو list.

## النشر على خادم Linux / VPS

1. جهّز خادماً به Python 3.10+ و[Docker Engine مع Compose plugin](https://docs.docker.com/engine/install/). استخدم مستخدماً مصرحاً له بتشغيل Docker.
2. انقل `compose.yaml` و`.env.example` و`manage.py` و`accounts.json` و`README.md` إلى مجلد خاص مثل `~/rsshub-service`. لا تنشر ملف التوكن أو `.env` في Git أو مجلد ويب عام.
3. داخل المجلد نفّذ الأوامر التالية. `init` سيطلب التوكن بشكل مخفي إذا لم تنقل ملفه. لا تمرر التوكن في سطر الأوامر.

```bash
python3 manage.py init
chmod 600 .env
docker compose pull
python3 manage.py start
python3 manage.py export
python3 manage.py check
```

الخدمة مربوطة افتراضياً بـ `127.0.0.1:1200` فقط وRedis لا يملك منفذاً منشوراً. للبوت على **الخادم نفسه خارج Docker** استخدم `http://localhost:1200/...`.

للبوت داخل Docker، اربطه بالشبكة `yemnews-rss_default` بعد تشغيل الخدمة، وعرّفها كشبكة `external` في ملف Compose للبوت ليستمر الربط بعد إعادة إنشائه. عنوان RSSHub من تلك الشبكة هو `http://rsshub:1200`؛ `localhost` داخل حاوية البوت يشير إلى البوت نفسه. لتصدير روابط مناسبة للبوت:

```bash
python3 manage.py set-base-url http://rsshub:1200
```

هذا يعدّل الروابط المصدّرة فقط، ولا يغير منفذ الخدمة. لن تعمل هذه الروابط من جهازك أو من Python على المضيف؛ لاختبارها محلياً أعد العنوان إلى `http://localhost:1200` ثم صدّر عنوان البوت بعد الاختبار.

للوصول من جهازك إلى الخادم دون فتح المنفذ للإنترنت، افتح نفق SSH وأبقِه يعمل:

```bash
ssh -N -L 1200:127.0.0.1:1200 USER@SERVER_IP
```

ثم استخدم روابط `http://localhost:1200` محلياً. إذا احتجت وصولاً دائماً بين خادمين، استخدم شبكة خاصة أو نفقاً مُداراً. هذه الحزمة لا تنشر نطاقاً عاماً ولا تعدّ HTTPS أو المصادقة العامة؛ لا تغيّر الربط إلى `0.0.0.0` لمجرد إتاحة الخدمة عن بعد.

## التشغيل والصيانة

```bash
docker compose ps
docker compose logs --tail 100 rsshub
python3 manage.py stop
```

راجع السجلات محلياً؛ قد تتضمن تفاصيل حساسة فلا تشاركها قبل تنقيحها. لتجديد جلسة إكس عدّل `TWITTER_AUTH_TOKEN` داخل `.env` ثم نفّذ `docker compose up -d --force-recreate rsshub`. تسجيل الخروج أو انتهاء الجلسة قد يبطل التوكن.

تستخدم الحزمة صورة RSSHub الرسمية الخفيفة: مسارات user وhome وlist الحالية لا تتطلب Chromium. القيمة الافتراضية `latest` تسهّل التثبيت الأول لكنها متغيرة. بعد اختبار إصدار ناجح احفظ معرّف الصورة:

```bash
docker image inspect diygod/rsshub:latest --format '{{index .RepoDigests 0}}'
```

ضع الناتج كقيمة `RSSHUB_IMAGE` في `.env` وثبّته قبل الاعتماد الإنتاجي. احتفظ بالمعرّف السابق للرجوع إليه. عند التحديث اختر صورة جديدة صراحة، اسحبها، ثم أعد التشغيل واختبر الخلاصات. لا توجد تحديثات تلقائية في هذه الحزمة.

تخزين المسارات مضبوط على 900 ثانية والمحتوى على 1800 ثانية. التخزين المؤقت يقلل الطلبات ولا يمنع قيود إكس بشكل مضمون. اجعل البوت يفحص كل 15–30 دقيقة مع تباعد الطلبات، واحفظ GUID/رابط كل منشور لمنع إعادة إرساله. الخدمة تعرض أحدث العناصر المتاحة ولا تضمن التقاط كل منشور بين الفحوص ولا تحتفظ بأرشيف دائم. عند 429 خفف الطلبات وانتظر؛ عند 401/403 تحقق من الجلسة. لا تحذف Redis لمعالجة كل خطأ عابر.

## التحقق وحدود التسليم

```bash
python -m unittest discover -s tests -v
docker compose config --quiet
```

استخدم `--quiet` لتجنب طباعة الإعدادات المحلولة التي تحتوي التوكن. اختبارات Python تتحقق من إدارة المصادر والتصدير والتوكن وفحص XML باستخدام استجابات محلية؛ لا تثبت اتصال إكس. لم يكن Docker مثبتاً على جهاز الإعداد عند إنشاء الحزمة، لذلك يلزم تشغيل الحاويات وإجراء الفحص الحي بعد تثبيته. لم يتم رفع هذه الملفات إلى أي خادم.

المراجع الرسمية التي بُنيت عليها المسارات: [user](https://github.com/DIYgod/RSSHub/blob/master/lib/routes/twitter/user.ts)، [home](https://github.com/DIYgod/RSSHub/blob/master/lib/routes/twitter/home.ts)، [list](https://github.com/DIYgod/RSSHub/blob/master/lib/routes/twitter/list.ts)، [خيارات تويتر](https://github.com/DIYgod/RSSHub/blob/master/lib/routes/twitter/namespace.ts)، [Compose الرسمي](https://github.com/DIYgod/RSSHub/blob/master/docker-compose.yml). قد تتغير واجهات إكس والمسارات بمرور الوقت.
