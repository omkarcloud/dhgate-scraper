"""Configuration for the DHgate Scraper. Everything can be set with an environment
variable; the defaults work out of the box.

    PORT           port the API listens on (default 8000)
    DHGATE_PROXY   proxy URL for every request, e.g. http://user:pass@host:port
                   (default: none, requests go out from your own connection).
                   DHgate sits behind Akamai Bot Manager. A home connection
                   gets through as it is, so leave this unset at home. On a
                   cloud server DHgate refuses the server's address (HTTP 403):
                   set a datacenter proxy URL here.
    CACHE          0 fetches anew on every call (default 1: an answer is kept in memory for
                   a while)

Everything else below is a plain constant with a working default.
"""
import os

PORT = int(os.environ.get("PORT", "8000"))

DHGATE_PROXY = os.environ.get("DHGATE_PROXY") or None


# ---- what the code reads off config: defaults for a direct run ----
CACHE_ENABLED = os.environ.get("CACHE", "1").lower() not in ("0", "false", "no", "off")   # answers kept in memory for a while (cache.py)
DHGATE_EXIT = DHGATE_PROXY      # the exit every session leaves through: your proxy, or direct
DHGATE_RETRY_PAUSE = 0.3
DHGATE_REVIEWS_PAGE_SIZE = 100
DHGATE_STORE_CATEGORIES_EXIT = DHGATE_PROXY      # the service's 'datacenter:clean-fast' exit: in a direct run, your proxy, or direct
DHGATE_STORE_CATEGORIES_TRIES = 4
DHGATE_TRIES = 4
DHGATE_UNSHOWN_COMPANY_FIELDS = False
MAX_RETRIES = 3
RETRY_BACKOFF = 2
