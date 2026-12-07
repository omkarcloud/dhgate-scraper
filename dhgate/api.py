"""The /dhgate/* endpoint functions (route_glue's route_table calls them
with the schema's loaded kwargs). Every answer is cached here
(cache.cached_call, keyed on the validated params), so the routes are
registered without a cache of their own.

A store has two ids: the number its links carry and the seller id the
calls behind its pages take. `_store_ids` turns either into both, once per
store (cached for a month).

products/details and stores/details read several surfaces for one answer;
those calls run side by side on a small pool of long-lived workers, each
with its own HTTP session.
"""
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import partial

import config
from cache import cached_call
from dhgate import cache_config as ttl
from dhgate import fetch, parsers, refs
from dhgate.fetch import DhgateNotFound, DhgateUpstreamError
from scraper_utils import fanout

SIDE_WORKERS = 12       # the calls an answer makes beside its first one (6 for a store, 1 for a product)

_side_pool = None
_side_pool_lock = threading.Lock()


def _pool():
    """Long-lived workers for an answer's side calls, so each keeps its own HTTP session between calls."""
    global _side_pool
    with _side_pool_lock:
        if _side_pool is None:
            _side_pool = ThreadPoolExecutor(max_workers=SIDE_WORKERS, thread_name_prefix="dhgate-side")
        return _side_pool


def _reviews_page_size():
    return int(config.DHGATE_REVIEWS_PAGE_SIZE)


def _unshown():
    return bool(config.DHGATE_UNSHOWN_COMPANY_FIELDS)


# ---- result pages ----------------------------------------------------------------------

_FILTERS = ("category", "min_price", "max_price", "max_min_order", "free_shipping", "on_sale", "four_stars_up",
            "buyers_picks", "free_samples", "customizable", "us_local_warehouse", "ship_from", "brand", "attributes")


def _listing(data, **target):
    """One result page for `target` (query / category / seller_id) with the
    caller's page, sort and filters -> (parsed page, pagination). A page
    past the last one is an empty page: the site repeats its last page
    there."""
    page, currency, ship_to = data["page"], data["currency"], data["ship_to"]
    params = refs.search_params(page=page, sort=data["sort"], ship_to=ship_to,
                                **{name: data.get(name) for name in _FILTERS}, **target)
    result = parsers.parse_result_page(fetch.fetch_search(params, currency=currency, ship_to=ship_to), currency)
    paging = parsers.listing_pagination(page, result)
    if page > max(paging["total_pages"], 1):
        result["products"] = []
    return result, paging


def _listing_answer(head, data, result, paging):
    return {
        **head,
        "sort": data["sort"],
        "currency": data["currency"],
        "ship_to": refs.iso_country(data["ship_to"]),
        "products": result["products"],
        "categories": result["categories"],
        "attributes": result["attributes"],
        "brands": result["brands"],
        "ship_from_options": result["ship_from_options"],
        "related_searches": result["related_searches"],
        "pagination": paging,
    }


def _products_search(**data):
    result, paging = _listing(data, query=data["query"])
    return _listing_answer({"query": data["query"], "category_id": data.get("category")}, data, result, paging)


def products_search(**data):
    return cached_call("dhgate.search", data, _products_search, ttl.LISTING_CACHE)


def _categories_products(**data):
    category = data["category"]
    result, paging = _listing(data)
    if result["recommended_only"] and not result["category_name"]:
        # the site knows no such category: it fills the page with "recommended for you" rows
        raise DhgateNotFound(f"category {category} not found")
    # a category of the directory with nothing in it gets the same rows, under its own name: an empty list
    crumbs = result["breadcrumbs"]
    name = (crumbs[-1]["name"] if crumbs and crumbs[-1]["id"] == category else None) or result["category_name"]
    head = {"category": {"id": category, "name": name, "link": refs.category_link(category)}, "breadcrumbs": crumbs}
    return _listing_answer(head, data, result, paging)


def categories_products(**data):
    return cached_call("dhgate.category_products", data, _categories_products, ttl.LISTING_CACHE)


# ---- categories/list -------------------------------------------------------------------

def _categories_list():
    categories = parsers.parse_categories(fetch.fetch_categories())
    if not categories:
        raise DhgateUpstreamError("category directory without categories")
    return {
        "count": len(categories) + sum(len(category["subcategories"]) for category in categories),
        "categories": categories,
    }


def categories_list(**data):
    return cached_call("dhgate.categories", data, _categories_list, ttl.CATEGORIES_CACHE)


# ---- products/details ------------------------------------------------------------------

def _products_details(product, currency, ship_to):
    html, skus = fanout.on_pool_caller_first(_pool(), [
        partial(fetch.fetch_product, product, currency, ship_to),
        # an unknown item code fails on both calls; the page's 410 is the one reported
        fanout.soft(partial(fetch.fetch_skus, product, currency, ship_to), None, (DhgateNotFound,)),
    ])
    record = parsers.parse_product(html, skus, currency, ship_to)
    if not record:
        raise DhgateUpstreamError(f"product {product}: page without product data")
    if _unshown():
        record["company_unshown"] = parsers.product_company_unshown(html)
    return record


def _namespace(name):
    """A cache namespace for an answer the unshown-fields switch changes: rows written while it is on are
    kept apart, so turning it off (or on) takes effect at once and not when the cached rows run out."""
    return name + ".unshown" if _unshown() else name


def products_details(**data):
    return cached_call(_namespace("dhgate.product"), data, _products_details, ttl.PRODUCT_CACHE)


# ---- products/reviews ------------------------------------------------------------------

def _products_reviews(product, page, sort, rating, with_images, top_reviewers, tag):
    size = _reviews_page_size()
    data = fetch.fetch_product_reviews(product, page=page, page_size=size, sort=refs.REVIEW_SORTS[sort],
                                       rating=rating, with_images=with_images, top_reviewers=top_reviewers, tag=tag)
    reviews, total = parsers.parse_reviews(data)
    if not total:
        # the review call answers an unknown item code like a product without
        # reviews, on any page and with any filter; the variants call tells
        # the two apart (DhgateNotFound)
        fetch.fetch_skus(product)
    paging = parsers.pagination(page, total, size)
    if top_reviewers:
        # the site serves its top reviewers' reviews as ONE page of 20, whatever page or size is
        # asked (250 counted and the same 20 on pages 1 to 3 of 1052498327, 2026-12-07)
        reviews = reviews if page == 1 else []
        paging = {**paging, "has_next": False, "total_pages": 1 if total else 0}
    return {
        "product_id": product,
        "link": refs.product_link(product),
        "sort": sort,
        "reviews": reviews,
        "pagination": paging,
    }


def products_reviews(**data):
    return cached_call("dhgate.product_reviews", data, _products_reviews, ttl.REVIEWS_CACHE)


# ---- stores ----------------------------------------------------------------------------

def _lookup_store_ids(store):
    if refs.is_seller_id(store):
        # the seller id is on every product row of the store, beside the store's number
        props = fetch.fetch_search(refs.search_params(seller_id=store))
        number, _ = parsers.seller_id_of_rows(props, store)
        if not number:
            raise DhgateNotFound(f"store {store} not found: no store with products has this seller id")
        return {"store_id": number, "seller_id": store}
    number, seller_id = parsers.parse_store_ids(fetch.fetch_store_about(store))
    if not seller_id:
        raise DhgateUpstreamError(f"store {store}: page without its seller id")
    return {"store_id": number or store, "seller_id": seller_id}


def _store_ids(store):
    """A resolved `store` (number or seller id) -> (store number, seller id)."""
    ids = cached_call("dhgate.store_ids", {"store": store}, _lookup_store_ids, ttl.STORE_IDS_CACHE)
    return ids["store_id"], ids["seller_id"]


def _stores_details(store):
    number = _store_ids(store)[0] if refs.is_seller_id(store) else store
    header = parsers.parse_store_page(fetch.fetch_store_page(number))
    seller_id = header["seller_id"]
    if not seller_id:
        raise DhgateUpstreamError(f"store {number}: page without its seller id")
    about, feedback, business, categories, coupons, summary = fanout.on_pool_caller_first(_pool(), [
        partial(fetch.fetch_store_about, number),
        partial(fetch.fetch_store_feedback, seller_id),
        partial(fetch.fetch_store_business, seller_id, number),
        partial(fetch.fetch_store_categories, number),
        partial(fetch.fetch_store_coupons, seller_id, number),
        partial(fetch.fetch_store_review_summary, seller_id, number),
    ])
    return {
        **header,
        "store_id": header["store_id"] or number,
        "link": refs.store_link(header["store_id"] or number),
        "about": parsers.parse_store_about(about),
        "business_information": parsers.parse_store_business(business, unshown=_unshown()),
        "feedback": parsers.parse_store_feedback(feedback),
        "reviews_summary": parsers.parse_review_summary(summary),
        "coupons": parsers.parse_store_coupons(coupons),
        # null: the site gave no category list (fetch.fetch_store_categories)
        "categories": parsers.parse_store_categories(categories) if categories is not None else None,
    }


def _store_ttl(data, result):
    return ttl.STORE_CACHE if result.get("categories") is not None else ttl.STORE_PARTIAL_CACHE


def stores_details(**data):
    return cached_call(_namespace("dhgate.store"), data, _stores_details, _store_ttl)


def _stores_products(**data):
    number, seller_id = _store_ids(data["store"])
    result, paging = _listing(data, seller_id=seller_id)
    # the site drops a theme tile into the list: another store's product, not one of this store's
    result["products"] = [{key: value for key, value in row.items() if key != "theme"}
                          for row in result["products"] if not row["theme"]]
    head = {"store": {"id": number, "seller_id": seller_id, "link": refs.store_link(number)},
            "category_id": data.get("category")}
    answer = _listing_answer(head, data, result, paging)
    # a store's page has no side bar of its own: no brands, attributes or related searches
    for key in ("attributes", "brands", "related_searches"):
        answer.pop(key)
    return answer


def stores_products(**data):
    return cached_call("dhgate.store_products", data, _stores_products, ttl.LISTING_CACHE)


def _stores_reviews(store, page, currency):
    number, seller_id = _store_ids(store)
    size = _reviews_page_size()
    data = fetch.fetch_store_reviews(seller_id, page=page, page_size=size, store_number=number, currency=currency)
    reviews, total = parsers.parse_reviews(data, currency)
    return {
        "store": {"id": number, "seller_id": seller_id, "link": refs.store_link(number)},
        "reviews": reviews,
        "pagination": parsers.pagination(page, total, size),
    }


def stores_reviews(**data):
    return cached_call("dhgate.store_reviews", data, _stores_reviews, ttl.REVIEWS_CACHE)


# ---- products/suggestions --------------------------------------------------------------

def _products_suggestions(query, language):
    suggestions = parsers.parse_suggestions(fetch.fetch_suggestions(query, language))
    return {"query": query, "language": language, "count": len(suggestions), "suggestions": suggestions}


def products_suggestions(**data):
    return cached_call("dhgate.suggestions", data, _products_suggestions, ttl.SUGGESTIONS_CACHE)
