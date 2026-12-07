"""DHgate transport: plain curl_cffi on www.dhgate.com's own pages and the
JSON calls those pages make. No browser, no login, no token, no captcha.

The site stands behind Akamai Bot Manager (every answer comes from
`server: AkamaiGHost`; a browser gets its `_abck`, `ak_bmsc` and `bm_sz`
cookies). What it looks at is the TLS profile and the address: from the
pod, curl_cffi's `chrome` and `edge101` are refused on every exit,
`safari17_0` passes (pod probe 2026-12-05, notes/config/dhgate.md), so the
session is Safari and sends Safari's own headers. A refusal is HTTP 403
with Akamai's 420-byte "Access Denied" page; it sticks to the address, so
a retry rides a fresh exit.

Currency and ship-to country follow the visitor's address unless two
cookies name them; every request sends both:

    intl_currency      the currency prices are written in (USD, EUR, ...)
    b2b_ship_country   the country prices, stock and shipping are for

Surfaces (all GET):

    /wholesale/search.do                      a result page (keyword, category or one store's
                  products): HTML whose __NEXT_DATA__ script holds the rows, the total and the
                  side bar. 40 rows a page plus up to 10 sponsored ones; pages count from 0;
                  75 pages at most. A page past the last one repeats the last one.
    /product/<name>/<item code>.html          a product page: Next.js flight data. Any name
                  redirects to the real one. An unknown item code answers HTTP 410.
    /prod/ajax/pcsku.do                       every variant of a product with its stock
    /reviewbuyer/reviewOfProd/pageReviewOfProd       a page of a product's reviews
    /reviewbuyer/reviewOfSeller/pageReviewOfSeller   a page of a store's reviews
    /reviewbuyer/reviewOfSeller/getReviewSummaryOfSeller   a store's review counts
    /store/<number>                           a store's home page (HTTP 404 when unknown)
    /store/about-us/<number>.html             its About Us page
    /seller-feedback/sellerscore1-<seller id>.html   its feedback tables
    /prod/ajax/lzlz                           its business licence, as its Business Information page shows it
    /buyerStore/storeCategory.do              its categories with product counts
    /buyerStore/storePromoInfo.do             its coupons
    /all-categories/index.html                the category directory
    /wholesale/listajax/suggestKeywordsNew.do keyword suggestions

One session per request thread on the exit config.DHGATE_EXIT names; a
retryable failure drops it, so the retry rides a fresh exit.

One call answers by the visitor's address: storeCategory.do gives an EMPTY
list (HTTP 200) to some addresses, whatever the cookies say (27 of 35
fresh exits of the configured pool and 7 of 35 of the next pool on
2026-12-05, notes/config/dhgate.md). It is asked on its own exit
(config.DHGATE_STORE_CATEGORIES_EXIT), and an empty or refused answer is
asked again on a fresh one.

Failure taxonomy (scraper_errors, mapped to HTTP by route_glue):
  DhgateUpstreamError  transport failure / 5xx / an unexpected body      retryable
  DhgateBlocked        403 / 429 / a page without its data               retryable
  DhgateBadRequest     upstream 400                                      never retried
  DhgateNotFound       no such product / store                           never retried
"""
import json
import threading
from types import SimpleNamespace

import config
import egress
from dhgate import parsers, refs
from scraper_errors import BadRequest, Blocked, NotFound, UpstreamError
from scraper_utils import responses, retry, sessions
from scraper_utils.pages import is_challenged, page_title

IMPERSONATE = "safari17_0"      # the pod's `chrome` and `edge101` are refused on every exit (2026-12-05)
PAGE_TIMEOUT = 30               # result and store pages are 170-420 KB
JSON_TIMEOUT = 20
STORE_CATEGORIES_TIMEOUT = 8    # one try of the store categories call (a real answer takes about a second); a slow exit is left for a fresh one

SITE = refs.SITE
SEARCH_URL = SITE + "/wholesale/search.do"
SKU_URL = SITE + "/prod/ajax/pcsku.do"
PRODUCT_REVIEWS_URL = SITE + "/reviewbuyer/reviewOfProd/pageReviewOfProd"
STORE_REVIEWS_URL = SITE + "/reviewbuyer/reviewOfSeller/pageReviewOfSeller"
STORE_REVIEW_SUMMARY_URL = SITE + "/reviewbuyer/reviewOfSeller/getReviewSummaryOfSeller"
STORE_BUSINESS_URL = SITE + "/prod/ajax/lzlz"
STORE_CATEGORIES_URL = SITE + "/buyerStore/storeCategory.do"
STORE_COUPONS_URL = SITE + "/buyerStore/storePromoInfo.do"
CATEGORIES_URL = SITE + "/all-categories/index.html"
SUGGESTIONS_URL = SITE + "/wholesale/listajax/suggestKeywordsNew.do"

# What the site's pages send with their own JSON calls, beside the browser's
# own headers (user agent, Accept-Language: the session's).
JSON_HEADERS = {
    "accept": "application/json, text/plain, */*",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-origin",
}

OK_STATE = "0x0000"
NO_PRODUCT_STATE = "0x600"          # pcsku.do for an unknown item code
GONE = 410                          # the product page of an unknown item code
ERROR_TITLE = "error - DHgate.com"  # the store pages' "not found" page
SIGN_IN_TITLE = "Sign In to DHgate"  # where a signed-out visitor is sent for what the site shows members only (category 212, 2026-12-07)


class DhgateUpstreamError(UpstreamError):
    """Transport failure, 5xx or an unexpected body — retryable."""


class DhgateBlocked(DhgateUpstreamError, Blocked):
    """403 / 429, or a page that came back without its data — retryable on a fresh exit."""


class DhgateBadRequest(BadRequest):
    """Upstream 400 — never retried."""


class DhgateNotFound(NotFound):
    """No such product or store — never retried."""


# ---- sessions --------------------------------------------------------------------------

# One curl session per request thread and exit (a curl handle must not be
# shared across threads). Nothing here is expensive to make: a new session
# is a new exit.
_local = threading.local()
SESSIONS_PER_THREAD = 2     # the configured exit, and the one the store categories call rides


def _exit(name=None):
    return name or config.DHGATE_EXIT


def _session(exit_name=None):
    name = _exit(exit_name)
    return sessions.keyed(sessions.thread_store(_local), name,
                          lambda: egress.exit_session(name, impersonate=IMPERSONATE), SESSIONS_PER_THREAD)


def _drop_session(exit_name=None):
    """Close the thread's session on that exit so the next call rides a fresh one."""
    sessions.drop_keyed(sessions.thread_store(_local), _exit(exit_name))


def _retrying(fn, exit_name=None):
    """fn() under the shared retry loop with the site's own tries and pause
    (config.DHGATE_TRIES, config.DHGATE_RETRY_PAUSE): a refusal belongs to
    the address, so the next try follows at once on a fresh exit. Only
    DhgateUpstreamError (Blocked included) is retried; NotFound and
    BadRequest surface at once."""
    policy = SimpleNamespace(MAX_RETRIES=max(1, config.DHGATE_TRIES), RETRY_BACKOFF=config.DHGATE_RETRY_PAUSE)
    return retry.run(fn, policy, DhgateUpstreamError, lambda e: _drop_session(exit_name))


def _classify(resp, label):
    """Map an HTTP response to the error taxonomy; return the body text."""
    return responses.classify(resp, label, DhgateNotFound, DhgateBadRequest, DhgateBlocked, DhgateUpstreamError)


def _cookies(currency, ship_to):
    return {"intl_currency": currency or refs.DEFAULT_CURRENCY,
            "b2b_ship_country": ship_to or refs.DEFAULT_SHIP_TO}


# ---- one request -----------------------------------------------------------------------

def _get_once(url, label, read, params=None, headers=None, currency=None, ship_to=None, timeout=PAGE_TIMEOUT,
              exit_name=None):
    """GET `url` once and hand its body to `read`, which returns the value or raises one of the errors above."""
    try:
        resp = _session(exit_name).get(url, params=params, headers=headers, cookies=_cookies(currency, ship_to),
                                       timeout=timeout)
    except Exception as e:
        raise DhgateUpstreamError(f"request failed: {type(e).__name__}: {e}")
    if resp.status_code == GONE:
        raise DhgateNotFound(f"{label} not found")
    if is_challenged(resp.status_code, resp.headers, resp.text or ""):
        raise DhgateBlocked(f"{label}: challenged")
    return read(_classify(resp, label))


def _get(url, label, read, **request):
    """_get_once(), with a retryable failure tried again on a fresh exit."""
    return _retrying(lambda: _get_once(url, label, read, **request), request.get("exit_name"))


def _members_only(text):
    """Is this the sign-in page the site sends a signed-out visitor to instead?"""
    return (page_title(text) or "").startswith(SIGN_IN_TITLE)


def _page(label):
    """A reader for an HTML page: the text, or NotFound for the site's error
    page and for the sign-in page it shows a signed-out visitor instead."""
    def read(text):
        if page_title(text) == ERROR_TITLE:
            raise DhgateNotFound(f"{label} not found")
        if _members_only(text):
            raise DhgateNotFound(f"{label}: dhgate.com shows it to signed-in members only")
        return text
    return read


def _json(label):
    """A reader for a JSON body: the decoded object; anything else is a refusal."""
    def read(text):
        try:
            payload = json.loads(text)
        except ValueError:
            raise DhgateBlocked(f"{label}: non-JSON answer: {text[:120]!r}")
        if not isinstance(payload, dict):
            raise DhgateUpstreamError(f"{label}: unexpected answer: {text[:120]!r}")
        return payload
    return read


def _data(label, missing=None):
    """A reader for the site's {state, message, data} envelope: its `data`.
    The state named `missing` is the site's "no such record": NotFound."""
    decode = _json(label)

    def read(text):
        payload = decode(text)
        state = payload.get("state")
        if missing and state == missing:
            raise DhgateNotFound(f"{label} not found")
        if state != OK_STATE:
            raise DhgateUpstreamError(f"{label}: state {state}: {str(payload.get('message'))[:120]}")
        return payload.get("data")
    return read


def _json_headers(referer):
    return {**JSON_HEADERS, "referer": referer}


# ---- result pages ----------------------------------------------------------------------

def fetch_search(params, currency=None, ship_to=None):
    """One result page -> its `pageProps` (the `data` object holds the rows,
    the totals and the side bar; `isSP` says whether anything matched).
    `params` is refs.search_params()."""
    label = "result page"

    def read(text):
        props = parsers.result_page_props(text)
        if props is None:
            if _members_only(text):
                raise DhgateNotFound("dhgate.com shows this list to signed-in members only")
            raise DhgateBlocked(f"{label}: no page data")
        return props
    return _get(SEARCH_URL, label, read, params=params, currency=currency, ship_to=ship_to)


# ---- products --------------------------------------------------------------------------

def fetch_product(item_code, currency=None, ship_to=None):
    """A product page's HTML. NotFound for an unknown item code (HTTP 410)."""
    label = f"product {item_code}"

    def read(text):
        if "prodItem" not in text:
            if _members_only(text):
                raise DhgateNotFound(f"{label}: dhgate.com shows it to signed-in members only")
            raise DhgateBlocked(f"{label}: no product data")
        return text
    return _get(refs.product_link(item_code), label, read, currency=currency, ship_to=ship_to)


def fetch_skus(item_code, currency=None, ship_to=None):
    """Every variant of a product with its stock: {itemAttrList, itemSkuRelAttr, minOrder}."""
    label = f"product {item_code} variants"
    return _get(SKU_URL, label, _data(label, missing=NO_PRODUCT_STATE),
                params={"client": "pc", "lang": "en", "language": "en", "itemCode": item_code},
                headers=_json_headers(refs.product_link(item_code)), currency=currency, ship_to=ship_to,
                timeout=JSON_TIMEOUT)


def fetch_product_reviews(item_code, page=1, page_size=100, sort=1, rating=None, with_images=None,
                          top_reviewers=None, tag=None, currency=None):
    """A page of a product's reviews: {pageCount, count, data: [...]}. An
    unknown item code and a page past the end answer an empty `data`."""
    label = f"product {item_code} reviews"
    params = {"itemCode": item_code, "language": "en", "client": "pc",
              "dispCurrency": currency or refs.DEFAULT_CURRENCY, "tagName": tag or "", "sortType": sort,
              "pageNum": page, "pageSize": page_size, "isBot": ""}
    if rating:
        params["score"] = rating
    if with_images:
        params["onlyHaveImg"] = 1
    if top_reviewers:
        params["topReviewer"] = 1
    return _get(PRODUCT_REVIEWS_URL, label, _data(label), params=params,
                headers=_json_headers(refs.product_link(item_code)), currency=currency, timeout=JSON_TIMEOUT)


# ---- stores ----------------------------------------------------------------------------

def fetch_store_page(store_number):
    """A store's home page HTML. NotFound for an unknown store number (HTTP 404)."""
    label = f"store {store_number}"
    return _get(refs.store_link(store_number), label, _page(label))


def fetch_store_about(store_number):
    """A store's About Us page HTML. NotFound for an unknown store number."""
    label = f"store {store_number}"
    return _get(refs.store_about_link(store_number), label, _page(label))


def fetch_store_feedback(seller_id):
    """A store's feedback page HTML (review score, the positive / neutral / negative table, service scores)."""
    label = f"store {seller_id} feedback"
    return _get(refs.store_feedback_link(seller_id), label, _page(label))


def fetch_store_business(seller_id, store_number=None):
    """A store's business licence as its Business Information page shows it: {companyname, creditcode, ...}."""
    label = f"store {seller_id} business information"
    return _get(STORE_BUSINESS_URL, label, _data(label),
                params={"client": "wap", "language": "en", "dispCurrency": refs.DEFAULT_CURRENCY, "userType": "C",
                        "supplierId": seller_id},
                headers=_json_headers(refs.store_link(store_number) or SITE + "/"), timeout=JSON_TIMEOUT)


def fetch_store_categories(store_number):
    """A store's categories with product counts: a list, or None when the
    site gave no list on any try. The call answers an empty list to the
    addresses it distrusts, so an empty or refused answer is asked again
    on a fresh exit of config.DHGATE_STORE_CATEGORIES_EXIT, up to
    config.DHGATE_STORE_CATEGORIES_TRIES times. A store without products
    has no categories either, and reads as None too. It never raises: the
    list is one field of a store's answer, which stands without it."""
    label = f"store {store_number} categories"
    exit_name = config.DHGATE_STORE_CATEGORIES_EXIT or config.DHGATE_EXIT
    for _ in range(max(1, config.DHGATE_STORE_CATEGORIES_TRIES)):
        try:
            data = _get_once(STORE_CATEGORIES_URL, label, _data(label),
                             params={"supplierSeq": store_number, "client": "pc", "language": "en", "initH": ""},
                             headers={**_json_headers(refs.store_link(store_number)),
                                      "x-requested-with": "XMLHttpRequest"},
                             timeout=STORE_CATEGORIES_TIMEOUT, exit_name=exit_name)
        except (DhgateUpstreamError, DhgateNotFound, DhgateBadRequest):
            data = None
        if data:
            return data
        _drop_session(exit_name)
    return None


def fetch_store_coupons(seller_id, store_number=None):
    """A store's promotions: {couponInfos: [...], ...}."""
    label = f"store {seller_id} coupons"
    return _get(STORE_COUPONS_URL, label, _data(label),
                params={"supplierId": seller_id, "client": "pc", "language": "en"},
                headers={**_json_headers(refs.store_link(store_number) or SITE + "/"),
                         "x-requested-with": "XMLHttpRequest"},
                timeout=JSON_TIMEOUT)


def fetch_store_review_summary(seller_id, store_number=None, currency=None):
    """A store's review counts by star, its review tags and how many reviews carry a picture."""
    label = f"store {seller_id} review summary"
    return _get(STORE_REVIEW_SUMMARY_URL, label, _data(label),
                params={"language": "en", "supplierid": seller_id, "client": "pc",
                        "dispCurrency": currency or refs.DEFAULT_CURRENCY, "isBot": ""},
                headers=_json_headers(refs.store_link(store_number) or SITE + "/"), currency=currency,
                timeout=JSON_TIMEOUT)


def fetch_store_reviews(seller_id, page=1, page_size=100, store_number=None, currency=None):
    """A page of a store's reviews, each with its product: {pageCount, count, data: [...]}."""
    label = f"store {seller_id} reviews"
    return _get(STORE_REVIEWS_URL, label, _data(label),
                params={"language": "en", "supplierid": seller_id, "client": "pc",
                        "dispCurrency": currency or refs.DEFAULT_CURRENCY, "sortType": 1, "pageNum": page,
                        "pageSize": page_size, "isBot": ""},
                headers=_json_headers(refs.store_link(store_number) or SITE + "/"), currency=currency,
                timeout=JSON_TIMEOUT)


# ---- categories, suggestions -----------------------------------------------------------

def fetch_categories():
    """The category directory page HTML."""
    label = "category directory"

    def read(text):
        if "/wholesale/" not in text:
            raise DhgateBlocked(f"{label}: no categories")
        return text
    return _get(CATEGORIES_URL, label, read)


def fetch_suggestions(query, language=refs.DEFAULT_LANGUAGE):
    """Keyword suggestions: {"adResult": {}, "searchResult": [...]}; no `searchResult` when nothing matches."""
    label = "suggestions"
    return _get(SUGGESTIONS_URL, label, _json(label),
                params={"client": "pc", "lang": language, "catalogLevel": 2, "q": query},
                headers=_json_headers(SITE + "/"), timeout=JSON_TIMEOUT)
