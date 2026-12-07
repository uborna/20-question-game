# بیست سؤال (20 Questions)

بازی وب با Flask + SQLite و Gemini. هوش مصنوعی یک کلمه انتخاب می‌کند، بازیکن با حداکثر ۲۰ سؤال بله/خیر (متنی یا صوتی) آن را حدس می‌زند.

## اجرا
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # GEMINI_API_KEY را در .env بگذار
python main.py              # http://127.0.0.1:5000
```

## ساختار
| فایل | کار |
|---|---|
| `main.py` | اپ Flask، مسیرهای API، تنظیم لاگ (`logs/app.log`) |
| `engine.py` | قوانین بازی + SQLite (کلمه‌ی مخفی تا پایان بازی به کلاینت نمی‌رسد) |
| `agent.py` | تمام ارتباط با Gemini (Interactions API، خروجی JSON ساختاریافته) |
| `templates/`, `static/` | رابط کاربری فارسی/انگلیسی (RTL/LTR) |
| `tests/` | تست‌ها (بدون شبکه و بدون کلید API) |

## قوانین
- ۲۰ نوبت: هر سؤال بله/خیر یک نوبت می‌برد و هر حدس اشتباه هم یک نوبت.
- پیام‌هایی که سؤال بله/خیر نیستند (یا می‌خواهند کلمه را لو بدهند) رایگان‌اند. سؤال تکراری هم رایگان است.
- وقتی نوبت‌ها تمام شود، یک حدس نهایی داری.

## API
`POST /api/games` · `GET /api/games/<id>` · `POST /api/games/<id>/ask` · `POST /api/games/<id>/guess` · `POST /api/games/<id>/give-up` · `POST /api/transcribe` (فایل صوتی → متن) · `GET /api/stats` · `GET /api/health`

## محدودیت زمانی درخواست AI
هر درخواست Gemini حداکثر ۱۵ ثانیه منتظر می‌ماند؛ برای تغییر آن مقدار `GEMINI_TIMEOUT_MS` را در فایل `.env` بر حسب میلی‌ثانیه تنظیم کن. تلاش‌های تکراری برنامه همچنان فعال‌اند، اما retry داخلی SDK غیرفعال است تا هر درخواست محدود بماند.

## میزبانی در GitHub Pages
GitHub Pages فقط فایل‌های استاتیک را اجرا می‌کند؛ بنابراین رابط بازی روی Pages و API Flask روی Render میزبانی می‌شود. کلید Gemini فقط در تنظیمات سرور Render قرار می‌گیرد و هرگز به سایت عمومی فرستاده نمی‌شود.

1. مخزن را در Render به‌عنوان Blueprint متصل کن و برای `GEMINI_API_KEY` مقدار کلید Gemini را وارد کن. فایل `render.yaml` سرویس API را می‌سازد؛ بعد از deploy، آدرس سرویس مثل `https://20-question-game-api.onrender.com` را بردار.
2. در GitHub، به **Settings → Secrets and variables → Actions → Variables** برو و متغیر `GAME_API_BASE_URL` را با آدرس HTTPS سرویس Render بساز.
3. در **Settings → Pages**، روش انتشار را روی **GitHub Actions** بگذار. سپس workflow با push به شاخه‌ی `main` سایت را build و منتشر می‌کند.
4. آدرس سایت معمولاً `https://uborna.github.io/20-question-game/` است. اگر دامنه‌ی Pages یا دامنه‌ی API را عوض کردی، مقدار `CORS_ORIGINS` در تنظیمات Render را به origin دقیق سایتت تغییر بده (فقط scheme و host، بدون مسیر).

سرویس Render رایگان ممکن است پس از بی‌کاری متوقف شود و فایل SQLite آن موقتی است؛ پس از راه‌اندازی مجدد، بازی‌های ذخیره‌شده پاک می‌شوند. برای نگهداری دائمی بازی‌ها به فضای ذخیره‌سازی پایدار یا دیتابیس مدیریت‌شده نیاز است.

## ورودی صوتی
دکمه‌ی میکروفون با `MediaRecorder` تا ۱۵ ثانیه ضبط می‌کند، فایل به `/api/transcribe` می‌رود و Gemini آن را به متن تبدیل می‌کند. متن در کادر ورودی می‌نشیند تا قبل از ارسال بخوانی‌اش (تشخیص اشتباه نوبت نسوزاند). میکروفون روی `localhost` یا HTTPS کار می‌کند.

## لاگ
همه‌ی کارهای AI زیر لاگر `twentyq.agent` ثبت می‌شود (انتخاب کلمه، پاسخ، داوری حدس، رونویسی، خطا و retry، زمان هر فراخوانی). کلمه‌ی مخفی فقط در سطح `LOG_LEVEL=DEBUG` نوشته می‌شود.

## تست
```bash
python -m unittest discover -s tests -t . -v     # یا:  pytest
```
