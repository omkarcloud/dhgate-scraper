"""Reference resolvers, link builders and the site's own value tables for /dhgate/*.

ONE param per input (never a sibling id / link pair). Resolvers raise
ValueError with a message for the caller (RefField turns it into a 400).

    product     an item code (1073156748) OR a dhgate.com product link
    store       a store number (22016332), the store's 32-character seller
                id OR a dhgate.com store link
    category    a category id (105005002) OR a dhgate.com category link
    attributes  attribute ids from an answer's `attributes` (noj4,noj5) OR
                the link of one of them

A store has two ids. Its links carry a number (/store/22016332); the calls
behind its pages take a 32-character hex seller id. The API takes either
and looks the other one up (dhgate/api.py).

The tables below are the site's own (its country / currency list call,
read 2026-12-05): 192 ship-to countries and 52 of its 53 currencies. The site writes
the United Kingdom as UK and Kosovo as KV; the API takes the ISO codes (GB,
XK) as well.
"""
import re
from urllib.parse import parse_qs, quote, urlparse

SITE = "https://www.dhgate.com"

DEFAULT_CURRENCY = "USD"
DEFAULT_SHIP_TO = "US"

ITEM_CODE_RE = re.compile(r"^[0-9]{6,12}$")
STORE_NUMBER_RE = re.compile(r"^[0-9]{4,10}$")
SELLER_ID_RE = re.compile(r"^[0-9a-f]{32}$")
CATEGORY_ID_RE = re.compile(r"^[0-9]{3,12}$")
BRAND_ID_RE = re.compile(r"^[0-9]{1,12}$")
ATTRIBUTE_ID_RE = re.compile(r"^[a-z0-9]{2,8}$")
MAX_ATTRIBUTES = 10

_LINK_ITEM_RE = re.compile(r"/([0-9]{6,12})\.html")
_LINK_STORE_RE = re.compile(r"/store/(?:[a-z-]+/)*([0-9]{4,10})(?:[-./?#]|$)")
_LINK_SELLER_ID_RE = re.compile(r"(?:sellerscore[0-9]*-|supplierid=)([0-9a-f]{32})", re.I)
_LINK_CATEGORY_RE = re.compile(r"/[cs]([0-9]{3,12})(?:-[a-z0-9-]+)?\.html")
_LINK_ATTRIBUTES_RE = re.compile(r"/s([0-9]{3,12})-([a-z0-9]+(?:-[a-z0-9]+)*)\.html")

# sort -> the page's own (sinfo, stype)
SORTS = {
    "best_match": ("bestmatch", "up"),
    "best_selling": ("recentlysold", "down"),
    "price_low_to_high": ("price", "up"),
    "price_high_to_low": ("price", "down"),
    "newest": ("operatedate", "down"),
    "top_rated": ("reviewavgscore", "down"),
}
DEFAULT_SORT = "best_match"

# reviews sort -> sortType
REVIEW_SORTS = {"default": 1, "newest": 2, "most_helpful": 3}
DEFAULT_REVIEW_SORT = "default"

# where the goods are stocked: the "Ship from" panel of a result page
SHIP_FROM = ("us", "cn")

# The language of the keyword suggestions (`lang`). Each of these answered its own list on 2026-12-05; any other
# value (ko, ja, sv, zz) answered the English one.
SUGGESTION_LANGUAGES = ("en", "es", "fr", "de", "it", "pt", "ru", "tr", "nl", "ar", "pl")
DEFAULT_LANGUAGE = "en"

# currency -> the sign the site prints it with (its currencyList, 2026-12-05). Not here: PEN, whose sign
# "S/" breaks the site's own result rows (their price reads "S", 2026-12-07)
CURRENCIES = {
    "USD": "US $", "EUR": "€", "GBP": "￡", "CAD": "C$", "AUD": "AU $", "BRL": "R$", "MXN": "MXN $", "PLN": "zł",
    "SEK": "SEK kr", "NZD": "NZ $", "CHF": "CHF", "JPY": "¥", "DKK": "DKK kr", "KRW": "₩", "RUB": "руб.",
    "CLP": "CLP $", "NOK": "NOK kr", "TRY": "TL", "COP": "COP $", "SAR": "ر.س", "AED": "د.إ",
    "QAR": "ر.ق", "KWD": "د.ك", "BHD": "د.ب", "OMR": "ر.ع", "CZK": "Kč", "HUF": "Ft", "INR": "Rs.", "ZAR": "R",
    "SGD": "SG$", "RON": "Lei", "PHP": "₱", "CRC": "", "HRK": "¢", "THB": "฿", "MYR": "RM", "RSD": "РСД",
    "IDR": "Rp", "HKD": "HK$", "ARS": "ARS $", "NGN": "₦", "UYU": "$U", "PKR": "PKR ₨", "BOB": "Bs", "MAD": "MAD",
    "KHR": "៛", "PYG": "₲", "LKR": "LKR ₨", "BWP": "P", "MVR": "MVR", "DOP": "DOP $", "UGX": "UGX",
}

# the site's ship-to countries, by its own codes (its countryDTOList, 2026-12-05)
SHIP_COUNTRIES = frozenset("""
AL DZ AS AD AI AG AR AM AW AU AT AZ BS BH BD BB BE BZ BJ BM BT BO BA BW BR VG BN BG BF BI KH CM CA CV KY TD CL CO KM
CK CR HR CY CZ DK DJ DM DO TL EC EG SV GQ ER EE FO FK FI FR GF PF GA GM GE DE GH GI GR GL GD GP GU GN GY HN HK HU IS
IN ID IE IL IT JM JP KZ KE KG KI KV KW LA LV LS LR LI LT LU MO MK MG MW MY MV MT MH MQ MR MU MX FM MC MN ME MS MA MZ
NA NR NP AN NL NC NZ NE NG NU NF MP NO OM PK PW PS PA PG PY PE PH PL PT PR QA RE RO RW KN LC VC WS SM ST SA SN RS SC
SL SG SK SI SB ZA KR ES SR SZ SE CH TW TJ TZ TH CG TG TO TT TR TM TC TV UG AE UK US UY VI UZ VU VA VN WF ZM
""".split())

# ISO code -> the site's own
SITE_COUNTRY_CODES = {"GB": "UK", "XK": "KV"}
_ISO_COUNTRY_CODES = {site: iso for iso, site in SITE_COUNTRY_CODES.items()}


def iso_country(code):
    """A country code as the site writes it ('us', 'UK') -> the ISO code, upper-cased ('US', 'GB'); None for None and ''."""
    if not isinstance(code, str) or not code.strip():
        return None
    code = code.strip().upper()
    return _ISO_COUNTRY_CODES.get(code, code)


# ---- links in ------------------------------------------------------------------------

def _is_link(value):
    return value.startswith(("http://", "https://", "//")) or "dhgate.com/" in value.lower()


def _link(value):
    """A pasted link with a scheme; ValueError when it is another site's."""
    if value.startswith("//"):
        value = "https:" + value
    elif not value.startswith(("http://", "https://")):
        value = "https://" + value
    host = (urlparse(value).hostname or "").lower()
    if not (host == "dhgate.com" or host.endswith(".dhgate.com")):
        raise ValueError("Must be a dhgate.com link.")
    return value


def resolve_product(value):
    """An item code or a dhgate.com product link -> the item code."""
    value = (value or "").strip()
    if ITEM_CODE_RE.match(value):
        return value
    if _is_link(value):
        match = _LINK_ITEM_RE.search(urlparse(_link(value)).path)
        if match and "/product/" in value:
            return match.group(1)
        raise ValueError("Must be a dhgate.com product link (https://www.dhgate.com/product/<name>/<item code>.html).")
    raise ValueError("Must be an item code (1073156748) or a dhgate.com product link.")


def resolve_store(value):
    """A store number, a 32-character seller id or a dhgate.com store link -> the number or the seller id."""
    value = (value or "").strip()
    if STORE_NUMBER_RE.match(value):
        return value
    if SELLER_ID_RE.match(value.lower()):
        return value.lower()
    if _is_link(value):
        link = _link(value)
        match = _LINK_STORE_RE.search(urlparse(link).path)
        if match:
            return match.group(1)
        match = _LINK_SELLER_ID_RE.search(link)
        if match:
            return match.group(1).lower()
        raise ValueError("Must be a dhgate.com store link (https://www.dhgate.com/store/<store number>).")
    raise ValueError("Must be a store number (22016332), a 32-character seller id or a dhgate.com store link.")


def is_seller_id(store):
    """True when a resolved `store` is the 32-character seller id, False when it is the store number."""
    return bool(SELLER_ID_RE.match(store or ""))


def resolve_category(value):
    """A category id or a dhgate.com category link -> the category id."""
    value = (value or "").strip()
    if CATEGORY_ID_RE.match(value):
        return value
    if _is_link(value):
        link = _link(value)
        parsed = urlparse(link)
        match = _LINK_CATEGORY_RE.search(parsed.path)
        if match:
            return match.group(1)
        catalog = (parse_qs(parsed.query).get("catalog") or [""])[0]
        if CATEGORY_ID_RE.match(catalog):
            return catalog
        raise ValueError("Must be a dhgate.com category link (https://www.dhgate.com/wholesale/<name>/c<category id>.html).")
    raise ValueError("Must be a category id (105005002) or a dhgate.com category link.")


def resolve_brand(value):
    """A brand id from an answer's `brands` -> the id."""
    value = (value or "").strip()
    if BRAND_ID_RE.match(value):
        return value
    raise ValueError("Must be a brand id from an answer's `brands` (109105).")


def attributes_link_parts(value):
    """An attribute link (.../s105005002-noj4-noj5.html) -> (category id, [attribute ids]); None for anything else."""
    value = (value or "").strip()
    if not _is_link(value):
        return None
    match = _LINK_ATTRIBUTES_RE.search(urlparse(_link(value)).path)
    if not match:
        raise ValueError("Must be an attribute link from an answer's `attributes` "
                         "(https://www.dhgate.com/wholesale-refine/<words>/s<category id>-<attribute id>.html).")
    return match.group(1), match.group(2).split("-")


def resolve_attributes(value):
    """'noj4, noj5' (or an attribute link) -> 'noj4-noj5', the form the site's `at` param takes."""
    parts = attributes_link_parts(value)
    ids = parts[1] if parts else [part for part in re.split(r"[,\s]+", (value or "").strip().lower()) if part]
    seen = []
    for attribute in ids:
        if not ATTRIBUTE_ID_RE.match(attribute):
            raise ValueError("Must be attribute ids from an answer's `attributes`, comma separated (noj4,noj5).")
        if attribute not in seen:
            seen.append(attribute)
    if not seen:
        raise ValueError("Must be attribute ids from an answer's `attributes`, comma separated (noj4,noj5).")
    if len(seen) > MAX_ATTRIBUTES:
        raise ValueError(f"At most {MAX_ATTRIBUTES} attribute ids.")
    return "-".join(seen)


def resolve_currency(value):
    """A currency code the site prices in -> the code, upper-cased."""
    code = (value or "").strip().upper()
    if code in CURRENCIES:
        return code
    raise ValueError("Must be a currency DHgate prices in: " + ", ".join(CURRENCIES) + ".")


def resolve_ship_to(value):
    """A 2-letter country code the site ships to -> the site's own code (GB -> UK)."""
    code = (value or "").strip().upper()
    code = SITE_COUNTRY_CODES.get(code, code)
    if code in SHIP_COUNTRIES:
        return code
    raise ValueError("Must be the 2-letter code of a country DHgate ships to (US, GB, DE, AU, ...).")


# ---- links out -----------------------------------------------------------------------

def product_link(item_code, slug=None):
    """The product's page. Any name in the link leads to the product; without one the site's own word stands in."""
    return f"{SITE}/product/{slug or 'item'}/{item_code}.html"


def store_link(store_number):
    return f"{SITE}/store/{store_number}" if store_number else None


def store_about_link(store_number):
    return f"{SITE}/store/about-us/{store_number}.html"


def store_feedback_link(seller_id):
    return f"{SITE}/seller-feedback/sellerscore1-{seller_id}.html"


def category_link(category_id, slug=None):
    return f"{SITE}/wholesale/{slug or 'category'}/c{category_id}.html" if category_id else None


def search_link(query):
    return f"{SITE}/wholesale/search.do?act=search&searchkey={quote(query)}"


# ---- the result page's query ---------------------------------------------------------

def price_band(min_price, max_price):
    """The `finfo` value of a price filter, as the page's own price box writes it: 'min,max', '0,max' or 'min'."""
    def text(number):
        # to the cent, without an exponent ("{:g}" writes 1000000 as "1e+06" and cuts 123456.78 to "123457")
        return f"{number:.2f}".rstrip("0").rstrip(".")
    if min_price is not None and max_price is not None:
        return f"{text(min_price)},{text(max_price)}"
    if max_price is not None:
        return f"0,{text(max_price)}"
    if min_price is not None:
        return text(min_price)
    return None


def search_params(query=None, category=None, seller_id=None, page=1, sort=DEFAULT_SORT, min_price=None,
                  max_price=None, max_min_order=None, free_shipping=None, on_sale=None, four_stars_up=None,
                  buyers_picks=None, free_samples=None, customizable=None, us_local_warehouse=None, ship_from=None,
                  ship_to=DEFAULT_SHIP_TO, brand=None, attributes=None):
    """The query of /wholesale/search.do for one result page: a keyword, a
    category (`catalog`) or a store's products (`supplierid`), with the
    filters the page's own side bar sends. Pages are counted from 0 there."""
    params = {"act": "search"}
    if query:
        params["searchkey"] = query
    if category:
        params["catalog"] = category
    if seller_id:
        params["supplierid"] = seller_id
    if page and page > 1:
        params["pageNum"] = page - 1
    sinfo, stype = SORTS[sort or DEFAULT_SORT]
    if (sinfo, stype) != SORTS[DEFAULT_SORT]:
        params["sinfo"], params["stype"] = sinfo, stype
    band = price_band(min_price, max_price)
    if band:
        params["ftype"], params["finfo"] = "price", band
    if max_min_order:
        params["minorder"] = max_min_order
    if free_shipping:
        params["freeshipping"] = 1
    if on_sale:
        params["ispromotion"] = 1
    if four_stars_up:
        params["reviewScore"] = 1
    if buyers_picks:
        params["onlyRefund"] = 1
    if free_samples:
        params["freeSamplesOnly"] = 1
    if customizable:
        params["customizable"] = 1
    if us_local_warehouse:
        params["usLocalWarehouse"] = 1
        params["inventoryLocation"] = "us"
    elif ship_from:
        params["inventoryLocation"] = ship_from
    if brand:
        params["brandid"] = brand
    if attributes:
        params["at"] = attributes
    params["shipcountry"] = (ship_to or DEFAULT_SHIP_TO).lower()
    return params
