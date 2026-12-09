import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DEBUG = os.getenv("DEBUG", "1") == "1"
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "dev-only-insecure-key")
ALLOWED_HOSTS = [h for h in os.getenv("ALLOWED_HOSTS", "*").split(",") if h]

if not DEBUG and SECRET_KEY == "dev-only-insecure-key":
    # 生产环境必须在 .env 里设置随机 DJANGO_SECRET_KEY
    from django.core.exceptions import ImproperlyConfigured

    raise ImproperlyConfigured("DEBUG=0 时必须设置 DJANGO_SECRET_KEY。")

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.staticfiles",
    "core",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "core.auth.OsuUserMiddleware",
]

ROOT_URLCONF = "chart.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
            ],
        },
    }
]

WSGI_APPLICATION = "chart.wsgi.application"

_db_engine = os.getenv("DB_ENGINE", "sqlite")

if _db_engine == "postgresql":
    # 生产推荐 PostgreSQL：并发写入、行级锁（交易/货币结算）远稳于 SQLite
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.getenv("DB_NAME", "osuchart"),
            "USER": os.getenv("DB_USER", "postgres"),
            "PASSWORD": os.getenv("DB_PASSWORD", ""),
            "HOST": os.getenv("DB_HOST", "127.0.0.1"),
            "PORT": os.getenv("DB_PORT", "5432"),
            "CONN_MAX_AGE": 60,
        }
    }
else:
    # 本地零安装开发默认 SQLite
    # timeout=30：多进程写（如分片爬取）时等待锁而不是立刻报 database is locked
    _db_path = Path(os.getenv("DATABASE_PATH", str(BASE_DIR / "data" / "db.sqlite3")))
    _db_path.parent.mkdir(parents=True, exist_ok=True)
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": str(_db_path),
            "OPTIONS": {"timeout": 30},
        }
    }

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
# collectstatic 收集目录（生产环境由 nginx 直接托管）
STATIC_ROOT = Path(os.getenv("STATIC_ROOT", str(BASE_DIR / "data" / "staticfiles")))

LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "Asia/Shanghai"
USE_TZ = False

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_AGE = 30 * 24 * 60 * 60

APP_URL = os.getenv("APP_URL", "http://localhost:8000").rstrip("/")

# 生产（DEBUG=0）走 HTTPS：cookie 仅经加密连接传输，HTTP 跳转 HTTPS，开短期 HSTS
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 3600

# 反向代理（nginx）后以 APP_URL 为可信来源；X-Forwarded-Proto 判定 HTTPS
CSRF_TRUSTED_ORIGINS = list(
    dict.fromkeys(
        ([APP_URL] if APP_URL.startswith("https://") else [])
        + [o for o in os.getenv("CSRF_TRUSTED_ORIGINS", "").split(",") if o]
    )
)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

OSU_CLIENT_ID = os.getenv("OSU_CLIENT_ID", "")
OSU_CLIENT_SECRET = os.getenv("OSU_CLIENT_SECRET", "")
OSU_REDIRECT_URI = f"{APP_URL}/auth/osu/callback/"
DEV_LOGIN = os.getenv("DEV_LOGIN", "0") == "1"
