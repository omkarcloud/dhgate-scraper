"""HTML / JSON -> clean dicts for every /dhgate/* endpoint.

Pure functions, no network. What the site sends, by surface:

  * a result page's __NEXT_DATA__ `pageProps` (search, a category, a
    store's products): rows in `data.totalProducts`, the true total in
    `data.productCounts`, the side bar in cateTreeList / attrVO / brandlist.
    Prices are texts in the visitor's currency ("US $5.97 - 14.68",
    "4,60 €"); promotion clocks are China time without an offset.
  * a product page's flight data: one object with prodItem, prodPrice,
    prodSeller, prodSku, prodDesc, prodShip, ... Prices are numbers in the
    visitor's currency, clocks are epoch milliseconds, the description is
    percent-encoded HTML.
  * pcsku.do: every variant with its stock; a variant names its option
    values by id, joined with "_", in the order of the option list.
  * the review calls: rows with epoch-millisecond clocks.
  * store pages: server-rendered HTML.

Every parser returns None for what the site left out, never a guess. One
field is never returned: `prodBuyer.visitIp`, the address the page was
asked from.
"""
import json
import re
from urllib.parse import unquote

from bs4 import BeautifulSoup

from dhgate import refs
from scraper_utils import flight
from scraper_utils.dates import day_first_date, epoch_utc, iso_date, iso_utc, wall_clock_utc, year_month
from scraper_utils.text import clean, html_to_text, multiline
from scraper_utils.values import as_dict, as_list, first_int, g, num, number, price_number, scaled_number, to_int

SITE_CLOCK = "Asia/Shanghai"        # the zone of a result row's promotion clock (the product page gives the same instant in UTC)
THREE_DECIMAL_CURRENCIES = {"KWD", "BHD", "OMR"}
SEARCH_PAGE_SIZE = 40               # organic rows on a result page; sponsored rows come on top
SEARCH_MAX_ROWS = 3000              # the site serves 75 pages of a result list
UNLIMITED_QUANTITY = 99999          # a price tier's last `endQty` and an uncapped coupon's `totalNumber` are written at or above this

_NEXT_DATA_RE = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
_ATTRIBUTE_FRAGMENT_RE = re.compile(r"#as-([a-z0-9]+)-[0-9]")     # an attribute link's tail names the value's own id
_CATEGORY_LINK_RE = re.compile(r"/[cs]([0-9]{3,12})\.html")
_IMG_SRC_RE = re.compile(r"""<img[^>]+src=["']([^"']+)["']""", re.I)
_TIER_RE = re.compile(r"([0-9]+)")
_ORDINAL_RE = re.compile(r"^([0-9]+)(?:st|nd|rd|th)$", re.I)


# ---- value helpers -------------------------------------------------------------------

def absolute(link):
    """A link or picture address as written by the site -> an https one.
    '//img4...' gets a scheme, 'https:////www...' loses its extra slashes
    and 'https://www.dhresource.com///img4...' (a host glued in front of a
    full address) becomes the address itself. None for None and ''."""
    if not isinstance(link, str) or not link.strip():
        return None
    link = link.strip()
    if "///" in link:
        link = "//" + link.rsplit("///", 1)[1].lstrip("/")
    if link.startswith("//"):
        return "https:" + link
    if link.startswith("/"):
        return refs.SITE + link
    if not link.startswith(("http://", "https://")):
        return "https://" + link
    return link


def without_fragment(link):
    """A site link without its tracking tail ('#listing_bread-1', '?d1_page_num=1#s1-0-1...')."""
    link = absolute(link)
    if not link:
        return None
    link = link.split("#", 1)[0]
    if "/product/" in link or "/store/" in link:
        link = link.split("?", 1)[0]
    return link


def flag(value):
    """The site's "1" / "0" / true / false / 1 / 0 -> a bool; None and anything else -> False."""
    if isinstance(value, bool):
        return value
    return str(value).strip() == "1" if value is not None else False


def percent(value):
    """'99.5%' / '99.5' / 99.5 -> 99.5; a whole number comes back as an int. None for None and junk."""
    if isinstance(value, str):
        value = value.replace("%", "").strip()
    return number(value)


def instant_utc(value):
    """An instant as the site's JSON writes it -> '2026-12-07T07:59:59Z':
    epoch milliseconds (1795649702000), or an ISO time with its offset
    ('2026-11-29T16:49:34.000+00:00': the review calls wrote their dates
    this way from 2026-12-07, epoch milliseconds on 2026-12-05). None, 0 and
    junk -> None."""
    if isinstance(value, str) and not value.strip().isdigit():
        return iso_utc(value.strip())
    millis = to_int(value)
    if not millis or millis < 0:
        return None
    return epoch_utc(millis // 1000)


def price_range(text, currency=None):
    """A row's price text -> (lowest, highest): 'US $5.97 - 14.68 ' -> (5.97, 14.68),
    '4,60 € ' -> (4.6, 4.6), '₩9,999 - 99,999' -> (9999, 99999). (None, None) for None and a text without a number."""
    if not isinstance(text, str):
        return None, None
    decimals = 3 if currency in THREE_DECIMAL_CURRENCIES else 2
    parts = [price_number(part, decimals=decimals) for part in text.split(" - ")]
    parts = [part for part in parts if part is not None]
    if not parts:
        return None, None
    return parts[0], parts[-1]


def money(value):
    """A price the site sends as a number -> that number (whole ones as int); None for None, junk and negatives."""
    value = number(value)
    return value if value is not None and value >= 0 else None


def positive(value):
    """A count or amount that means "none" when it is 0 -> the number, or None for 0, None and junk."""
    value = number(value)
    return value if value else None


def capped(value):
    """A quantity the site writes as 99999 or more when there is no cap -> None for those, else the int."""
    value = to_int(value)
    return None if value is None or value >= UNLIMITED_QUANTITY else value


def tier(value):
    """A store's tier as the site writes it ('LV2', '5-1', 'ability-Level2') -> its number as text ('2', '5-1'); None when absent."""
    if value is None:
        return None
    text = str(value).strip()
    if re.match(r"^[0-9]+(-[0-9]+)?$", text):
        return text
    match = _TIER_RE.search(text)
    return match.group(1) if match else None


def _min_order(text):
    """'50 Pieces' -> (50, 'Pieces'); None parts when absent."""
    if not isinstance(text, str):
        return None, None
    match = re.match(r"\s*([0-9][0-9,]*)\s*(.*)", text)
    if not match:
        return None, clean(text)
    return to_int(match.group(1).replace(",", "")), clean(match.group(2))


# ---- result pages --------------------------------------------------------------------

def _promotion(info):
    info = as_dict(info)
    if not info.get("promoId"):
        return None
    return {
        "id": str(info["promoId"]),
        "discount_percent": positive(info.get("discount")),     # `discountRate` is the share of the price still paid
        "starts_at": wall_clock_utc(info.get("startDate"), SITE_CLOCK),
        "ends_at": wall_clock_utc(info.get("endDate"), SITE_CLOCK),
        "is_new_buyer_only": bool(info.get("newBuyerPromotion")),
        "lowest_price_in_days": positive(info.get("fdpromoLimitLowPriceDays")),    # "lowest price in 30 days"
    }


def _theme(row):
    """The themed collection a tile advertises ({id, name, description, link}), None for an ordinary row.
    The site drops one such tile into a result page (the 13th place), also into a store's own list,
    where the tile's product belongs to another store."""
    theme_id = clean(row.get("themeId"))
    if not theme_id:
        return None
    return {
        "id": theme_id,
        "name": clean(row.get("themeName")),
        "description": clean(row.get("themeDes")),
        "link": absolute(row.get("productDetailUrl")),
    }


def parse_product_row(row, currency=refs.DEFAULT_CURRENCY):
    """One row of a result page (search, category, a store's products)."""
    item_code = clean(row.get("itemcode"))
    low, high = price_range(row.get("price"), currency)
    was_low, was_high = price_range(row.get("pricebeforerate"), currency)
    paid_share = num(row.get("priceDiscount"))      # "0.76": the price is 76% of the one before
    promotion = _promotion(row.get("proPromotinInfo"))
    discount_percent = round((1 - paid_share) * 100) if paid_share and 0 < paid_share < 1 else None
    if discount_percent is None and promotion:
        discount_percent = promotion["discount_percent"]
    has_discount = discount_percent is not None or (was_low is not None and (was_low, was_high) != (low, high))
    min_order_quantity, _ = _min_order(row.get("minOrder"))
    store_number = clean(row.get("supplierSeq"))
    theme = _theme(row)
    own_link = refs.product_link(item_code) if item_code else None
    return {
        "product_id": item_code,
        "title": clean(row.get("productname")),
        # a theme tile's own link leads to the theme's page, not to the product
        "link": own_link if theme else (without_fragment(row.get("productDetailUrl")) or own_link),
        "image": absolute(row.get("seo300ImagePath") or row.get("bigimagepath")),
        "min_price": low,
        "max_price": high,
        "original_min_price": was_low if has_discount else None,
        "original_max_price": was_high if has_discount else None,
        "discount_percent": discount_percent,
        "currency": currency,
        "unit": clean(row.get("measure")),
        "min_order_quantity": min_order_quantity if min_order_quantity is not None else to_int(row.get("minOrderNum")),
        "sold_count": scaled_number(row.get("recentlysold")),
        "rating": num(row.get("reviewsCore")),
        "reviews_count": to_int(row.get("reviewCount")),
        "positive_reviews_percent": percent(row.get("productreview")),
        "is_free_shipping": flag(row.get("freeshipping")),
        "is_sponsored": flag(row.get("isAd")),
        "is_buyers_pick": flag(row.get("onlyRefund")),
        "is_customizable": flag(row.get("customized")),
        "is_new_buyer_deal": flag(row.get("newBuyerProduct")),
        "is_us_local_warehouse": flag(row.get("usLocalWarehouse")),
        "has_video": flag(row.get("shortvideo")),
        "coupons": [clean(text) for text in as_list(row.get("sellerCoupon")) if clean(text)],
        "store_discount": clean(row.get("fullReduceInfo")),
        "promotion": promotion,
        "theme": theme,
        "category_id": clean(row.get("catalogid")),
        "store": {
            "id": store_number,
            "seller_id": clean(row.get("supplierid")),
            "name": clean(row.get("domainname")),
            "link": refs.store_link(store_number),
            "positive_feedback_percent": percent(row.get("feedBackPercent")),
            "tier": tier(row.get("sellerTieringLevel")),
            "is_top_merchant": flag(row.get("kaSeller")),
        },
    }


def _category_id(link):
    match = _CATEGORY_LINK_RE.search(link or "")
    return match.group(1) if match else None


def _category_facet(node, current=None):
    """One node of the side bar's category tree. The category the page is on carries no link: its id is `current`."""
    category_id = _category_id(node.get("catalogUrl")) or (current if node.get("check") else None)
    return {
        "id": category_id,
        "name": clean(node.get("catalogName")),
        "count": to_int((node.get("countFormat") or "").replace(",", "")) if node.get("countFormat") else None,
        "is_selected": bool(node.get("check")),
        "subcategories": [_category_facet(child, current) for child in as_list(node.get("subTreeList"))
                          if isinstance(child, dict)],
    }


def _attribute_facets(data):
    selected = set(filter(None, (clean(g(data, "paramReturnVO", "at")) or "").split("-")))
    facets = []
    for group in as_list(g(data, "attrVO", "attrTextVoList")):
        values = []
        for value in as_list(as_dict(group).get("subAttrTextList")):
            match = _ATTRIBUTE_FRAGMENT_RE.search(as_dict(value).get("attrTextUrl") or "")
            if not match:
                continue
            count = value.get("countFormat")
            values.append({
                "id": match.group(1),
                "name": clean(value.get("attrText")),
                "count": to_int(count.replace(",", "")) if isinstance(count, str) else None,
                "is_selected": match.group(1) in selected,
            })
        if values:
            facets.append({"name": clean(group.get("attrTitle")), "values": values})
    return facets


def _breadcrumbs(data):
    """The category path of a category page, top category first; [] on a keyword search."""
    crumbs = []
    current = clean(g(data, "paramReturnVO", "catalog"))
    for node in as_list(data.get("navigationLine")):
        category_id = _category_id(as_dict(node).get("catalogUrl"))
        if category_id:
            crumbs.append({"id": category_id, "name": clean(node.get("catalogName")),
                           "link": without_fragment(node.get("catalogUrl"))})
    name = clean(data.get("catalogname"))
    if current and name and all(crumb["id"] != current for crumb in crumbs):
        crumbs.append({"id": current, "name": name, "link": refs.category_link(current)})
    return crumbs


def result_page_props(html):
    """A result page's HTML -> the `pageProps` of its __NEXT_DATA__ script
    (its `data` object holds the rows, the totals and the side bar). None
    for a page without the script, or whose script holds no results data:
    a refusal, not an empty list."""
    match = _NEXT_DATA_RE.search(html or "")
    if not match:
        return None
    try:
        props = json.loads(match.group(1))["props"]["pageProps"]
    except (ValueError, KeyError, TypeError):
        return None
    if not isinstance(props, dict) or not isinstance(props.get("data"), dict):
        return None
    return props


def parse_result_page(props, currency=refs.DEFAULT_CURRENCY):
    """A result page's pageProps -> {matched, recommended_only, products,
    total_count, reachable_count, breadcrumbs, categories, attributes,
    brands, related_searches, ship_from_options}.

    `matched` is False when nothing matched: the site then says so
    (isSP "Noresult", zeroResultPage "1") or fills the page with
    "recommended for you" rows that are not results (isLLMZeroSearch, what
    an unknown category answers: `recommended_only`); products is [] and
    total_count 0 then."""
    data = as_dict(props.get("data"))
    matched = not (props.get("isSP") == "Noresult" or data.get("zeroResultPage") == "1"
                   or data.get("isLLMZeroSearch") is True)
    rows = as_list(data.get("totalProducts")) if matched else []
    total = to_int(data.get("productCounts")) if matched else 0
    total = total if total is not None else len(rows)
    # `productCount` is what paging can reach on a keyword or category list
    # ("3000" for a long one, the exact row count for a short one); on a
    # store's list it is the rows of this page, and the total is exact.
    listed = to_int(data.get("productCount"))
    in_store = bool(g(data, "paramReturnVO", "supplierid"))
    return {
        "matched": matched,
        "recommended_only": data.get("isLLMZeroSearch") is True,
        # the category the page is on, by name; also on a page of recommended rows ("" for an unknown id)
        "category_name": clean(data.get("catalogname")) or None,
        "products": [parse_product_row(row, currency) for row in rows if isinstance(row, dict) and row.get("itemcode")],
        "total_count": total,
        "reachable_count": (total if in_store or listed is None else listed) if matched else 0,
        "breadcrumbs": _breadcrumbs(data) if matched else [],
        "categories": [_category_facet(node, clean(g(data, "paramReturnVO", "catalog")))
                       for node in as_list(data.get("cateTreeList")) if isinstance(node, dict)] if matched else [],
        "attributes": _attribute_facets(data) if matched else [],
        "brands": [{"id": clean(brand.get("brandId")), "name": clean(brand.get("brandName")),
                    "image": absolute(brand.get("brandImg"))}
                   for brand in as_list(data.get("brandlist")) if isinstance(brand, dict) and brand.get("brandId")]
                  if matched else [],
        "related_searches": [clean(word.get("keyword")) for word in as_list(data.get("relatedKeywords"))
                             if isinstance(word, dict) and clean(word.get("keyword"))],
        "ship_from_options": sorted(code.lower() for code in as_dict(data.get("fromCountryPanel"))) if matched else [],
    }


def seller_id_of_rows(props, seller_id=None):
    """(store number, seller id) of a store's product page: of its first row
    that is not a theme tile (and that belongs to `seller_id`, when given);
    (None, None) for a page without such a row."""
    for row in as_list(g(props, "data", "totalProducts")):
        if not isinstance(row, dict) or not row.get("supplierSeq") or row.get("themeId"):
            continue
        if seller_id and (clean(row.get("supplierid")) or "").lower() != seller_id:
            continue
        return clean(row.get("supplierSeq")), clean(row.get("supplierid"))
    return None, None


def pagination(page, total_count, page_size):
    """The `pagination` block of a list whose total is exact (reviews)."""
    return {
        "page": page,
        "items_per_page": page_size,
        "total_pages": (total_count + page_size - 1) // page_size if total_count else 0,
        "total_count": total_count,
    }


def listing_pagination(page, result):
    """The `pagination` block of a result page (parse_result_page's result).

    `total_count` is the total the site prints; paging reaches
    `reachable_count` rows at most, and 3,000 whatever the total. A list
    can also end before its count says so (a loose keyword match): the
    page that carries fewer than 40 rows of its own (sponsored rows and
    the theme tile aside) is the last one, so `has_next` is false there. Past the end the site repeats its last
    page."""
    reachable = min(result["reachable_count"], SEARCH_MAX_ROWS)
    total_pages = (reachable + SEARCH_PAGE_SIZE - 1) // SEARCH_PAGE_SIZE
    unsponsored = sum(1 for row in result["products"] if not row["is_sponsored"] and not row["theme"])
    return {
        "page": page,
        "items_per_page": SEARCH_PAGE_SIZE,
        "has_next": page < total_pages and unsponsored >= SEARCH_PAGE_SIZE,
        "total_pages": total_pages,
        "total_count": result["total_count"],
    }


# ---- categories ----------------------------------------------------------------------

def parse_categories(html):
    """The category directory -> [{id, name, link, subcategories: [{id, name, link}]}], in page order."""
    soup = BeautifulSoup(html, "html.parser")

    def entry(anchor):
        link = absolute(anchor.get("href"))
        category_id = _category_id(link)
        if not category_id or "/wholesale/" not in link:
            return None
        return {"id": category_id, "name": clean(anchor.get_text(" ")), "link": without_fragment(link)}

    categories, seen = [], set()
    for block in soup.find_all("dl"):
        head = block.find("dt")
        top = entry(head.find("a")) if head and head.find("a") else None
        if not top or top["id"] in seen:
            continue
        seen.add(top["id"])
        children, child_ids = [], set()
        for item in block.find_all("dd"):
            for anchor in item.find_all("a"):
                child = entry(anchor)
                if child and child["id"] not in child_ids:
                    child_ids.add(child["id"])
                    children.append(child)
        categories.append({**top, "subcategories": children})
    return categories


# ---- reviews -------------------------------------------------------------------------

def parse_review(row, currency=refs.DEFAULT_CURRENCY):
    """One review of the product or store review calls."""
    attach = as_dict(row.get("reviewAttach"))
    reply = as_dict(row.get("reviewResponse"))
    product = as_dict(row.get("product"))
    review = {
        "review_id": str(row["reviewid"]) if row.get("reviewid") is not None else None,
        "rating": to_int(row.get("score")),
        "text": multiline(row.get("content")),
        "created_at": instant_utc(row.get("createddate")),
        "is_default_rating": flag(row.get("defaultReviewState")),
        "helpful_count": to_int(row.get("helpfulcount")),
        "unhelpful_count": to_int(row.get("helplesscount")),
        "images": [absolute(image.get("imgUrl")) for image in as_list(attach.get("imgs"))
                   if isinstance(image, dict) and image.get("imgUrl")],
        "video": absolute(attach.get("videoUrl")),
        "video_thumbnail": absolute(attach.get("videoFirstImgUrl")),
        # the option names are the seller's own words ("Color", "Shipping from"): name / value pairs, not keys
        "variant": [{"name": clean(option.get("attrname")), "value": clean(option.get("attrvalue"))}
                    for option in as_list(row.get("prodAttrs"))
                    if isinstance(option, dict) and clean(option.get("attrname"))],
        "reviewer": {
            "name": clean(row.get("buyerNickname")),
            "level": clean(row.get("buyerlevel")),
            "country": refs.iso_country(row.get("country")),
            "country_name": clean(row.get("countryFullname")),
            "times_bought": clean(row.get("buyTimesText")),
            "is_top_reviewer": flag(row.get("opinionLeaderFlag")),
        },
        "seller_reply": {
            "text": multiline(reply.get("content")),
            "created_at": instant_utc(reply.get("createddate")),
        } if reply.get("content") else None,
    }
    if product:
        item_code = clean(product.get("itemcode"))
        low, high = price_range(product.get("price"), currency)
        was_low, was_high = price_range(product.get("priceBeforeRate"), currency)
        discounted = was_low is not None and (was_low, was_high) != (low, high)
        review["product"] = {
            "product_id": item_code,
            "title": clean(product.get("productName")),
            "link": without_fragment(product.get("prodUrl")) or (refs.product_link(item_code) if item_code else None),
            "image": absolute(product.get("imgUrl")),
            "min_price": low,
            "max_price": high,
            "original_min_price": was_low if discounted else None,
            "original_max_price": was_high if discounted else None,
            "discount_percent": positive(product.get("discount")) if discounted else None,
            "currency": currency,
        }
    return review


def parse_reviews(data, currency=refs.DEFAULT_CURRENCY):
    """A review call's `data` -> (reviews, total count)."""
    data = as_dict(data)
    reviews = [parse_review(row, currency) for row in as_list(data.get("data")) if isinstance(row, dict)]
    return reviews, to_int(data.get("count")) or 0


def parse_review_summary(summary):
    """Review counts by star, the review tags and what the review tabs count; None for an empty summary."""
    summary = as_dict(summary)
    if summary.get("reviewCount") is None:
        return None
    return {
        "rating": positive(summary.get("averageScore")),
        "reviews_count": to_int(summary.get("reviewCount")),
        "stars": {star: to_int(summary.get(f"reviewCount{word}")) or 0
                  for star, word in (("5", "Five"), ("4", "Four"), ("3", "Three"), ("2", "Two"), ("1", "One"))},
        "with_images_count": to_int(summary.get("reviewOfPicCount")),
        "top_reviewers_count": to_int(summary.get("topReviewerCount")),
        "ship_to_reviews_count": to_int(summary.get("shipToCountryCount")),     # reviews by buyers of the ship-to country
        "tags": [{"name": clean(tag.get("tagName")), "count": to_int(tag.get("count"))}
                 for tag in as_list(summary.get("tags")) if isinstance(tag, dict) and clean(tag.get("tagName"))],
        "summary": clean(g(summary, "reviewSummaryVo", "summary")),
    }


# ---- product details -----------------------------------------------------------------

def product_object(html):
    """The product object of a product page's flight data (prodItem, prodPrice, prodSeller, ...); None when the page has none."""
    found = flight.props_with(flight.rows(html), "prodItem", "prodPrice")
    found = [item for item in found if isinstance(item.get("prodItem"), dict)]
    return max(found, key=len) if found else None


def _coupon(coupon, kind):
    return {
        "type": kind,
        "code": clean(coupon.get("couponCode")),
        "discount": money(coupon.get("couponAmount")),
        "min_order_amount": money(coupon.get("minOrderAmount")),
        "starts_at": instant_utc(coupon.get("startDate") or coupon.get("validdayStartDate")),
        "ends_at": instant_utc(coupon.get("endDate") or coupon.get("validdayEndDate")),
        "total_count": capped(coupon.get("totalNumber")),
        "used_count": to_int(coupon.get("usedNumber")),
    }


def _coupon_rows(group):
    """A coupon group's rows: the page writes a group as a list, or as an object with a `resultList`."""
    rows = group.get("resultList") if isinstance(group, dict) else group
    return [row for row in as_list(rows) if isinstance(row, dict)]


def _coupons(block):
    block = as_dict(block)
    coupons = [_coupon(coupon, kind)
               for key, kind in (("sellerCoupon", "store"), ("sellerNewBuyerCoupon", "store_new_buyer"),
                                 ("dhNewBuyerCoupon", "platform_new_buyer"))
               for coupon in _coupon_rows(block.get(key))]
    return [coupon for coupon in coupons if coupon["code"]]


def _price_tiers(price, on_promotion):
    tiers = []
    for row in as_list(as_dict(price).get("itemWholesaleRangeVos")):
        if not isinstance(row, dict):
            continue
        original = money(row.get("originalPrice"))
        deal = money(row.get("promDiscountPrice"))
        current = deal if on_promotion and deal else original
        tiers.append({
            "min_quantity": to_int(row.get("startQty")),
            "max_quantity": capped(row.get("endQty")),
            "price": current,
            "original_price": original if current != original else None,
        })
    return tiers


def _options(attributes):
    options = []
    for attribute in as_list(attributes):
        if not isinstance(attribute, dict):
            continue
        values = [{"id": str(value.get("attrValueId")), "name": clean(value.get("attrValName")),
                   "image": absolute(value.get("pic0x0Url") or value.get("picUrl"))}
                  for value in sorted((v for v in as_list(attribute.get("itemAttrvalList")) if isinstance(v, dict)),
                                      key=lambda v: to_int(v.get("sortVal")) or 0)]
        options.append({"id": str(attribute.get("attrId")), "name": clean(attribute.get("attrName")), "values": values})
    return options


def parse_variants(skus, options):
    """pcsku.do's variants -> [{sku_id, options: {option name: value name}, stock, is_available, purchase_limit}].
    A variant names its values by id in the order of the option list."""
    names = [{value["id"]: value["name"] for value in option["values"]} for option in options]
    variants = []
    for sku in as_list(as_dict(skus).get("itemSkuRelAttr")):
        if not isinstance(sku, dict):
            continue
        chosen = []
        for position, value_id in enumerate(str(sku.get("skuAttrVals") or "").split("_")):
            if position < len(options) and value_id in names[position]:
                chosen.append({"name": options[position]["name"], "value": names[position][value_id]})
        variants.append({
            "sku_id": clean(sku.get("skuId")),
            "options": chosen,
            "stock": to_int(sku.get("inventoryNum")),
            "is_available": sku.get("skuSaleStatus") == 1 and (to_int(sku.get("inventoryNum")) or 0) > 0,
            "promotion_purchase_limit": to_int(sku.get("promoLimitNum")) if sku.get("promoInfo") else None,
        })
    return variants


def _description(encoded):
    """The description's percent-encoded HTML -> (plain text, [picture links])."""
    if not isinstance(encoded, str) or not encoded.strip():
        return None, []
    html = unquote(encoded)
    html = re.sub(r"<(style|script)\b.*?</\1>", " ", html, flags=re.S | re.I)
    images, seen = [], set()
    for source in _IMG_SRC_RE.findall(html):
        link = absolute(source)
        if link and link not in seen:
            seen.add(link)
            images.append(link)
    text = html_to_text(html)
    # a list item that opens with a picture reads as a dash on a line of its own: put it back in front of its text
    return (re.sub(r"(?m)^-\n+(?=\S)", "- ", text) if text else None), images


def _ranking(rank):
    rank = as_dict(rank)
    text = clean(rank.get("content"))
    if not text and not rank.get("rankNum"):
        return None
    match = _ORDINAL_RE.match(str(rank.get("rankNum") or ""))
    return {
        "position": int(match.group(1)) if match else None,
        "list": text,
        "link": absolute(rank.get("linkUrl")),
    }


def _shipping(block):
    way = as_dict(as_dict(block).get("shipCostAndWay"))
    if not way:
        return None
    return {
        "ship_to": refs.iso_country(way.get("countryId")),
        "ship_to_name": clean(way.get("countryName")),
        "ships_from": refs.iso_country(way.get("stockCountryId")),
        "ships_from_name": clean(way.get("stockCountryName")),
        "can_deliver": bool(way.get("canDelivery")),
        "is_free": bool(way.get("isfreeShipping")),
        "cost": money(way.get("shipcost")),
        "currency": clean(way.get("currency")),
        "method": clean(way.get("expressType")),
        "delivery_days_min": to_int(way.get("shipTimeMin")),
        "delivery_days_max": to_int(way.get("shipTimeMax")),
        "processing_days": to_int(way.get("leadingTime")),
        "guaranteed_delivery_days": positive(way.get("promiseDelivery")),
        "money_back_days": positive(way.get("dayMoneyBack")),
    }


def _store_of_product(seller):
    seller = as_dict(seller)
    store_number = clean(seller.get("supplierSeq"))
    layered = as_dict(seller.get("sellerLayeredDto"))
    on_time = num(layered.get("onTimeDeliveryRate"))
    template = as_dict(seller.get("productTemlateDto"))
    business_type = clean(seller.get("businessType"))
    return {
        "id": store_number,
        "seller_id": clean(seller.get("supplierid")),
        "name": clean(seller.get("suppliername")),
        "link": refs.store_link(store_number),
        "logo": absolute(seller.get("sheadImg")),
        "description": clean(seller.get("sheadDesc")),
        "location": clean(seller.get("address")),
        "country": refs.iso_country(seller.get("regRegion")),
        "country_name": clean(seller.get("regRegionName")),
        "opened": year_month(seller.get("createDate")),
        "business_type": business_type if business_type and business_type.strip("-") else None,
        "tier": tier(seller.get("sellerTieringLevel")),
        "is_top_merchant": bool(seller.get("kaSeller")),
        "positive_feedback_percent": percent(seller.get("showpercentum")),
        "transactions_count": to_int(seller.get("cofirmorderAccumulated")),
        "positive_reviews_last_year": to_int(seller.get("positiveLast1Years")),
        "products_count": to_int(seller.get("itemCount")),
        "followers_count": to_int(seller.get("storeFavoriteNum")),
        "on_time_delivery_percent": number(round(on_time * 100, 1)) if on_time is not None and on_time >= 0 else None,
        "return_days": positive(template.get("returnDeadline")),
    }


def parse_company_unshown(ability):
    """What a product page's data says about the seller's company and no page
    prints (config.DHGATE_UNSHOWN_COMPANY_FIELDS); None when the block is empty."""
    ability = as_dict(ability)
    if not ability.get("suppliername") and not ability.get("yearEstablished"):
        return None
    established = clean(ability.get("yearEstablished"))
    match = re.match(r"^([0-9]{4})-([0-9]{1,2})-([0-9]{1,2})$", established or "")
    return {
        "legal_name": clean(ability.get("suppliername")),
        "established_on": f"{match.group(1)}-{int(match.group(2)):02d}-{int(match.group(3)):02d}" if match else None,
        "floor_area_m2": positive(ability.get("companyArea")),
        "employees": clean(ability.get("numberOfEmployees")),
        "province": clean(ability.get("province")),
        "city": clean(ability.get("city")),
        "email": clean(ability.get("ecEmail")),
        "main_categories": [clean(name) for name in as_dict(ability.get("maincatabylist")).values() if clean(name)],
        "has_stock": flag(ability.get("ifStock")),
        "has_export_right": flag(ability.get("ifExportRight")),
    }


def _related_product(row, currency):
    item_code = clean(row.get("itemCode"))
    low, high = price_range(row.get("oPrice") or row.get("price"), currency)
    quantity, _ = _min_order(row.get("minOrder"))
    return {
        "product_id": item_code,
        "title": clean(row.get("title")),
        "link": without_fragment(row.get("url")) or (refs.product_link(item_code) if item_code else None),
        "image": absolute(row.get("img")),
        "min_price": low,
        "max_price": high,
        "currency": currency,
        "unit": clean(row.get("unit")),
        "min_order_quantity": quantity,
        "rating": positive(row.get("stars")),
        "sold_count": scaled_number(row.get("order")),
        "store_name": clean(row.get("sellername")),
    }


def _sold_count(item, seller):
    """How many were sold: the product's own order count, exact
    (`transactionsByGoods`, beside the store's figures), else the one the
    page prints by the title ('1K+' -> 1000; it stops at '5K+'). The
    review block's `transactions` is not it: it counts only the recent
    orders of the Transaction History tab (83 against 8,116 orders and
    "5K+ sold" on 1052498327, 2026-12-05)."""
    exact = to_int(as_dict(seller).get("transactionsByGoods"))
    return exact if exact else scaled_number(item.get("saleNumStr"))


def _related_searches(seo):
    """The page's "Related Keywords" block: its phrases in the page's order, each once."""
    words = []
    for group in as_list(as_dict(seo).get("multDims")):
        for entry in as_list(as_dict(group).get("list")):
            word = clean(as_dict(entry).get("key"))
            if word and word not in words:
                words.append(word)
    return words


def parse_product(html, skus=None, currency=refs.DEFAULT_CURRENCY, ship_to=refs.DEFAULT_SHIP_TO):
    """A product page (and pcsku.do's variants) -> the product; None when the page carries no product object."""
    page = product_object(html)
    if not page:
        return None
    item = as_dict(page.get("prodItem"))
    images = as_dict(page.get("prodImg"))
    price = as_dict(page.get("prodPrice"))
    bounds = as_dict(price.get("maxAndMinPriceVo"))
    description = as_dict(page.get("prodDesc"))
    summary = as_dict(page.get("prodCommentSummary"))
    promo = as_dict(page.get("prodPromoinfoall"))
    sku_block = as_dict(page.get("prodSku"))
    seo = as_dict(page.get("proSeo"))
    item_code = clean(item.get("itemCode")) or clean(page.get("itemCode"))
    currency = clean(page.get("dispCurrency")) or currency

    low, high = money(bounds.get("minBuyerPrice")), money(bounds.get("maxBuyerPrice"))
    deal_low, deal_high = positive(bounds.get("dealMinBuyerPrice")), positive(bounds.get("dealMaxBuyerPrice"))
    on_promotion = deal_low is not None
    rate = num(promo.get("discountRate"))
    options = _options(as_dict(skus).get("itemAttrList") or sku_block.get("itemAttrList"))
    variants = parse_variants(skus, options) if skus else None
    text, description_images = _description(description.get("description"))
    reviews, _ = parse_reviews(page.get("prodComment"), currency)
    category_id = clean(item.get("cateDispId"))
    video = absolute(images.get("videoUrl"))
    canonical = clean(item.get("canonical"))

    return {
        "product_id": item_code,
        "title": clean(item.get("productName")),
        "link": absolute("/" + canonical.lstrip("/")) if canonical else refs.product_link(item_code, clean(item.get("seoName"))),
        "currency": currency,
        "ship_to": refs.iso_country(g(page, "prodShip", "shipCostAndWay", "countryId") or ship_to),
        "min_price": deal_low if on_promotion else low,
        "max_price": deal_high if on_promotion else high,
        "original_min_price": low if on_promotion else None,
        "original_max_price": high if on_promotion else None,
        "discount_percent": positive(bounds.get("discountSum")) if on_promotion else None,
        "price_tiers": _price_tiers(price, on_promotion),
        "promotion": {
            "id": clean(promo.get("promId")),
            "name": clean(promo.get("promName")),
            "discount_percent": round((1 - rate) * 100) if rate and 0 < rate < 1 else None,
            "starts_at": iso_utc(promo.get("promStartDate")),
            "ends_at": iso_utc(promo.get("promEndDate")) or instant_utc(bounds.get("promoEndDate")),
            "purchase_limit": positive(promo.get("promoLimitNum")),
        } if promo.get("promId") else None,
        "coupons": _coupons(page.get("prodCoupons")),
        "unit": clean(item.get("measureName")),
        "unit_plural": clean(item.get("plural")),
        "items_per_lot": to_int(item.get("lots")),
        "min_order_quantity": to_int(item.get("minOrder")),
        "max_order_quantity": capped(item.get("maxSaleQty")),
        "sold_count": _sold_count(item, page.get("prodSeller")),
        "rating": positive(summary.get("averageScore")),
        "reviews_count": to_int(summary.get("reviewCount")),
        "is_available": not item.get("sellerSoldOut") and not page.get("prodOutLineStatus"),
        "is_buyers_pick": flag(item.get("onlyRefund")),
        "is_customizable": bool(item.get("ifCustom")),
        "ranking": _ranking(item.get("rankDto")),
        "category": {"id": category_id, "name": clean(item.get("cateDispName")),
                     "link": without_fragment(description.get("categoryUrl")) or refs.category_link(category_id)},
        "breadcrumbs": [{"id": clean(crumb.get("id")), "name": clean(crumb.get("displayName")),
                         "link": refs.category_link(clean(crumb.get("id")), clean(crumb.get("name")))}
                        for crumb in as_list(seo.get("browseCateList")) if isinstance(crumb, dict) and crumb.get("id")],
        "images": [absolute(image) for image in as_list(images.get("oriImgList")) if absolute(image)],
        "video": {
            "link": video,
            "page_link": absolute(images.get("videoInfoUrl")),
            "duration_seconds": to_int(images.get("videoDuration")),
        } if video else None,
        "specifications": [{"name": clean(row.get("targetName")), "value": clean(row.get("targetValue"))}
                           for row in sorted((r for r in as_list(description.get("arrtlist")) if isinstance(r, dict)),
                                             key=lambda r: to_int(r.get("sortVal")) or 0)
                           if clean(row.get("targetName"))],
        "highlights": [text_ for text_ in (multiline(line) for line in as_list(description.get("shortdesclist"))) if text_],
        "description": text,
        "description_images": description_images,
        "package": {
            "length_cm": positive(item.get("length")),
            "width_cm": positive(item.get("width")),
            "height_cm": positive(item.get("height")),
            "weight_kg": positive(item.get("grossweight")),
        },
        "options": options,
        "variants": variants,
        "variants_count": len(variants) if variants is not None else None,
        "ships_from": [refs.iso_country(code) for code in as_list(sku_block.get("reachableStockCountryList"))
                       if refs.iso_country(code)],
        "shipping": _shipping(page.get("prodShip")),
        "store": _store_of_product(page.get("prodSeller")),
        "reviews_summary": parse_review_summary(summary),
        "reviews": reviews,
        "related_products": [_related_product(row, currency) for row in as_list(page.get("prodOtherProduct"))
                             if isinstance(row, dict) and row.get("itemCode")],
        "related_searches": _related_searches(seo),
        "updated_on": day_first_date(item.get("lastModifyDate")) or iso_date(seo.get("prodUpdateTime")),
    }


def product_company_unshown(html):
    """parse_company_unshown() of a product page; None when the page has no such block."""
    page = product_object(html)
    return parse_company_unshown(page.get("prodSellerAbility")) if page else None


# ---- stores --------------------------------------------------------------------------

def _text(node):
    return clean(node.get_text(" ")) if node is not None else None


def parse_store_ids(html):
    """(store number, seller id) from a store page (its hidden inputs); None for what is absent."""
    soup = BeautifulSoup(html, "html.parser")
    number_input = soup.find("input", id="suppliernumhead")
    seller_input = soup.find("input", id="supplieridhead")
    store_number = clean(number_input.get("value")) if number_input else None
    seller_id = clean(seller_input.get("value")) if seller_input else None
    return store_number, (seller_id.lower() if seller_id else None)


def _unquoted(text):
    """A text without the stray closing quote some store pages leave at its end (`…warmly welcome."`)."""
    if text and text.endswith('"') and text.count('"') % 2 == 1:
        return text[:-1].rstrip() or None
    return text


def parse_store_page(html):
    """A store's home page -> its header: name, logo, feedback, service
    grades, location, opening month, description, popular searches."""
    soup = BeautifulSoup(html, "html.parser")
    store_number, seller_id = parse_store_ids(html)
    info = soup.find(id="storeInfo") or soup
    name_link = info.select_one("h2.seller-name a.sto-name") or info.select_one("a.sto-name")
    logo = info.select_one(".storelogo img")

    feedback, transactions = None, None
    for item in info.select("ul.feedback-info li"):
        label = _text(item) or ""
        anchor = item.find("a")
        if "Positive Feedback" in label and feedback is None:
            feedback = percent(_text(anchor))
        elif "Transactions" in label and transactions is None:
            transactions = to_int((_text(anchor) or "").replace(",", ""))

    grades = {}
    for row in info.select(".seller-rate-list dl"):
        label = (_text(row.find("dt")) or "").rstrip(":").strip().lower()
        if label:
            grades[label] = _text(row.find("dd"))

    # The location box: `China<br/>This store has been open since` + `Mar 2025`, or for a
    # new store `China<br/>04:18 PM Mon Dec 7` (the store's clock) + `Member Nov 2026`.
    location, opened = None, None
    clock = info.find(id="timeWrap")
    if clock is not None:
        spans = clock.find_all("span")
        if len(spans) >= 2:
            first = next((part for part in spans[1].strings if clean(part)), None)
            location = clean(first.split("This store", 1)[0]) if first else None
        opened = year_month(re.sub(r"^\s*Member\s+", "", _text(spans[-1]) or "")) if spans else None

    badges = info.select_one(".seller-identification")
    tier_node = badges.find("span", class_=re.compile(r"^ability-Level")) if badges else None
    description = soup.select_one(".store-desc span") or info.select_one("#bestService div")
    headline = soup.select_one(".store-desc h1.headline") or soup.select_one(".store-desc h1")

    return {
        "store_id": store_number,
        "seller_id": seller_id,
        "name": (clean(name_link.get("title")) or _text(name_link)) if name_link else None,
        "link": refs.store_link(store_number),
        "logo": absolute(logo.get("src")) if logo else None,
        "headline": _text(headline),
        "description": _unquoted(_text(description)),
        "location": location,
        "opened": opened,
        "tier": tier(" ".join(tier_node.get("class") or [])) if tier_node else None,
        "tier_note": clean(tier_node.get("title")) if tier_node else None,
        "positive_feedback_percent": feedback,
        "transactions_count": transactions,
        "on_time_delivery": grades.get("on-time delivery rate"),
        "repurchase_rate": grades.get("repurchase rate"),
        "popular_searches": [text for text in (_text(anchor) for anchor in soup.select(".popular-searches a")) if text],
    }


def parse_store_about(html):
    """A store's About Us page -> {introduction, company_name, business_type, location, established, main_products}."""
    soup = BeautifulSoup(html, "html.parser")
    intro = soup.select_one(".store-introduction h2")
    introduction = None
    if intro is not None:
        more = intro.find(id="AboutMoreCon")
        rest = more.get_text(" ") if more is not None else ""
        if more is not None:
            more.extract()
        head = re.sub(r"\.{3,}\s*$", "", intro.get_text(" ").rstrip())
        introduction = clean(head + rest)
    facts = {}
    for row in soup.select(".basic-information dl"):
        label = (_text(row.find("dt")) or "").rstrip(":").strip().lower()
        if label:
            facts[label] = _text(row.find("dd"))
    products = facts.get("main product(s)/service") or ""
    established = facts.get("year established")
    return {
        "introduction": introduction,
        "company_name": facts.get("company name"),
        "business_type": facts.get("business type"),
        "location": facts.get("location"),
        "established": year_month(established) if established else None,
        "main_products": [item for item in (clean(part) for part in products.split(";")) if item],
    }


_FEEDBACK_PERIODS = ("last_2_months", "last_6_months", "last_12_months", "total")


def _stated(text):
    """A feedback cell's text; None for the "--" the page writes where it has no figure."""
    return None if text is None or not text.strip("- ") else text


def parse_store_feedback(html):
    """A store's feedback page -> {review_score, ratings: {positive / neutral /
    negative: {last_2_months, last_6_months, last_12_months, total}},
    main_industry, service_scores: [{name, score, compared_to_industry,
    ratings_count}]}; None for a page without the tables. A seller id the
    site does not know answers the tables with "--" in every cell: null
    figures."""
    soup = BeautifulSoup(html, "html.parser")
    score_block = soup.select_one(".review-score")
    service_block = soup.select_one(".service-score")
    if score_block is None and service_block is None:
        return None

    review_score, ratings = None, {}
    if score_block is not None:
        review_score = first_int((_text(score_block.select_one(".bt")) or "").split(":", 1)[-1])
        for row in score_block.select("tr"):
            cells = row.find_all("td")
            label = (_text(cells[0]) or "").lower() if cells else ""
            if label in ("positive", "neutral", "negative") and len(cells) >= 5:
                ratings[label] = {period: to_int((_text(cell) or "").replace(",", ""))
                                  for period, cell in zip(_FEEDBACK_PERIODS, cells[1:5])}

    industry, scores = None, []
    if service_block is not None:
        match = re.search(r"Mainly Industry\s*:\s*([^)]+)\)", _text(service_block.select_one(".bt")) or "")
        industry = _stated(clean(match.group(1))) if match else None
        for row in service_block.select("tr"):
            cells = row.find_all("td")
            if len(cells) < 4 or "fbt" in (row.get("class") or []):
                continue
            bar = cells[1].select_one(".jdt")
            scores.append({
                "name": _text(cells[0]),
                "score": num(bar.get("title")) if bar is not None else num((_text(cells[1]) or "").split("/")[0]),
                "compared_to_industry": _stated(_text(cells[2])),
                "ratings_count": to_int((_text(cells[3]) or "").replace(",", "")),
            })
    return {"review_score": review_score, "ratings": ratings or None, "main_industry": industry,
            "service_scores": scores}


def parse_store_business(data, unshown=False):
    """The business licence a store's Business Information page shows; None
    when the site has none for the store. `unshown` adds the authority that
    registered the company, which the page does not print."""
    data = as_dict(data)
    if not any(data.get(key) for key in ("companyname", "creditcode", "legalpersonname", "reglocationen")):
        return None
    business = {
        "company_name": clean(data.get("companyname")),
        "registration_number": clean(data.get("creditcode")),
        "legal_representative": clean(data.get("legalpersonname")),
        "address": clean(data.get("reglocationen")),
        "status": clean(data.get("regstatus")),
    }
    if unshown:
        business["registration_authority"] = clean(data.get("reginstitute"))
    return business


def parse_store_categories(data, store_number=None):
    """storeCategory.do's list -> [{id, name, count, link, subcategories: [...]}]."""
    def entry(node):
        return {
            "id": clean(node.get("categoryId")),
            "name": clean(node.get("categoryName")),
            "count": to_int(node.get("count")),
            "link": without_fragment(node.get("categoryUrl")),
            "subcategories": [entry(child) for child in as_list(node.get("nextcategoryList")) if isinstance(child, dict)],
        }
    return [entry(node) for node in as_list(data) if isinstance(node, dict)]


def parse_store_coupons(data):
    """storePromoInfo.do -> the store's coupons: [{code, discount, min_order_amount, expires_on, total_count, used_count}]."""
    coupons = []
    for coupon in as_list(as_dict(data).get("couponInfos")):
        if not isinstance(coupon, dict) or not coupon.get("couponCode"):
            continue
        coupons.append({
            "code": clean(coupon.get("couponCode")),
            "discount": money(coupon.get("amount")),
            "min_order_amount": money(coupon.get("orderAmo")),
            "expires_on": iso_date(coupon.get("expireDate")),
            "total_count": capped(coupon.get("totalNumber")),
            "used_count": to_int(coupon.get("usedNumber")),
        })
    return coupons


# ---- suggestions ---------------------------------------------------------------------

def parse_suggestions(payload):
    """The suggestion call's answer -> its keywords, in the site's order; [] when nothing matched."""
    return [word for word in (clean(item) for item in as_list(as_dict(payload).get("searchResult"))
                              if isinstance(item, str)) if word]
