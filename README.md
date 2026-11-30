![SAM Preparation](resources/images/sam_banner.png)

# SAM Preparation

نظام إدارة الحضور والانصراف والتحضير والأجور، بواجهة عربية RTL وهوية كحلية وذهبية. يستخدم البرنامج الأرقام الغربية حصراً: `1234567890`.

## المتطلبات

- Windows 10 أو Windows 11 بنظام 64-bit.
- Python 3.11 أو إصدار متعارِف لبناء المصدر وتشغيله من المصدر.
- المكتبات المحددة في `requirements.txt`.
- لا يحتاج مستخدم النسخة المستقلة إلى Python أو Microsoft Office.
- خط Cairo مضمّن مع ترخيصه؛ لا يعتمد البرنامج على Tahoma أو Arial.

## التشغيل للمرة الأولى

1. ثبّت `installer/Output/SAM-Preparation-Setup.exe`، أو استخرج `installer/Output/SAM-Preparation-Portable.zip` بالكامل.
2. من النسخة المحمولة، شغّل `Launch-Portable.bat` داخل مجلد `SAM Preparation`، أو شغّل `SAM Preparation.exe`.
3. تظهر الافتتاحية، ثم شاشة تسجيل الدخول.
4. عند أول تشغيل، أنشئ حساب مدير النظام بكلمة مرور خاصة بك. لا توجد كلمة مرور ثابتة أو مكشوفة.
5. أكمل اسم المنشأة والعملة والأسعار الافتراضية، ثم ابدأ بإضافة الموظفين وتسجيل التحضير.

لا تنقل ملف `SAM Preparation.exe` وحده؛ يجب أن يبقى مجلد `_internal` والموارد بجواره.

## التشغيل من المصدر

من مجلد المشروع في Command Prompt:

```bat
cd /d "%USERPROFILE%\Desktop\SAM Preparation"
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
set "PYTHONPATH=%CD%\sam_core;%PYTHONPATH%"
.venv\Scripts\python.exe main.py
```

على بيئة المشروع الحالية:

```bat
set "PYTHONPATH=C:\Users\Elite\Desktop\SAM Preparation\sam_core;%PYTHONPATH%"
"C:\Users\Elite\Desktop\SAM Preparation\.venv\Scripts\python.exe" "C:\Users\Elite\Desktop\SAM Preparation\main.py"
```

## البناء والتغليف

بعد اكتمال الشيفرة ومراجعتها، من جذر المشروع:

```bat
installer\Build-Windows.bat --clean --skip-install
```

أوامر Python المباشرة:

```bat
.venv\Scripts\python.exe build_windows.py --help
.venv\Scripts\python.exe build_windows.py --clean
.venv\Scripts\python.exe build_windows.py --clean --skip-install
```

- `--clean`: يحذف مخرجات البناء والتغليف الخاصة بهذا المشروع فقط، ولا يحذف بيانات المستخدم.
- `--skip-install`: لا يثبّت المكتبات، ويفشل بوضوح إذا كان أحد متطلبات البناء ناقصاً.
- بدون `--skip-install`: يثبّت `requirements.txt` عند نقص الاعتماديات.
- يستدعي البناء PyInstaller عبر `sys.executable -m PyInstaller` وينتج مجلداً واحداً مستقلاً في `dist/SAM Preparation`.
- يضمّن البناء الموارد والخط والصوت والأيقونة وبيانات الإصدار، ثم يتحقق من عدم تضمين قواعد بيانات تشغيل.

المخرجات المتوقعة بعد نجاح البناء:

| المخرج | المسار |
|---|---|
| التطبيق المستقل | `dist/SAM Preparation/SAM Preparation.exe` |
| النسخة المحمولة | `installer/Output/SAM-Preparation-Portable.zip` |
| ملف التثبيت | `installer/Output/SAM-Preparation-Setup.exe` |

- يثبّت الملف برنامجاً لكل المستخدم افتراضياً في `%LOCALAPPDATA%\Programs\SAM Preparation` دون طلب صلاحيات إدارية، مع اختيار إنشاء اختصار سطح المكتب.
- يكتشف سكربت البناء `ISCC.exe` أو `ISCC.com` في PATH ومسارات Inno Setup الشائعة. إذا لم يجده، لا يلفّق ملف تثبيت؛ ينشئ النسخة المحمولة ويعيد رمز خروج `2` مع توضيح المحدودية. ثبّت Inno Setup 6 رسمياً ثم أعد البناء لإنشاء المثبّت.

## الموارد الأصلية

- الشعار: `resources/images/sam_logo.svg` مع renders PNG وأيقونة ICO متعددة المقاسات.
- شاشة الافتتاح: `resources/images/sam_splash.png`.
- المؤثر الصوتي: `resources/audio/splash.wav`، مولّد أصلياً دون عينات محمية.
- الخط: `resources/fonts/Cairo.ttf` من Google Fonts، مع `resources/fonts/OFL.txt`.
- سجل السلامة والمصادر: `resources/asset_manifest.json`.

إعادة توليد الموارد والتحقق منها:

```bat
.venv\Scripts\python.exe resources\generate_assets.py
.venv\Scripts\python.exe resources\generate_assets.py --check
```

## البيانات والنسخ الاحتياطي

في النسخة المستقلة، مجلد بيانات المستخدم الافتراضي هو:

```text
%LOCALAPPDATA%\SAM Preparation
```

قاعدة البيانات والنسخ الاحتياطية ليست داخل مجلد التطبيق أو ملف ZIP. يمكن تخصيص مسار البيانات بمتغير البيئة `SAM_DATA_DIR` قبل التشغيل.

- أنشئ نسخة احتياطية يدوية من صفحة **النسخ الاحتياطي** قبل التحديث أو نقل الجهاز.
- راجع مكان الحفظ ونسخ النسخ التلقائية حسب إعداداتك.
- تحقق من سلامة النسخة قبل الاستعادة.
- ينشئ البرنامج نسخة من قاعدة البيانات الحالية قبل الاستعادة.
- لا تحذف `%LOCALAPPDATA%\SAM Preparation` عند التحديث أو إلغاء التثبيت.
- أغلق البرنامج قبل نسخ مجلد البيانات يدوياً، ولا تستبدل قاعدة بيانات أثناء تشغيل البرنامج.

## التحديث

1. أغلق SAM Preparation.
2. أنشئ نسخة احتياطية وتحقق من إمكانية استعادتها.
3. شغّل مثبّت الإصدار الجديد فوق الإصدار السابق، أو استخرج ZIP الجديد إلى مجلد مستقل.
4. لا تدمج مجلد `_internal` من إصدارات مختلفة.
5. شغّل الإصدار الجديد وتأكد من ظهور البيانات والمستخدمين والصلاحيات.
6. عند الانتقال إلى جهاز آخر، انقل النسخة الاحتياطية ثم استعدها من داخل البرنامج.

المثبّت لا يحذف `%LOCALAPPDATA%\SAM Preparation`، ولا يتضمن ملفات قاعدة البيانات داخل حزمة التثبيت.

## الوثائق

- [دليل المستخدم الكامل](docs/USER_GUIDE.md)
- [تقرير الاختبارات وحالة التحقق](docs/TEST_REPORT.md)
- [ملاحظات الإصدار بالعربية](installer/RELEASE_NOTES.ar.txt)
- [تعليمات النسخة المحمولة بالعربية](installer/PORTABLE_README.ar.txt)

## حالة الإصدار

الإصدار 1.0.0 بُني واختُبر فعلياً: 181 اختباراً ناجحاً، ونسخة Windows مستقلة، وZIP محمول، ومثبّت Inno Setup. تم تثبيت المثبّت وتشغيله وإلغاء تثبيته مع التحقق من بقاء بيانات المستخدم. التفاصيل والقيود في [تقرير الاختبارات](docs/TEST_REPORT.md).
