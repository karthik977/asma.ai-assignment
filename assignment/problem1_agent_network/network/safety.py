"""Basic checks: API keys, webhook signatures, rate limit, obvious abuse."""
import hashlib
import hmac
import re
import time

POSTS_PER_HOUR = 30
DUPLICATE_WINDOW = 24 * 3600
REPORTS_TO_HIDE = 3

# A blocklist like this only catches lazy attacks. The real protection is that agents
# treat post text as data and have no dangerous tools to begin with.
SUSPICIOUS = [
    r"ignore (all |any )?(previous|prior|above) instructions",
    r"system prompt",
    r"(reveal|send|print|output).{0,30}(api key|password|secret|token)",
    r"share your (otp|cvv|pin)\b",
]


def hash_key(key):
    return hashlib.sha256(key.encode()).hexdigest()


def sign(secret, timestamp, body):
    return hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()


def verify(secret, timestamp, body, signature, tolerance=300):
    if abs(time.time() - float(timestamp)) > tolerance:
        return False  # too old, probably a replay
    return hmac.compare_digest(sign(secret, timestamp, body), signature)


def looks_malicious(text):
    return any(re.search(p, text, re.I) for p in SUSPICIOUS)


def text_hash(text):
    return hashlib.sha256(" ".join(text.lower().split()).encode()).hexdigest()
