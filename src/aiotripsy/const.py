"""Constants for aiotripsy."""

from __future__ import annotations

API_URL = "https://api.tripsy.app"
OAUTH_URL = "https://my.tripsy.app"
OAUTH_AUTHORIZE_URL = f"{OAUTH_URL}/o/authorize/"
OAUTH_TOKEN_URL = f"{OAUTH_URL}/o/token/"
OAUTH_REGISTER_URL = f"{OAUTH_URL}/o/register/"

DEFAULT_TIMEOUT = 30.0
# Storage uploads carry whole files, so they get longer than an API call.
DEFAULT_UPLOAD_TIMEOUT = 300.0
DEFAULT_MAX_PAGES = 50
