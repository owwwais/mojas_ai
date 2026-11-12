# النشر على Railway بدون إدارة خادم

هذا هو مسار النشر المقترح الآن بدلاً من VPS. لا تحتاج Docker Desktop على حاسوبك؛ Railway يبني صورة البوت ويشغل الخدمات.

## الخدمات

أنشئ مشروعاً واحداً وبيئة واحدة فيها ثلاث خدمات صغيرة، وليس ثلاث آلات افتراضية:

1. **Redis**: أضفه من قالب Redis في Railway للتخزين المؤقت.
2. **rsshub**: خدمة من Docker Image بالصورة `diygod/rsshub:latest`، بدون Public Domain. ثبّت digest لاحقاً بعد نجاح الاختبار.
3. **yemenbrief**: البوت من مستودع GitHub خاص يحتوي `bot.py` المعدل و`Dockerfile` و`.dockerignore` الموجودة في مجلد `YEMNEWS.AI`. لا ترفع `.env` أو التوكنات أو `data` أو `exports`. لا ترفع مجلد المشروع كاملاً دون مراجعة الملفات المستبعدة؛ الأفضل بدء المستودع بهذه الملفات الثلاثة فقط.

لا تستخدم ملف Compose لتشغيل الخدمات داخل خدمة Railway واحدة. لوحة المنصة تدير كل خدمة على حدة.

## متغيرات rsshub

أضفها في Variables؛ أدخل التوكن سراً في اللوحة:

```dotenv
NODE_ENV=production
PORT=1200
LISTEN_INADDR_ANY=true
CACHE_TYPE=redis
CACHE_EXPIRE=900
CACHE_CONTENT_EXPIRE=1800
LOGGER_LEVEL=warn
NO_LOGFILES=true
TWITTER_AUTH_TOKEN=ضع_التوكن_محلياً_في_لوحة_Railway
```

أضف `REDIS_URL` باستخدام **Reference Variable** إلى `REDIS_URL` في خدمة Redis. إذا كان اسمها `Redis` فالصيغة المعتادة `${{Redis.REDIS_URL}}`؛ استخدم اختيار اللوحة لتجنب أخطاء الأسماء. اضبط فحص الصحة على `/healthz` والمنفذ على 1200 إن طلبت اللوحة. هذا الفحص لا يثبت صلاحية جلسة إكس.

## إعداد البوت

اربط مستودع البوت واختر Dockerfile الموجود في جذر المستودع. لا يحتاج البوت Public Domain أو HTTP healthcheck لأنه عملية خلفية تتصل بتيليجرام. الأمر الافتراضي في Dockerfile هو `python bot.py run`.

أضف القيم الموجودة في `.env` الخاص بالبوت إلى Variables، وأهمها `GROQ_API_KEY` و`TELEGRAM_BOT_TOKEN` و`TELEGRAM_CHAT_ID`. ثم:

```dotenv
RSSHUB_BASE_URL=http://rsshub.railway.internal:1200
DATABASE_PATH=/app/data/news.db
POLL_SECONDS=900
RAILWAY_RUN_UID=0
```

استخدم الاسم الخاص الفعلي لخدمة RSSHub من لوحة Networking إذا كان مختلفاً. قيمة `RAILWAY_RUN_UID=0` تعالج صلاحيات volume مع صورة البوت التي تستخدم UID غير root؛ راجع مرجع volumes الرسمي أدناه.

أضف **Volume** للبوت عند `/app/data` قبل أول تشغيل، وفعّل نسخه الاحتياطية. بدونه قد يضيع سجل الأخبار والمصادر عند إعادة النشر. استخدم نسخة واحدة من البوت، وأوقف النسخة المحلية قبل تشغيل السحابية لتجنب تعارض استقبال Telegram. إذا أردت الحفاظ على السجل القديم، انقل نسخة SQLite متسقة إلى volume قبل بدء البوت؛ لا تستبدل قاعدة سحابية بدأت بالفعل جمع بيانات.

عطّل Serverless/App Sleeping للبوت وRSSHub لضمان بقاء حلقة المراقبة عاملة، واختر سياسة إعادة تشغيل مناسبة. لا تضف Cron للبوت لأنه يدير جدوله داخلياً.

## إضافة المصادر بعد التشغيل

بعد التأكد من أن الخدمات تعمل، أرسل أنت للبوت هذه الأوامر، واحداً بعد اكتمال الآخر:

```text
/addsource http://rsshub.railway.internal:1200/twitter/user/suhailchannel/includeReplies=0&includeRts=0
/addsource http://rsshub.railway.internal:1200/twitter/user/TaizTime/includeReplies=0&includeRts=0
/addsource http://rsshub.railway.internal:1200/twitter/user/taha_saleh_taiz/includeReplies=0&includeRts=0
/addsource http://rsshub.railway.internal:1200/twitter/user/FaresALhemyari/includeReplies=0&includeRts=0
```

ثم `/sources` للتحقق، و`/news` لتجربة الفلترة والتلخيص والإرسال. لإضافة حسابك استبدل اسم المصدر بـ `owasiann` عند الرغبة. الحسابات ليست مضافة لقاعدة البوت حتى ينجح الاستيراد أو `/addsource`؛ تجهيز الروابط وحده لا يضيفها.

لا تستخدم `exports/bot-feeds.json` الخاص بـ Docker Compose كما هو على Railway؛ عنوان `rsshub:1200` فيه خاص بشبكة Compose. أوامر Telegram أعلاه تستخدم اسم Railway الصحيح.

## التكلفة وRender

خطة Railway Hobby تبدأ حالياً من 5 دولارات شهرياً وتشمل 5 دولارات استخدام. هذه ليست تكلفة نهائية مضمونة للمشروع؛ يُحاسب الاستهلاك الزائد، وتكلفة Groq منفصلة. راقب Usage واضبط تنبيهات الميزانية؛ سقف إنفاق صارم قد يوقف الخدمات عند بلوغه.

Render يدعم المشروع أيضاً: البوت Background Worker، وRSSHub Private Service، وRedis عبر Key Value، مع Persistent Disk للبوت. التشغيل المستمر يتطلب خطة مناسبة؛ Render Free Web Services تدخل السكون بعد 15 دقيقة من غياب الحركة الواردة ولا توفر قرصاً دائماً. لذلك أوصي بـ Railway لهذا الإعداد، لا باعتباره مجانياً دائماً.

لم يُنشأ حساب استضافة أو اشتراك مدفوع، ولم يُنشر المشروع سحابياً بعد. التثبيت المحلي لـ Docker لم يكتمل، لكنه ليس شرطاً لهذا المسار.

المراجع: [أسعار Railway](https://docs.railway.com/pricing/plans)، [الشبكة الخاصة](https://docs.railway.com/networking/private-networking)، [volumes والصلاحيات](https://docs.railway.com/volumes/reference)، [Serverless](https://docs.railway.com/deployments/serverless)، [حدود Render المجاني](https://render.com/docs/free).
