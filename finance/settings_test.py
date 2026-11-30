"""Test settings - uses SQLite database."""

import os
from pathlib import Path
from datetime import timedelta

# Import from core to get all settings including DRF and JWT
from core.settings.main import *

# Use SQLite for testing
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": Path(__file__).parent / "db_test.sqlite3",
        # Use WAL mode for better concurrency support
        "OPTIONS": {
            "timeout": 30,
            "isolation_level": None,
        },
    }
}

# Override DRF settings for testing
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_VERSIONING_CLASS": "rest_framework.versioning.NamespaceVersioning",
    "DEFAULT_PARSER_CLASSES": [
        "rest_framework.parsers.JSONParser",
    ],
    # Formattings
    "TIME_FORMAT": "%H:%M",
    "PAGE_SIZE": 20,
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(days=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=60),
    "ROTATE_REFRESH_TOKENS": True,
    "UPDATE_LAST_LOGIN": True,
}

# Disable migration execution during tests
SECRET_KEY = "test-secret-key"
USE_TZ = True

# SQLite WAL mode for better concurrency
ENABLE_WAL_MODE = True
