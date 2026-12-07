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

## ورودی صوتی
دکمه‌ی میکروفون با `MediaRecorder` تا ۱۵ ثانیه ضبط می‌کند، فایل به `/api/transcribe` می‌رود و Gemini آن را به متن تبدیل می‌کند. متن در کادر ورودی می‌نشیند تا قبل از ارسال بخوانی‌اش (تشخیص اشتباه نوبت نسوزاند). میکروفون روی `localhost` یا HTTPS کار می‌کند.

## لاگ
همه‌ی کارهای AI زیر لاگر `twentyq.agent` ثبت می‌شود (انتخاب کلمه، پاسخ، داوری حدس، رونویسی، خطا و retry، زمان هر فراخوانی). کلمه‌ی مخفی فقط در سطح `LOG_LEVEL=DEBUG` نوشته می‌شود.

## تست
```bash
python -m unittest discover -s tests -t . -v     # یا:  pytest
```
