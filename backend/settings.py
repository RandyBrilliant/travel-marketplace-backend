import mimetypes
import os
from datetime import timedelta
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from django.core.management.utils import get_random_secret_key

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent


def get_env_list(key: str) -> list[str]:
    """
    Return a list for comma-separated env vars while gracefully handling blanks.
    """
    value = os.environ.get(key, "")
    return [item.strip() for item in value.split(",") if item.strip()]


def get_env_bool(key: str, default: bool = False) -> bool:
    return os.environ.get(key, str(int(default))).lower() in ("1", "true", "yes", "on")


# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = os.environ.get("SECRET_KEY", get_random_secret_key())

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = get_env_bool("DEBUG", False)

ALLOWED_HOSTS = get_env_list("ALLOWED_HOSTS") or ["localhost", "127.0.0.1"]
CSRF_TRUSTED_ORIGINS = get_env_list("CSRF_TRUSTED_ORIGINS")


# Application definition

INSTALLED_APPS = [
    "corsheaders",
    'django.contrib.admin',  # Django admin interface
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',  # Required for collectstatic
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "django_filters",
    "drf_spectacular",  # API documentation
    "anymail",  # Email service provider backends

    "account.apps.AccountConfig",
    "travel.apps.TravelConfig",
    "itinerary.apps.ItineraryConfig",
    "agent.apps.AgentConfig",
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    "corsheaders.middleware.CorsMiddleware",  # MUST be before CommonMiddleware
    'django.middleware.common.CommonMiddleware',
    'django.middleware.gzip.GZipMiddleware',  # Response compression
    'backend.middleware.ResponseTimeMiddleware',  # Add response time header
    'backend.middleware.APILoggingMiddleware',  # Log API requests
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'backend.middleware.CacheControlMiddleware',  # Add cache headers
]

if not DEBUG:
    SECURE_BROWSER_XSS_FILTER = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = 'DENY'
    SECURE_HSTS_SECONDS = 31536000  # 1 year
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    
    # Trust proxy headers from nginx (required when behind reverse proxy)
    # This tells Django to trust X-Forwarded-Proto header from nginx
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    
    # SSL redirect - DISABLED because nginx already handles HTTP->HTTPS redirect
    # Setting this to True causes redirect loops when behind nginx
    SECURE_SSL_REDIRECT = get_env_bool("SECURE_SSL_REDIRECT", False)
    SESSION_COOKIE_SECURE = get_env_bool("SESSION_COOKIE_SECURE", False)
    CSRF_COOKIE_SECURE = get_env_bool("CSRF_COOKIE_SECURE", False)
else:
    # Development settings
    SECURE_BROWSER_XSS_FILTER = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = 'DENY'

ROOT_URLCONF = 'backend.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'backend.wsgi.application'


# Database
# https://docs.djangoproject.com/en/5.2/ref/settings/#databases

DATABASE_URL = os.environ.get("DATABASE_URL")

if DATABASE_URL:
    DATABASES = {
        "default": dj_database_url.parse(
            DATABASE_URL,
            conn_max_age=int(os.environ.get("DB_CONN_MAX_AGE", "60")),
            conn_health_checks=True,
        )
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": os.environ.get("SQL_ENGINE", "django.db.backends.sqlite3"),
            "NAME": os.environ.get("SQL_DATABASE", BASE_DIR / "db.sqlite3"),
            "USER": os.environ.get("SQL_USER", "postgres"),
            "PASSWORD": os.environ.get("SQL_PASSWORD", "password"),
            "HOST": os.environ.get("SQL_HOST", "localhost"),
            "PORT": os.environ.get("SQL_PORT", "5432"),
        }
    }


# Password validation
# https://docs.djangoproject.com/en/5.2/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
# https://docs.djangoproject.com/en/5.2/topics/i18n/

LANGUAGE_CODE = 'en-us'

# Business runs on WIB. Timestamps are still stored in UTC (USE_TZ=True); this
# controls what "today", day-grouped reports and Celery crontab times mean.
TIME_ZONE = 'Asia/Jakarta'

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/5.2/howto/static-files/
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# Media files (User uploaded files)
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

# Python 3.12 does not know these types, so the files would be stored and served
# as a generic download instead of an image or document.
_OFFICE = "application/vnd.openxmlformats-officedocument"
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type(f"{_OFFICE}.wordprocessingml.document", ".docx")
mimetypes.add_type(f"{_OFFICE}.spreadsheetml.sheet", ".xlsx")
mimetypes.add_type(f"{_OFFICE}.presentationml.presentation", ".pptx")

# "local" keeps uploads in MEDIA_ROOT; "spaces" uses DigitalOcean Spaces.
# See backend/storage.py and deploy/SPACES_MIGRATION.md.
MEDIA_STORAGE = os.environ.get("MEDIA_STORAGE", "local").strip().lower()
SPACES = {
    "bucket": os.environ.get("SPACES_BUCKET", "").strip(),
    "region": os.environ.get("SPACES_REGION", "").strip(),
    "access_key": os.environ.get("SPACES_ACCESS_KEY", "").strip(),
    "secret_key": os.environ.get("SPACES_SECRET_KEY", "").strip(),
    # Optional CDN host for public files, e.g. my-space.sgp1.cdn.digitaloceanspaces.com
    "public_domain": os.environ.get("SPACES_PUBLIC_DOMAIN", "").strip(),
}
# How long a link to a passport or payment proof works.
PRIVATE_MEDIA_URL_SECONDS = int(os.environ.get("PRIVATE_MEDIA_URL_SECONDS", "3600"))

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "private": {"BACKEND": "backend.storage.SignedFileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
if MEDIA_STORAGE == "spaces":
    from backend.spaces import spaces_storages

    STORAGES.update(spaces_storages(**SPACES, link_seconds=PRIVATE_MEDIA_URL_SECONDS))
elif MEDIA_STORAGE != "local":
    raise ImproperlyConfigured('MEDIA_STORAGE must be "local" or "spaces".')

# Default primary key field type
# https://docs.djangoproject.com/en/5.2/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


# DRF / Auth
CORS_ALLOWED_ORIGINS = get_env_list("CORS_ALLOWED_ORIGINS")
# Add localhost:3000 as default for development if not specified
if DEBUG and not CORS_ALLOWED_ORIGINS:
    CORS_ALLOWED_ORIGINS = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]
CORS_ALLOW_CREDENTIALS = True
# Allow cache-control, pragma and other common headers
CORS_ALLOW_HEADERS = [
    'accept',
    'accept-encoding',
    'authorization',
    'content-type',
    'dnt',
    'idempotency-key',  # Safe retries, see backend/idempotency.py
    'origin',
    'user-agent',
    'x-csrftoken',
    'x-requested-with',
    'cache-control',  # Allow cache-control header for cache management
    'pragma',  # Allow pragma header (used by browsers for cache control)
]

# Throttling: no global throttle; auth and public form endpoints opt in via
# throttle_scope (per client IP, or per user when logged in). Rates can be
# overridden with THROTTLE_<SCOPE>_RATE env vars, e.g. THROTTLE_AUTH_LOGIN_RATE=20/min.
# Counters live in the default cache (Redis).
REST_FRAMEWORK_THROTTLE_CLASSES = []
_DEFAULT_THROTTLE_RATES = {
    'auth_login': '10/min',          # per IP
    'auth_login_email': '20/hour',   # per target account
    'auth_refresh': '60/min',        # per IP
    'auth_register': '10/hour',      # per IP
    'auth_password_reset': '5/hour', # reset-request emails, per IP
    'auth_token_check': '30/hour',   # verify-email / reset-confirm, per IP
    'auth_change_password': '10/hour',
    'email_send': '5/hour',          # resend verification email, per user
    'contact': '10/hour',            # contact form, per IP
}
REST_FRAMEWORK_THROTTLE_RATES = {
    scope: os.environ.get(f'THROTTLE_{scope.upper()}_RATE', rate)
    for scope, rate in _DEFAULT_THROTTLE_RATES.items()
}

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "account.authentication.CookieJWTAuthentication",  # Custom cookie-based JWT auth
        "rest_framework_simplejwt.authentication.JWTAuthentication",  # Fallback for backward compatibility
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticatedOrReadOnly",
    ),
    "DEFAULT_FILTER_BACKENDS": (
        "django_filters.rest_framework.DjangoFilterBackend",
    ),
    'DEFAULT_THROTTLE_CLASSES': REST_FRAMEWORK_THROTTLE_CLASSES,
    'DEFAULT_THROTTLE_RATES': REST_FRAMEWORK_THROTTLE_RATES,
    # Requests arrive through nginx, which appends the real client IP to
    # X-Forwarded-For. Without this every client would share nginx's IP in
    # the throttle. Set to 2 if another proxy/CDN sits in front of nginx.
    'NUM_PROXIES': int(os.environ.get('TRUSTED_PROXY_COUNT', '1')),
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 20,
    'PAGE_SIZE_QUERY_PARAM': 'page_size',
    'MAX_PAGE_SIZE': 100,
    'EXCEPTION_HANDLER': 'backend.exceptions.custom_exception_handler',
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
    'DEFAULT_VERSIONING_CLASS': 'rest_framework.versioning.URLPathVersioning',
}

ACCESS_TOKEN_MINUTES = int(os.environ.get("ACCESS_TOKEN_LIFETIME_MINUTES", "5"))
REFRESH_TOKEN_DAYS = int(os.environ.get("REFRESH_TOKEN_LIFETIME_DAYS", "7"))

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=ACCESS_TOKEN_MINUTES),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=REFRESH_TOKEN_DAYS),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "AUTH_COOKIE": "access_token",  # Name of the access token cookie
    "AUTH_COOKIE_REFRESH": "refresh_token",  # Name of the refresh token cookie
    "AUTH_COOKIE_SECURE": not DEBUG,  # Set to True in production
    "AUTH_COOKIE_HTTP_ONLY": True,  # HttpOnly flag
    # SameSite cookie policy:
    # - "Lax" (default): Cookies sent for top-level navigation and same-site requests
    # - "Strict": Cookies only sent for same-site requests
    # - "None": Cookies sent for all requests (requires Secure=True in production)
    # For development with different ports (frontend:3000, backend:8000), use "None"
    # In production on same domain, "Lax" is more secure
    "AUTH_COOKIE_SAMESITE": "None" if DEBUG else "Lax",
}

AUTH_USER_MODEL = "account.CustomUser"

# CSRF Settings for cookie-based authentication
CSRF_COOKIE_HTTPONLY = False  # Must be False so frontend can read CSRF token if needed
CSRF_COOKIE_SAMESITE = 'Lax'  # Match AUTH_COOKIE_SAMESITE - use 'None' for cross-domain
CSRF_COOKIE_SECURE = not DEBUG  # Use secure cookies in production
CSRF_TRUSTED_ORIGINS = get_env_list("CSRF_TRUSTED_ORIGINS")

# Session Settings
SESSION_COOKIE_SAMESITE = 'Lax'
SESSION_COOKIE_SECURE = not DEBUG

# Email configuration (Resend)
from backend.email import CONSOLE_PROVIDER, build_email_settings, default_from_email_for_provider

_email_settings = build_email_settings()
EMAIL_BACKEND = _email_settings["EMAIL_BACKEND"]
EMAIL_PROVIDER = _email_settings["EMAIL_PROVIDER"]
RESEND_API_KEY = _email_settings.get("RESEND_API_KEY", "")
RESEND_SENDING_DOMAIN = _email_settings.get("RESEND_SENDING_DOMAIN", "")
ANYMAIL = _email_settings.get("ANYMAIL", {})
EMAIL_TIMEOUT = _email_settings.get("EMAIL_TIMEOUT", 30)

DEFAULT_FROM_EMAIL = _email_settings.get("DEFAULT_FROM_EMAIL") or os.environ.get(
    "DEFAULT_FROM_EMAIL",
    default_from_email_for_provider(
        EMAIL_PROVIDER if EMAIL_PROVIDER != CONSOLE_PROVIDER else "resend"
    ),
)
FRONTEND_URL = os.environ.get('FRONTEND_URL', 'http://localhost:3000')
SUPPORT_EMAIL = os.environ.get('SUPPORT_EMAIL', 'dcgoholiday@gmail.com')
SUPPORT_PHONE = os.environ.get('SUPPORT_PHONE', '+62811650123')
EMAIL_LOGO_URL = os.environ.get(
    'EMAIL_LOGO_URL',
    f"{FRONTEND_URL.rstrip('/')}/icon-192.png",
)

# Required second factor for the Hermes agent API (/api/v1/agent/): staff JWT
# requests must also send a matching X-Agent-Key. If unset, the agent API is
# disabled unless DEBUG is on.
HERMES_AGENT_API_KEY = os.environ.get("HERMES_AGENT_API_KEY", "").strip()

# Celery Configuration
CELERY_BROKER_URL = os.environ.get('CELERY_BROKER_URL', 'redis://localhost:6379/0')
CELERY_RESULT_BACKEND = os.environ.get('CELERY_RESULT_BACKEND', 'redis://localhost:6379/0')
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_TIME_LIMIT = 30 * 60  # 30 minutes
CELERY_TASK_SOFT_TIME_LIMIT = 60  # 1 minute
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
# Fix deprecation warning: explicitly enable broker connection retry on startup
# This will be required in Celery 6.0+
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True

# Celery Beat Schedule for periodic tasks
from celery.schedules import crontab

CELERY_BEAT_SCHEDULE = {
    'expire-old-itinerary-transactions': {
        'task': 'itinerary.tasks.expire_old_itinerary_transactions',
        'schedule': crontab(hour=0, minute=0),  # Run daily at midnight
    },
    'send-itinerary-expiring-soon-emails': {
        'task': 'itinerary.tasks.send_itinerary_expiring_soon_emails',
        'schedule': crontab(hour=8, minute=0),  # Run daily at 8 AM
    },
    'expire-unpaid-bookings': {
        'task': 'travel.tasks.expire_unpaid_bookings',
        'schedule': crontab(minute=15),  # Hourly
    },
}

# PENDING tour bookings with no payment proof uploaded within this many hours
# are cancelled and their seats released. 0 disables the expiry.
BOOKING_PAYMENT_HOLD_HOURS = int(os.environ.get('BOOKING_PAYMENT_HOLD_HOURS', '48'))

# API Documentation (drf-spectacular)
SPECTACULAR_SETTINGS = {
    'TITLE': 'DCNetwork API',
    'DESCRIPTION': 'API documentation for DCNetwork - A platform connecting suppliers, resellers, and customers for tour bookings.',
    'VERSION': '1.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
    'COMPONENT_SPLIT_REQUEST': True,
    'SCHEMA_PATH_PREFIX': '/api/v1',
}

# Caching Configuration (django-redis)
CACHES = {
    'default': {
        'BACKEND': 'django_redis.cache.RedisCache',
        'LOCATION': os.environ.get('REDIS_URL', os.environ.get('CELERY_BROKER_URL', 'redis://127.0.0.1:6379/1')),
        'OPTIONS': {
            'CLIENT_CLASS': 'django_redis.client.DefaultClient',
            'SOCKET_CONNECT_TIMEOUT': 5,
            'SOCKET_TIMEOUT': 5,
            'COMPRESSOR': 'django_redis.compressors.zlib.ZlibCompressor',
            'IGNORE_EXCEPTIONS': True,  # Don't fail if Redis is down
        },
        'KEY_PREFIX': 'travel_marketplace',
        'TIMEOUT': 300,  # 5 minutes default
    }
}

# Use cache for sessions (optional but recommended)
SESSION_ENGINE = 'django.contrib.sessions.backends.cache'
SESSION_CACHE_ALIAS = 'default'

# Logging Configuration
# In Docker, api + celery share ./logs; RotatingFileHandler causes PermissionError on rotate.
# Production: set LOG_FILE_ENABLED=false and use `docker compose logs` (stdout).
LOGS_DIR = BASE_DIR / 'logs'
LOG_FILE_ENABLED = get_env_bool("LOG_FILE_ENABLED", default=True)
if LOG_FILE_ENABLED:
    LOGS_DIR.mkdir(exist_ok=True)

_log_handlers = ["console"]
if LOG_FILE_ENABLED:
    _log_handlers.append("file")

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '{levelname} {asctime} {module} {process:d} {thread:d} {message}',
            'style': '{',
        },
        'simple': {
            'format': '{levelname} {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'level': 'DEBUG' if DEBUG else 'INFO',
            'class': 'logging.StreamHandler',
            'formatter': 'verbose',
        },
        **(
            {
                'file': {
                    'level': 'INFO',
                    'class': 'logging.handlers.RotatingFileHandler',
                    'filename': LOGS_DIR / 'django.log',
                    'maxBytes': 1024 * 1024 * 10,  # 10 MB
                    'backupCount': 10,
                    'formatter': 'verbose',
                },
            }
            if LOG_FILE_ENABLED
            else {}
        ),
    },
    'root': {
        'handlers': _log_handlers,
        'level': 'INFO',
    },
    'loggers': {
        'django': {
            'handlers': _log_handlers,
            'level': 'INFO',
            'propagate': False,
        },
        'account': {
            'handlers': _log_handlers,
            'level': 'DEBUG' if DEBUG else 'INFO',
        },
        'travel': {
            'handlers': _log_handlers,
            'level': 'DEBUG' if DEBUG else 'INFO',
        },
    },
}