import hmac
import json

from django.conf import settings


def generate_signature(data):
    """Generate HMAC-SHA256 signature for the given data."""
    payload = json.dumps(data, sort_keys=True).encode("utf-8")
    secret_key = getattr(settings, "PAYMENT_GATEWAY_SECRET", "test-secret-key")
    return hmac.new(secret_key.encode("utf-8"), payload, "sha256").hexdigest()
