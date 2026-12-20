# Tradebot | بوت تداول فوري شخصي

يعمل على جهازك باستخدام Python 3.12 وSQLite. الوضع الافتراضي محاكاة محلية برصيد 10,000 USDT. يشتري البوت أصولًا فورية ويبيع من مراكزه فقط. لا يستخدم الرافعة أو العقود أو البيع على المكشوف. التداول ينطوي على خطر خسارة رأس المال.

**English quick start** — Use Python 3.12. Install the pinned requirements, run pytest and start with `run --once --demo`. Paper is the default. Never commit credentials. All candle times are UTC.

## 1. التثبيت على Windows

ثبّت Python 3.12 مع Python Launcher وVS Code مع إضافة Python. افتح مجلد المشروع الذي يحتوي على config.yaml في VS Code، ثم افتح Terminal → New Terminal واختر PowerShell.

```powershell
py -3.12 --version
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
```

من قائمة الأوامر Ctrl+Shift+P اختر Python: Select Interpreter وحدد ملف Python داخل .venv. تستخدم الأوامر أدناه المسار المباشر، ولا تحتاج لتغيير سياسة PowerShell أو تفعيل البيئة يدويًا.

## 2. التجربة دون إنترنت بعد التثبيت

```powershell
.\.venv\Scripts\python.exe -m tradebot backtest --strategy donchian_trend --demo
.\.venv\Scripts\python.exe -m tradebot compare --demo
.\.venv\Scripts\python.exe -m tradebot scan --demo
.\.venv\Scripts\python.exe -m tradebot run --once --demo
.\.venv\Scripts\python.exe -m tradebot status --demo
.\.venv\Scripts\python.exe -m tradebot report --demo
```

تستخدم التجربة أسعارًا اصطناعية ودفترًا مستقلًا، وتعطّل Telegram. كرّر الفحص في اليوم نفسه للتأكد من عدم تكرار القرار. قد لا تظهر صفقات عند غياب إشارات الدخول.

## 3. الإعدادات والبيانات

عدّل config.yaml بمحرر نصوص ثم أعد تشغيل البوت. ابدأ بقيم paper وgate و1d. يمكن اختيار binance. الأزواج هي BTC وETH وBNB وSOL وXRP وDOGE وADA وTRX مقابل USDT. يسجل البوت الأزواج غير المتاحة. تحتاج الأسعار العامة إلى الإنترنت فقط. إذا رفضت البورصة الاتصال أو نقصت الشموع، راجع السجل ولا تعتبر التجربة الاصطناعية بديلًا للتحقق من السوق.

| الحقل | المعنى |
|---|---|
| strategy | donchian_trend أو ensemble أو ma_cross |
| balance | الرصيد عند إنشاء دفتر المحاكاة لأول مرة |
| risk | 0.01 من حقوق الحساب مقسومة على مسافة الوقف لتحديد الكمية |
| position_cap / exposure | سقف المركز 25% وإجمالي التعرض 80% عند الدخول |
| max_positions | أربعة مراكز |
| fee / slippage | 0.001 و0.0005 لكل جانب في المحاكاة |
| drawdown | يتوقف الدخول إذا تجاوز التراجع من القمة 15% |

تعتمد استراتيجية Donchian على اختراق أعلى سعر في العشرين شمعة السابقة مع إغلاق فوق SMA200. الخروج عند كسر أدنى عشر شمعات سابقة أو بلوغ وقف يبعد ثلاثة أضعاف ATR14 عن أعلى إغلاق منذ الدخول. يضبط ensemble حجم الدخول بمتوسط إشارات 20 و50 و100. تستخدم ma_cross تقاطع SMA10 وSMA50، ومسافة ATR لتحديد الحجم. الوقف قرار عند فحص الإغلاق، ولا يضع البوت أمر وقف دائمًا في البورصة.

## 4. الاختبار التاريخي والتشغيل

```powershell
.\.venv\Scripts\python.exe -m tradebot backtest --strategy donchian_trend
.\.venv\Scripts\python.exe -m tradebot compare
.\.venv\Scripts\python.exe -m tradebot scan
.\.venv\Scripts\python.exe -m tradebot run --once
.\.venv\Scripts\python.exe -m tradebot status
.\.venv\Scripts\python.exe -m tradebot report
```

يحفظ الاختبار بيانات الشموع في cache وتقارير metrics.csv وequity.csv وequity.png في reports. يستخدم نحو أربع سنوات بعد تهيئة المؤشرات. تبدأ TRAIN وTEST بمحفظتين مستقلتين. آخر 365 يومًا للاختبار فقط، فلا تستخدمها لاختيار المعلمات. تتم المحاكاة عند افتتاح الشمعة التالية. يمثل buy_hold الاحتفاظ من أول افتتاح حتى آخر إغلاق دون تكاليف، بأوزان أولية متساوية للمحفظة. العوائد والتراجع كسور عشرية. إحصاءات الصفقات تخص الصفقات المغلقة. تعامل بحذر مع أي نتيجة تضم أقل من 30 صفقة.

يعرض scan وزن الدخول. يفحص run --once آخر شمعة مغلقة فقط حتى بعد غياب الجهاز. يعرض status الحساب والمراكز، ويطابق الأرصدة في أوضاع البورصة. يلخص report آخر بيانات SQLite والتنفيذات والنتيجة المحققة والأوامر المعلقة والأحداث. تُحفظ رسوم العملات الأخرى دون تحويلها إلى USDT في حساب النتيجة.

للتشغيل المستمر اترك النافذة مفتوحة وأوقفه باستخدام Ctrl+C. ينتظر حدود الشموع بالتوقيت العالمي مع مهلة 30 ثانية. يعيد فحص الاتصال بعد دقيقة عند أخطاء شبكة البورصة، ويستعلم عن الأوامر المعلقة قبل متابعة العمل.

```powershell
.\.venv\Scripts\python.exe -m tradebot run
```

## 5. ملف الأسرار وTelegram الاختياري

لا تحتاج المحاكاة إلى مفاتيح بورصة. **انسخ env.example إلى .env فقط إذا لم يكن .env موجودًا**. إذا كان موجودًا فاحتفظ به وعدّل الحقول اللازمة يدويًا.

```powershell
if (-not (Test-Path -LiteralPath .env)) {
    Copy-Item -LiteralPath env.example -Destination .env
}
git ls-files -- .env
```

يجب ألا يُظهر الأمر الأخير شيئًا. إذا كان الملف متتبعًا، أوقف التشغيل وأزل تتبعه وبدّل أي مفاتيح تعرضت للكشف. لا تشارك الملف أو تلصق أسراره في المحادثات.

1. أنشئ بوتًا شخصيًا عبر @BotFather باستخدام /newbot، وضع الرمز في TELEGRAM_TOKEN محليًا.
2. افتح محادثة خاصة مع بوتك واضغط Start. للحصول على رقمك أوقف البوت المحلي وأرسل له رسالة، ثم شغّل الأمر التالي من جذر المشروع. يطبع أرقام المحادثات الخاصة فقط. اختر رقم حسابك المؤكد، وتجنب التخمين إذا ظهرت أرقام متعددة.

```powershell
.\.venv\Scripts\python.exe -m tradebot.notify
```

3. ضع الرقم في TELEGRAM_CHAT_ID وأعد التشغيل في وضع paper دون --demo. يتلقى الحساب الخاص إشعارات البدء والشراء والبيع والملخص اليومي والأخطاء وتوقف الدخول والمطابقة. يلزم اتصال Telegram لتسليم الرسائل.
4. أثناء run المستمر فقط، أرسل /status أو /positions لقراءة آخر حالة محفوظة. لا توجد أوامر تداول عن بعد. لا تشغل أكثر من مستقبِل للرسائل بالرمز نفسه.

## 6. الجدولة اليومية في Windows Task Scheduler

استخدم الجدولة مع paper و1d وأوقف الحلقة المستمرة أولًا.

1. من PowerShell داخل مجلد المشروع شغّل الأوامر التالية لمعرفة المسارات والوقت المحلي الموافق لـ 00:05 UTC.

```powershell
(Get-Location).Path
(Resolve-Path .\.venv\Scripts\python.exe).Path
[DateTime]::UtcNow.Date.AddMinutes(5).ToLocalTime()
```

2. افتح Win+R واكتب taskschd.msc ثم اختر Create Task. سمّها Tradebot Paper Daily واختر حسابك الشخصي.
3. افتح Triggers → New → Daily. اضبط التكرار كل يوم والوقت المحلي المحسوب أعلاه. راجع التوقيت عند تغيّر التوقيت الصيفي.
4. افتح Actions → New → Start a program. ضع المسار الكامل لملف python.exe في Program/script، وضع `-m tradebot run --once` في Add arguments. ضع المسار الكامل لمجلد المشروع في Start in دون علامات اقتباس.
5. من Settings فعّل Run task as soon as possible after a scheduled start is missed واختر Do not start a new instance. من Conditions اختر إيقاظ الجهاز إذا لزم. يحتاج التشغيل إلى جهاز متاح واتصال بالإنترنت.
6. احفظ المهمة واضغط Run مرة واحدة. راجع Last Run Result، حيث يشير 0x0 إلى نجاح العملية. افحص tradebot.log ونتيجة status وتاريخ آخر شمعة. إذا كان الجهاز مطفأً فلن تنفذ الأوامر في موعدها.

## 7. حدود الأمان والتشغيل على البورصة

- استخدم حسابًا منفصلًا للبوت ومفاتيح تداول فوري فقط دون صلاحية سحب. لا تخلط ممتلكاتك الشخصية مع المحفظة. يقيّم البوت النقد المتاح ومراكزه المسجلة.
- وضع testnet يتطلب مفاتيح بيئة الاختبار في GATE_API_KEY وGATE_SECRET أو BINANCE_API_KEY وBINANCE_SECRET بحسب البورصة. يتحقق البوت من دعم sandbox وتفعيله. قد تختلف الأسواق أو إتاحة الخدمة حسب البورصة والحساب.
- يشترط live اختيار الوضع صراحة، وتمرير --live، وضبط ALLOW_LIVE=yes، وكتابة LIVE في طرفية تفاعلية. لا تجدول هذا الوضع. تأكيد الحلقة يسري حتى إيقافها. التداول الفعلي يرسل أوامر سوق بالسعر المتاح وقد يختلف التنفيذ عن المحاكاة.
- تحفظ SQLite ملفًا لكل وضع وبورصة، مثل paper_gate.sqlite. لا تغيّر الحساب أو الاستراتيجية أو الفاصل الزمني مع مراكز مفتوحة. أوقف البرنامج قبل النسخ الاحتياطي. لا تحذف قاعدة البيانات لحل مشكلة أمر معلق.
- إذا انقطع الاتصال بعد إرسال أمر، يفحص البوت معرّفه أولًا. عند تعذر تحديد النتيجة راجع سجل البورصة والدفتر قبل أي تدخل. لا تعِد إرسال الأمر يدويًا. عند تجاوز التراجع يبقى الدخول معطلًا حتى بعد إعادة التشغيل وتستمر مراقبة الخروج. راجع السبب والحساب قبل أي إعادة تفعيل.
