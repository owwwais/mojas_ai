# نشر RSSHub وبوت فرز الأخبار معاً

تم ربط الكود مع مشروع **موجز اليمن الشخصي** الموجود في المجلد الأب `YEMNEWS.AI`. التسلسل:

إكس ← RSSHub ← مصادر البوت ← تحليل وتصنيف Groq ← موجز وتنبيهات تيليجرام.

لم يُرسل شيء إلى تيليجرام أثناء هذا الإعداد. ملفات التشغيل جاهزة؛ تشغيلها الحي يحتاج Docker يعمل ومفاتيح الخدمات الصالحة. الاشتراكات التي ستستورد للبوت هي الحسابات الأربعة التي حددتها؛ حسابك وخلاصة home متاحان في التصدير العام، ومستبعدان من استيراد الأخبار الافتراضي لتقليل التكرار والمصادر غير المقصودة.

## الاستضافة التي أنصح بها

خادم VPS مدفوع بنظام Ubuntu 24.04 LTS، بمعالج x86_64 ونواتين وذاكرة 4 GB وقرص 40 GB كنقطة بداية للمشروعين. هذا تقدير احتياج للمشروع وليس حداً رسمياً؛ راقب الاستهلاك بعد التشغيل. يمكنك اختياره من [Hetzner Cloud](https://www.hetzner.com/cloud/) أو مزود VPS تثق به. تحقق من سعر الخادم والضريبة وIPv4 والنسخ الاحتياطية في شاشة الطلب قبل الدفع. لا تحتاج بطاقة رسومية لأن Groq ينفذ التحليل خارج الخادم.

الخادم يبقى مستقلاً عن حاسوبك. لا تحتاج نطاقاً ولا منافذ ويب عامة لأن البوت يسحب RSS ويرسل إلى Telegram باتصالات صادرة. اسمح باتصال SSH من عنوانك، وأبقِ 1200 و6379 مغلقين خارجياً. `restart: unless-stopped` يعيد تشغيل الحاويات بعد التعطل وإقلاع Docker؛ ليس ضماناً لعدم الانقطاع أو لإصلاح انتهاء جلسة إكس.

يمكن اختيار صورة Docker CE جاهزة من المزود، أو تثبيت Docker Engine وCompose باتباع [تعليمات Docker الرسمية لأوبونتو](https://docs.docker.com/engine/install/ubuntu/). على الخادم نستخدم Docker Engine، ولا نحتاج Docker Desktop أو WSL.

## 1. تجهيز الخادم ورفع الملفات

أنشئ خادماً بمفتاح SSH ومستخدماً إدارياً. في الأمثلة التالية `USER` هو المستخدم و`SERVER_IP` عنوان الخادم. استبدلهما. تأكد أن Docker مثبت ثم:

```bash
sudo systemctl enable --now docker
sudo docker compose version
mkdir -p ~/yemnews
```

ملف `exports/yemnews-deploy.tar.gz` يحتوي الكود والإعدادات العامة فقط، ويستبعد التوكنات وقاعدة البيانات والسجلات. من PowerShell داخل `rsshub-service`:

```powershell
scp .\exports\yemnews-deploy.tar.gz USER@SERVER_IP:~/yemnews/
scp ..\.env USER@SERVER_IP:~/yemnews/.env
ssh USER@SERVER_IP "mkdir -p ~/yemnews/rsshub-service"
scp .\.env USER@SERVER_IP:~/yemnews/rsshub-service/.env
```

ملف `.env` الأب يخص Groq وتيليجرام، والملف داخل `rsshub-service` يخص توكن إكس؛ لا تدمجهما. النقل بـ SSH مشفر. لا تلصق قيمهما في المحادثة. على الخادم:

```bash
cd ~/yemnews
tar -xzf yemnews-deploy.tar.gz
chmod 600 .env rsshub-service/.env
cd rsshub-service
sudo docker compose -f compose.yaml -f compose.bot.yaml config --quiet
sudo docker compose -f compose.yaml -f compose.bot.yaml pull rsshub redis
sudo docker compose -f compose.yaml -f compose.bot.yaml build yemenbrief
sudo docker compose -f compose.yaml -f compose.bot.yaml up -d --wait rsshub redis
python3 manage.py check
```

إذا فشل فحص إكس فلا تبدأ البوت على افتراض نجاح المصادر؛ راجع جلسة إكس وسجلات RSSHub أولاً. افحص المفاتيح أيضاً دون إرسال موجز:

```bash
sudo docker compose -f compose.yaml -f compose.bot.yaml run --rm --no-deps yemenbrief python bot.py check
```

## 2. حفظ تاريخ الأخبار قبل النقل

**أوقف نسخة البوت القديمة قبل تشغيل البوت على الخادم.** لا تشغّل نسختين مستقلتين للبوت نفسه؛ قد تتعارضان في استقبال رسائل Telegram وتكرران الإرسال. RSSHub وحده لا يرسل رسائل.

إن كنت تستخدم النسخة المحلية `python bot.py run`، أوقفها بـ Ctrl+C أولاً. احتفظ بنسخة متسقة من SQLite من داخل مجلد `YEMNEWS.AI`:

```powershell
python -c "import sqlite3; src=sqlite3.connect('file:data/news.db?mode=ro', uri=True); dst=sqlite3.connect('rsshub-service/exports/news-backup.db'); src.backup(dst); dst.close(); src.close()"
scp .\rsshub-service\exports\news-backup.db USER@SERVER_IP:~/yemnews/rsshub-service/exports/news-backup.db
```

استخدم المسار الفعلي إن كان `DATABASE_PATH` مختلفاً. إذا لم توجد قاعدة سابقة فهذه بداية جديدة ويمكن تجاوز النقل. استعد النسخة **مرة واحدة فقط قبل أول تشغيل أو استيراد على الخادم**، ولا تستبدل قاعدة خادم بدأ بالفعل جمع أخبار جديدة:

```bash
cd ~/yemnews/rsshub-service
sudo docker compose -f compose.yaml -f compose.bot.yaml run --rm --no-deps --user root -v "$PWD/exports/news-backup.db:/tmp/news-backup.db:ro" yemenbrief python -c "from pathlib import Path; import shutil,os; p=Path('/app/data/news.db'); assert not p.exists(), 'Database already exists; refusing overwrite'; shutil.copyfile('/tmp/news-backup.db', p); os.chown(p,10001,10001)"
```

إذا كان البوت القديم يعمل أصلاً في Docker **على الخادم نفسه**، أوقفه وحدد اسم volume القديم باستخدام `docker volume ls` و`docker inspect`، ثم أضف `NEWS_DATA_VOLUME=اسم_volume_القديم` إلى `.env` داخل `rsshub-service` لاستخدام البيانات نفسها. لا تخمّن اسم volume ولا تشغّل النسختين معاً. عند نقل volume من خادم آخر خذ نسخة SQLite متسقة من الحاوية القديمة ثم انقلها بالطريقة السابقة.

## 3. استيراد حسابات إكس وبدء البوت

من مجلد `~/yemnews/rsshub-service`، وبعد إيقاف النسخة القديمة وحفظ البيانات:

```bash
sudo docker compose -f compose.yaml -f compose.bot.yaml run --rm --no-deps yemenbrief python import_sources.py
sudo docker compose -f compose.yaml -f compose.bot.yaml up -d yemenbrief
sudo docker compose -f compose.yaml -f compose.bot.yaml ps
```

الاستيراد يستخدم آلية البوت القائمة، ويتجنب تنبيهات عاجلة عن المقالات الموجودة لحظة الإضافة، ولا يرسل رسائل بنفسه. يحتفظ يمن مونيتور بموقعه كمصدر أساسي. الحد الحالي عشرة مصادر إضافية بما فيها المصادر السابقة؛ الأداة تفشل بوضوح إذا بلغ الحد.

أرسل أنت للبوت `/sources` للتحقق من الحسابات الأربعة ثم `/news` لتجربة مسار التلخيص والفرز والإرسال كاملاً. لا تعتبر تشغيل الحاويات وحده اختباراً لنجاح Groq أو تيليجرام. راقب أول موجز مجدول فعلياً.

## 4. إضافة حساب جديد لاحقاً

من مجلد الخدمة على الخادم:

```bash
python3 manage.py add @NEW_ACCOUNT
sudo docker compose -f compose.yaml -f compose.bot.yaml stop yemenbrief
sudo docker compose -f compose.yaml -f compose.bot.yaml run --rm --no-deps yemenbrief python import_sources.py
sudo docker compose -f compose.yaml -f compose.bot.yaml up -d yemenbrief
```

أو أرسل في تيليجرام مباشرة بعد تشغيل النسخة المعدلة:

```text
/addsource http://rsshub:1200/twitter/user/NEW_ACCOUNT/includeReplies=0&includeRts=0
```

استبدل `NEW_ACCOUNT` بالمعرف بدون @. اسم `rsshub` عنوان داخلي يفهمه البوت داخل شبكة Docker، ولا يفتح في متصفح حاسوبك. يدعم الكود المعدل هذا الاستثناء فقط عندما يكون `RSSHUB_BASE_URL` مضبوطاً، ويمنع إعادة التوجيه إلى خدمات داخلية أخرى. بقية المصادر ما زالت تتطلب HTTPS عاماً.

الإضافة في Telegram لا تعدل `accounts.json`. والحذف بأمر `manage.py remove` لا يحذف المصدر من قاعدة البوت؛ استخدم `/sources` ثم `/removesource ID` أيضاً. إعداد الحسابات ملف توليد روابط وليس مزامنة حذف تلقائية. `owner` مستبعد من استيراد الأخبار الآلي، ويمكن إضافته يدوياً عبر أمر Telegram عند الرغبة.

## 5. التشغيل الدائم والمتابعة

- دورة فحص البوت في ملف التشغيل المشترك 15 دقيقة، بدلاً من الدقيقتين الافتراضيتين. الطلب اليدوي قد يفحص قبل ذلك؛ Redis يخفف الطلبات المتكررة.
- التخزين الدائم للبوت في volume باسم `yemnews_news_data` ما لم تحدد `NEWS_DATA_VOLUME`. لا تستخدم `docker compose down -v` لأنه يحذف البيانات.
- فعّل نسخ الخادم الاحتياطية، وخذ نسخة SQLite متسقة دورياً خارج الخادم. راقب فشل الخدمة وامتلاء القرص وانتهاء توكن إكس.
- راجع `docker compose -f compose.yaml -f compose.bot.yaml logs --tail 100` محلياً. لا تنشر السجلات قبل تنقيح الأسرار.
- الصورة متغيرة ما لم تثبت `RSSHUB_IMAGE` على digest؛ راجع README قبل الإنتاج والتحديثات.
- لا توجد استضافة مضمونة بلا انقطاع، ولا تضمن RSS التقاط كل المنشورات. صحة المحتوى تبقى مسؤولية مصادره والتلخيص ينسب الادعاءات إليها.

## التحقق المنجز

اختبارات أداة الإدارة، وحماية عنوان RSSHub والتحويلات، واختبارات البوت الأصلية تُشغّل محلياً. نشر VPS يحتاج عنوان خادم وطريقة وصول SSH لم تُحدد بعد. يجب إتمام فحص التغريدات ومفاتيح الخدمات والاستيراد بعد توفر Docker عامل؛ إعداد الملفات وحده لا يعني أن الربط اشتغل حياً.
