"""Offline tests for dhgate/parsers.py against the raw captures in
fixtures/ (taken 2026-12-05, untrimmed; the large ones are gzipped), plus
the transport's reading of the site's refusals and "no such thing" answers.

    python -m pytest dhgate/test_parsers.py -q
"""
import gzip
import json
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dhgate import fetch, parsers  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
ISO_INSTANT = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")


def raw(name):
    """A fixture's text; a large capture is stored as <name>.gz."""
    path = os.path.join(FIXTURES, name)
    if os.path.exists(path + ".gz"):
        with gzip.open(path + ".gz", "rt", encoding="utf-8") as f:
            return f.read()
    with open(path, encoding="utf-8") as f:
        return f.read()


def load(name):
    return json.loads(raw(name))


def data(name):
    """The `data` of one of the site's JSON envelopes."""
    return load(name).get("data")


def result_page(name, currency="USD"):
    return parsers.parse_result_page(parsers.result_page_props(raw(name)), currency)


def product(name="product_page.html", skus="product_variants.json", **kwargs):
    return parsers.parse_product(raw(name), data(skus) if skus else None, **kwargs)


def keys_are_snake_case(value, path="", free=()):
    """Every key the parser names is snake_case; `free` lists the dicts keyed by the site's own words."""
    if isinstance(value, dict):
        for key, item in value.items():
            if path.rsplit(".", 1)[-1] not in free:
                assert re.fullmatch(r"[a-z0-9_]+", key), f"{path}.{key}"
            keys_are_snake_case(item, f"{path}.{key}", free)
    elif isinstance(value, list):
        for item in value:
            keys_are_snake_case(item, path, free)


def has_no_link_named_url(value):
    if isinstance(value, dict):
        assert "url" not in value
        for item in value.values():
            has_no_link_named_url(item)
    elif isinstance(value, list):
        for item in value:
            has_no_link_named_url(item)


# ---- small helpers -------------------------------------------------------------------

def test_absolute_links():
    assert parsers.absolute("//img4.dhresource.com/a.jpg") == "https://img4.dhresource.com/a.jpg"
    assert parsers.absolute("/store/22016332") == "https://www.dhgate.com/store/22016332"
    assert parsers.absolute("https://www.dhgate.com/x") == "https://www.dhgate.com/x"
    assert parsers.absolute("") is None
    assert parsers.absolute(None) is None


def test_price_range_reads_the_site_price_text():
    assert parsers.price_range("US $5.97 - 14.68", "USD") == (5.97, 14.68)
    assert parsers.price_range("US $7.74", "USD") == (7.74, 7.74)
    assert parsers.price_range(None, "USD") == (None, None)


def test_capped_reads_the_site_unlimited_figure_as_null():
    assert parsers.capped(99999) is None
    assert parsers.capped(100000) is None
    assert parsers.capped(500) == 500


def test_instants_are_utc():
    assert parsers.instant_utc(1796457600000) == "2026-12-05T08:00:00Z"
    assert parsers.instant_utc("1796457600000") == "2026-12-05T08:00:00Z"
    assert parsers.instant_utc("2026-11-29T16:49:34.000+00:00") == "2026-11-29T16:49:34Z"
    assert parsers.instant_utc("2026-11-29T16:49:34.000+08:00") == "2026-11-29T08:49:34Z"
    assert parsers.instant_utc(None) is None
    assert parsers.instant_utc(0) is None
    assert parsers.instant_utc("November 30, 2026") is None


# ---- result pages --------------------------------------------------------------------

def test_search_page():
    page = result_page("result_page_search.html")
    assert page["matched"] is True and page["recommended_only"] is False
    assert page["total_count"] == 72019
    assert page["reachable_count"] == 3000
    assert len(page["products"]) == 50
    assert sum(1 for row in page["products"] if not row["is_sponsored"]) == 40
    assert page["breadcrumbs"] == []
    assert len(page["categories"]) == 15
    assert len(page["attributes"]) == 8
    assert len(page["brands"]) == 28
    assert len(page["related_searches"]) == 7
    assert page["related_searches"][0] == "cross body phone case"
    assert page["ship_from_options"] == ["cn", "us"]
    keys_are_snake_case(page)
    has_no_link_named_url(page)


def test_search_row():
    row = result_page("result_page_search.html")["products"][0]
    assert row == {
        "product_id": "1127185884",
        "title": row["title"],
        "link": "https://www.dhgate.com/product/designer-lip-gloss-phone-case-for-iphone/1127185884.html",
        "image": row["image"],
        "min_price": 5.97,
        "max_price": 14.68,
        "original_min_price": 16.58,
        "original_max_price": 40.77,
        "discount_percent": 64,
        "currency": "USD",
        "unit": "Piece",
        "min_order_quantity": 1,
        "sold_count": 72,
        "rating": 5.0,
        "reviews_count": 2,
        "positive_reviews_percent": 100,
        "is_free_shipping": False,
        "is_sponsored": True,
        "is_buyers_pick": True,
        "is_customizable": False,
        "is_new_buyer_deal": False,
        "is_us_local_warehouse": False,
        "has_video": False,
        "coupons": [],
        "store_discount": None,
        # the row's promotion clock is the site's (Asia/Shanghai); the answer is UTC
        "promotion": {"id": "19093055", "discount_percent": 64, "starts_at": "2026-12-05T08:00:00Z",
                      "ends_at": "2026-12-08T07:00:00Z", "is_new_buyer_only": False,
                      "lowest_price_in_days": None},
        "theme": None,
        "category_id": "105005002",
        "store": {"id": "21154760", "seller_id": "ff80808165e7d1670166ab8dbe1a5ff1", "name": "fonegears",
                  "link": "https://www.dhgate.com/store/21154760", "positive_feedback_percent": 99.5,
                  "tier": "5", "is_top_merchant": True},
    }
    assert row["title"].startswith("Designer Lip Gloss Phone Case for iPhone")
    assert row["image"].startswith("https://img4.dhresource.com/")


def test_every_search_row_is_complete():
    for name in ("result_page_search.html", "result_page_category.html", "result_page_store.html",
                 "result_page_search_brand.html"):
        for row in result_page(name)["products"]:
            assert row["product_id"].isdigit() and row["title"], name
            assert row["link"].endswith(f"/{row['product_id']}.html")
            assert isinstance(row["min_price"], float) and row["min_price"] <= row["max_price"]
            assert row["store"]["id"].isdigit() and len(row["store"]["seller_id"]) == 32
            if row["promotion"]:
                assert ISO_INSTANT.match(row["promotion"]["ends_at"])
            if row["discount_percent"] is not None:
                assert 0 < row["discount_percent"] < 100
                assert row["original_min_price"] > row["min_price"]


def test_a_row_without_ratings_or_a_promotion_answers_nulls():
    row = result_page("result_page_search_brand.html")["products"][0]
    assert row["rating"] is None and row["reviews_count"] is None and row["sold_count"] is None
    assert row["original_min_price"] is None and row["discount_percent"] is None and row["promotion"] is None
    assert row["has_video"] is True


def test_search_page_in_euros():
    row = result_page("result_page_search_eur.html", "EUR")["products"][0]
    assert (row["currency"], row["min_price"], row["max_price"]) == ("EUR", 5.6, 13.78)
    assert (row["original_min_price"], row["original_max_price"]) == (15.56, 38.27)


def test_a_theme_tile_is_named_and_links_to_its_own_product():
    page = result_page("result_page_search_eur.html", "EUR")
    assert len(page["products"]) == 51            # 40 of the list, 10 sponsored, 1 theme tile
    tiles = [(position, row) for position, row in enumerate(page["products"]) if row["theme"]]
    assert [position for position, _ in tiles] == [12]
    tile = tiles[0][1]
    assert tile["theme"] == {
        "id": "0a5efbe2cfae4e10bc0932a59659dbd6", "name": "Luxury Phone Case",
        "description": "Elegant designer case offering style and protection.",
        "link": "https://www.dhgate.com/sales/market/aitheme01.html?topFloorId=floor_1722496450066"
                "&themeId=0a5efbe2cfae4e10bc0932a59659dbd6&topItemcode=1071745343&searchKey=phone+case"}
    assert tile["product_id"] == "1071745343"
    assert tile["link"] == "https://www.dhgate.com/product/item/1071745343.html"
    assert tile["is_sponsored"] is False
    # the tile is not one of the list's own 40 rows
    assert parsers.listing_pagination(1, page)["has_next"] is True
    without_one = dict(page, products=[row for row in page["products"] if row["is_sponsored"] or row["theme"]]
                       + [row for row in page["products"] if not row["is_sponsored"] and not row["theme"]][:39])
    assert parsers.listing_pagination(1, without_one)["has_next"] is False
    assert all(row["theme"] is None for row in result_page("result_page_search.html")["products"])


def test_search_side_bar():
    page = result_page("result_page_search.html")
    top = page["categories"][0]
    assert (top["id"], top["name"], top["count"], top["is_selected"]) == ("105", "Cell Phones & Accessories", 60372, False)
    assert top["subcategories"][0] == {"id": "105005002", "name": "Cell Phone Cases", "count": 50215,
                                       "is_selected": False, "subcategories": []}
    group = page["attributes"][0]
    assert group["name"] == "Compatible" and len(group["values"]) == 36
    assert group["values"][0] == {"id": "noj4", "name": "for iphone 17", "count": 25670, "is_selected": False}
    brand = page["brands"][0]
    assert (brand["id"], brand["name"]) == ("109105", "yuanchi")
    assert brand["image"].startswith("https://www.dhresource.com/")


def test_selected_attributes_and_category_are_flagged():
    page = result_page("result_page_search_attributes.html")
    assert page["total_count"] == 8367
    selected = [value["id"] for group in page["attributes"] for value in group["values"] if value["is_selected"]]
    assert sorted(selected) == ["noj4", "noj5"]
    # the path names the category once, also where the site's own line already ends on it
    assert [crumb["id"] for crumb in page["breadcrumbs"]] == ["105", "105005", "105005002"]
    leaf = page["categories"][0]["subcategories"][0]["subcategories"][0]
    assert leaf == {"id": "105005002", "name": "Cell Phone Cases", "count": None, "is_selected": True,
                    "subcategories": []}


def test_category_page():
    page = result_page("result_page_category.html")
    assert page["matched"] is True
    assert page["total_count"] == 65337 and page["reachable_count"] == 3000
    assert len(page["products"]) == 40
    crumbs = page["breadcrumbs"]
    assert crumbs[0] == {"id": "105", "name": "Cell Phones & Accessories",
                         "link": "https://www.dhgate.com/wholesale/cell-phones-accessories/c105.html"}
    assert (crumbs[-1]["id"], crumbs[-1]["name"]) == ("105005002", "Cell Phone Cases")
    assert page["related_searches"] == []


def test_an_unknown_category_is_recommended_rows_only():
    page = result_page("result_page_category_unknown.html")
    assert page["matched"] is False and page["recommended_only"] is True
    assert page["products"] == [] and page["total_count"] == 0
    assert parsers.listing_pagination(1, page)["has_next"] is False


def test_no_result_page():
    page = result_page("result_page_no_result.html")
    assert page["matched"] is False and page["recommended_only"] is False
    assert page["products"] == [] and page["total_count"] == 0 and page["reachable_count"] == 0
    assert page["categories"] == [] and page["attributes"] == [] and page["brands"] == []
    assert parsers.listing_pagination(1, page) == {"page": 1, "items_per_page": 40, "has_next": False,
                                                    "total_pages": 0, "total_count": 0}


def test_store_result_page():
    props = parsers.result_page_props(raw("result_page_store.html"))
    page = parsers.parse_result_page(props)
    assert page["total_count"] == 274 and page["reachable_count"] == 274
    assert len(page["products"]) == 40
    assert {row["store"]["id"] for row in page["products"]} == {"22016332"}
    assert parsers.seller_id_of_rows(props) == ("22016332", "8aaacae6919357660191a34f4a997ee9")
    assert parsers.seller_id_of_rows(props, "8aaacae6919357660191a34f4a997ee9")[0] == "22016332"
    assert parsers.seller_id_of_rows(props, "0" * 32) == (None, None)
    row = page["products"][0]
    assert row["is_free_shipping"] is True
    assert row["coupons"][0] == "$2 off $35+"
    assert row["promotion"]["ends_at"] == "2026-12-07T07:59:59Z"
    assert row["promotion"]["lowest_price_in_days"] == 30
    assert parsers.listing_pagination(1, page) == {"page": 1, "items_per_page": 40, "has_next": True,
                                                    "total_pages": 7, "total_count": 274}


def test_a_store_page_past_the_end_has_no_rows():
    props = parsers.result_page_props(raw("result_page_store_past_end.html"))
    page = parsers.parse_result_page(props)
    assert page["products"] == [] and page["total_count"] == 274
    assert parsers.listing_pagination(8, page)["has_next"] is False
    assert parsers.seller_id_of_rows(props) == (None, None)


def test_listing_pagination():
    page = result_page("result_page_search.html")
    assert parsers.listing_pagination(1, page) == {"page": 1, "items_per_page": 40, "has_next": True,
                                                    "total_pages": 75, "total_count": 72019}
    assert parsers.listing_pagination(75, page)["has_next"] is False
    # a list ends where a page carries fewer than 40 unsponsored rows, whatever the count says
    short = dict(page, products=page["products"][:20])
    assert parsers.listing_pagination(3, short)["has_next"] is False
    brand = result_page("result_page_search_brand.html")
    assert parsers.listing_pagination(1, brand) == {"page": 1, "items_per_page": 40, "has_next": True,
                                                     "total_pages": 4, "total_count": 122}


def test_exact_pagination():
    assert parsers.pagination(2, 213, 100) == {"page": 2, "items_per_page": 100, "total_pages": 3, "total_count": 213}
    assert parsers.pagination(1, 0, 100) == {"page": 1, "items_per_page": 100, "total_pages": 0, "total_count": 0}


@pytest.mark.parametrize("html", ["", "<html><body>Access Denied</body></html>",
                                  '<script id="__NEXT_DATA__" type="application/json">{"props":{"pageProps":{}}}</script>',
                                  '<script id="__NEXT_DATA__" type="application/json">not json</script>'])
def test_a_page_without_results_data_is_not_an_empty_list(html):
    assert parsers.result_page_props(html) is None


def test_the_refusal_page_is_not_a_result_page():
    assert parsers.result_page_props(raw("refused_403.html")) is None


# ---- categories ----------------------------------------------------------------------

def test_category_directory():
    categories = parsers.parse_categories(raw("category_directory.html"))
    assert len(categories) == 35
    assert sum(len(category["subcategories"]) for category in categories) == 483
    first = categories[0]
    assert (first["id"], first["name"], first["link"]) == \
        ("014", "Apparel", "https://www.dhgate.com/wholesale/apparel/c014.html")
    assert first["subcategories"][0] == {"id": "014043", "name": "Apparel from Turkey",
                                         "link": "https://www.dhgate.com/wholesale/apparel-from-turkey/c014043.html"}
    ids = [category["id"] for category in categories]
    assert len(set(ids)) == len(ids) and "105" in ids
    assert parsers.parse_categories("<html></html>") == []


# ---- reviews -------------------------------------------------------------------------

def test_product_reviews():
    reviews, total = parsers.parse_reviews(data("product_reviews.json"))
    assert total == 213 and len(reviews) == 10
    assert reviews[0] == {
        "review_id": "472191916",
        "rating": 5,
        "text": "Amazing quality. Super happy with my purchase!",
        "created_at": "2026-11-25T23:35:02Z",
        "is_default_rating": False,
        "helpful_count": 0,
        "unhelpful_count": 0,
        "images": [],
        "video": None,
        "video_thumbnail": None,
        "variant": [{"name": "Compatible", "value": "For iphone16 pro"}, {"name": "Color", "value": "Black Checked"}],
        "reviewer": {"name": "jo***0", "level": "V2", "country": "US", "country_name": "United States",
                     "times_bought": None, "is_top_reviewer": False},
        "seller_reply": None,
    }
    keys_are_snake_case(reviews)
    assert all(ISO_INSTANT.match(review["created_at"]) for review in reviews)
    assert all("product" not in review for review in reviews)


def test_reviews_with_seller_replies_and_pictures():
    reviews, total = parsers.parse_reviews(data("product_reviews_replies.json"))
    assert total == 1487 and len(reviews) == 500
    replied = [review for review in reviews if review["seller_reply"]]
    assert len(replied) == 118
    reply = next(review for review in reviews if review["review_id"] == "263291910")["seller_reply"]
    assert reply == {"text": "thank you very much!! Best Wish Always!!", "created_at": "2023-03-30T04:31:45Z"}
    pictured = [review for review in reviews if review["images"]]
    assert len(pictured) == 19
    assert all(link.startswith("https://") for review in pictured for link in review["images"])
    assert len({review["review_id"] for review in reviews}) == 500
    assert all(1 <= review["rating"] <= 5 for review in reviews)


def test_store_reviews_name_their_product():
    reviews, total = parsers.parse_reviews(data("store_reviews.json"))
    assert total == 899 and len(reviews) == 10
    first = reviews[0]
    assert first["video"].startswith("https://media.dhimgs.com/")
    assert first["video_thumbnail"].startswith("https://media.dhimgs.com/")
    assert first["reviewer"]["is_top_reviewer"] is True
    assert first["variant"] == [{"name": "Options", "value": "38/40/41/S10-42mm Light Brown CH Pattern"}]
    assert first["product"]["product_id"] == "1023282579"
    assert first["product"]["link"].endswith("/1023282579.html")
    assert (first["product"]["min_price"], first["product"]["max_price"], first["product"]["currency"]) == \
        (6.21, 12.74, "USD")
    assert (first["product"]["original_min_price"], first["product"]["original_max_price"],
            first["product"]["discount_percent"]) == (8.17, 16.76, 24)


def test_reviews_with_dates_written_as_iso_times():
    # from 2026-12-07 the review call writes `createddate` as '2026-11-06T14:03:50.000+00:00' (epoch ms before)
    reviews, total = parsers.parse_reviews(data("product_reviews_iso_dates.json"))
    assert total > 1000 and len(reviews) == 10
    assert all(ISO_INSTANT.match(review["created_at"]) for review in reviews)
    replied = [review for review in reviews if review["seller_reply"]]
    assert replied and all(ISO_INSTANT.match(review["seller_reply"]["created_at"]) for review in replied)
    assert replied[0]["seller_reply"]["created_at"] == "2023-03-30T04:31:45Z"


def test_reviews_of_an_unknown_product_are_an_empty_list():
    # api.products_reviews asks the variants call whether the product exists
    assert parsers.parse_reviews(data("product_reviews_unknown.json")) == ([], 0)
    assert parsers.parse_reviews(None) == ([], 0)


def test_review_summary():
    summary = parsers.parse_review_summary(data("store_review_summary.json"))
    assert summary["reviews_count"] == 1012
    assert summary["stars"] == {"5": 956, "4": 29, "3": 23, "2": 2, "1": 2}
    assert sum(summary["stars"].values()) == 1012
    assert summary["with_images_count"] == 19 and summary["top_reviewers_count"] == 55
    assert summary["ship_to_reviews_count"] == 831
    assert summary["tags"][0] == {"name": "Satisfied", "count": 5}
    assert len(summary["tags"]) == 9
    assert parsers.parse_review_summary(None) is None


# ---- product -------------------------------------------------------------------------

def test_product_head():
    record = product()
    assert record["product_id"] == "1073156748"
    assert record["title"].startswith("iPhone Case Designer Phone Cases for iPhone 17 Pro Max")
    assert record["link"].startswith("https://www.dhgate.com/product/") and record["link"].endswith("/1073156748.html")
    assert (record["currency"], record["ship_to"]) == ("USD", "US")
    assert (record["min_price"], record["max_price"]) == (6.59, 13.52)
    assert (record["original_min_price"], record["original_max_price"]) == (8.67, 17.79)
    assert record["discount_percent"] == 24
    assert (record["unit"], record["unit_plural"], record["items_per_lot"]) == ("Piece", "Pieces", 1)
    assert (record["min_order_quantity"], record["max_order_quantity"]) == (1, None)
    assert (record["sold_count"], record["rating"], record["reviews_count"]) == (1016, 5, 213)
    assert record["is_available"] is True and record["is_buyers_pick"] is True and record["is_customizable"] is False
    assert record["updated_on"] == "2026-04-16"
    keys_are_snake_case(record)
    has_no_link_named_url(record)


def test_product_prices_promotion_and_coupons():
    record = product()
    tiers = record["price_tiers"]
    assert len(tiers) == 6
    assert tiers[0] == {"min_quantity": 1, "max_quantity": 1, "price": 13.52, "original_price": 17.79}
    # the site rounds its last tier to 6.60 and prints 6.59 as the lowest price: both are its own figures
    assert tiers[-1] == {"min_quantity": 116, "max_quantity": None, "price": 6.6, "original_price": 8.68}
    assert [tier["min_quantity"] for tier in tiers] == sorted(tier["min_quantity"] for tier in tiers)
    assert record["promotion"] == {"id": "19033716", "name": "Flash Deals", "discount_percent": 24,
                                   "starts_at": "2026-12-01T08:00:00Z", "ends_at": "2026-12-07T07:59:59Z",
                                   "purchase_limit": 9996}
    coupons = record["coupons"]
    assert len(coupons) == 12
    assert [coupon["type"] for coupon in coupons] == ["store"] * 6 + ["store_new_buyer"] * 3 + ["platform_new_buyer"] * 3
    assert coupons[6] == {"type": "store_new_buyer", "code": "X717Q9C0N0LH6JBV189L", "discount": 6,
                          "min_order_amount": 50, "starts_at": "2026-12-01T08:00:00Z",
                          "ends_at": "2026-12-07T07:59:59Z", "total_count": 9999, "used_count": 12}
    assert coupons[-1]["total_count"] is None       # the site writes 999999 for "no cap"
    assert coupons[0] == {"type": "store", "code": "2OP7H4K5YLBR5GXBC6MO", "discount": 5, "min_order_amount": 118,
                          "starts_at": "2026-12-04T07:00:00Z", "ends_at": "2027-01-05T15:59:00Z",
                          "total_count": None, "used_count": 0}
    assert {coupon["type"] for coupon in coupons} <= {"store", "store_new_buyer", "platform_new_buyer"}


def test_product_content():
    record = product()
    assert record["category"] == {"id": "105005002", "name": "Cell Phone Cases",
                                  "link": "https://www.dhgate.com/wholesale/cell-phone-cases/c105005002.html"}
    assert [crumb["id"] for crumb in record["breadcrumbs"]][0] == "105"
    assert len(record["breadcrumbs"]) == 3
    assert len(record["images"]) == 8 and all(link.startswith("https://") for link in record["images"])
    assert record["video"] is None
    assert len(record["specifications"]) == 5
    assert record["specifications"][0] == {"name": "Function", "value": "Dirt-resistant"}
    assert len(record["highlights"]) == 5
    assert record["description"] and "<" not in record["description"][:200]
    assert len(record["description_images"]) == 29
    assert record["package"] == {"length_cm": 18, "width_cm": 12, "height_cm": 5, "weight_kg": 0.08}
    assert record["ranking"] == {"position": 38, "list": "in 7 days Cell Phone Accessories Top Favorites list",
                                 "link": "https://www.dhgate.com/activities/promotion/ranking.html?cateId=105005"}


def test_product_options_and_variants():
    record = product()
    options = record["options"]
    assert [option["name"] for option in options] == ["Color", "Compatible"]
    color = options[0]
    assert (color["id"], color["name"], len(color["values"])) == ("985100", "Color", 12)
    assert color["values"][0]["name"] == "Black Grey" and color["values"][0]["image"].startswith("https://")
    assert record["variants_count"] == 288 == len(record["variants"])
    assert record["variants"][0] == {"sku_id": "1422352009364766762",
                                     "options": [{"name": "Color", "value": "Black Grey"},
                                                 {"name": "Compatible", "value": "For iPhone 17 Pro Max"}],
                                     "stock": 100000, "is_available": True, "promotion_purchase_limit": 9996}
    assert len({variant["sku_id"] for variant in record["variants"]}) == 288


def test_product_without_the_variants_call_answers_null_variants():
    record = product(skus=None)
    assert record["variants"] is None and record["variants_count"] is None
    assert record["options"]            # the options are the page's own


def test_product_shipping_and_store():
    record = product()
    assert record["shipping"] == {
        "ship_to": "US", "ship_to_name": "United States", "ships_from": "CN", "ships_from_name": "China",
        "can_deliver": True, "is_free": True, "cost": 0, "currency": "USD",
        "method": "Seller-Defined STD Logitstics", "delivery_days_min": 10, "delivery_days_max": 20,
        "processing_days": 8, "guaranteed_delivery_days": 15, "money_back_days": 36}
    assert record["ships_from"] == ["CN"]
    store = record["store"]
    assert (store["id"], store["seller_id"], store["name"]) == \
        ("22016332", "8aaacae6919357660191a34f4a997ee9", "designer_watchbands")
    assert store["link"] == "https://www.dhgate.com/store/22016332"
    assert (store["country"], store["country_name"], store["opened"]) == ("CN", "China", "2024-08")
    assert (store["positive_feedback_percent"], store["transactions_count"], store["products_count"]) == (99.6, 806, 274)
    assert (store["followers_count"], store["on_time_delivery_percent"], store["return_days"]) == (200, 97, 7)
    assert store["tier"] == "2" and store["is_top_merchant"] is False


def test_product_reviews_block():
    record = product()
    summary = record["reviews_summary"]
    assert (summary["rating"], summary["reviews_count"]) == (5, 213)
    assert summary["stars"] == {"5": 206, "4": 6, "3": 0, "2": 0, "1": 1}
    assert summary["summary"].startswith("It's a great product!")
    assert len(record["reviews"]) == 20
    assert record["reviews"][0]["review_id"] == "472191916"
    assert record["related_products"] == []
    assert len(record["related_searches"]) == 14
    assert record["related_searches"][0] == "iphone 13 pro max case designer"


def test_sold_count_is_the_product_orders_not_the_recent_transactions():
    # the page prints "(1911 Reviews) | 5K+ sold"; its review block's `transactions` (83) counts only the
    # Transaction History tab; the product's own orders are 8,116, the store's 5,276
    record = product("product_page_recent_transactions.html", skus=None)
    assert record["product_id"] == "1052498327"
    assert (record["sold_count"], record["reviews_count"], record["rating"]) == (8116, 1911, 4.9)
    assert record["store"]["transactions_count"] == 5276
    assert parsers._sold_count({"saleNumStr": "5K+"}, {}) == 5000       # no exact count: the printed one
    assert parsers._sold_count({"saleNumStr": "7"}, {"transactionsByGoods": "7"}) == 7


def test_product_with_a_video_and_no_reviews():
    record = product("product_page_video_no_reviews.html", skus=None)
    assert record["product_id"] == "1137899118"
    assert record["video"]["link"].startswith("https://video.dhimgs.com/")
    assert record["video"]["page_link"] == "https://www.dhgate.com/video/1137899118.html"
    assert record["video"]["duration_seconds"] == 17
    assert record["reviews"] == [] and record["reviews_count"] == 0 and record["rating"] is None
    assert record["promotion"] is None and record["ranking"] is None
    assert record["sold_count"] == 7
    assert record["coupons"][0]["type"] == "store_new_buyer"
    assert record["coupons"][-1]["type"] == "platform_new_buyer"


def test_the_visitor_address_never_reaches_an_answer():
    page = raw("product_page.html")
    assert "visitIp" in page
    assert "203.0.113.7" not in json.dumps(product())
    assert "203.0.113.7" not in json.dumps(parsers.product_company_unshown(page))


def test_company_fields_no_page_shows_are_a_separate_block():
    unshown = parsers.product_company_unshown(raw("product_page.html"))
    assert unshown["established_on"] == "2024-01-22"
    assert (unshown["floor_area_m2"], unshown["employees"]) == (300, "5 - 10 People")
    assert unshown["has_stock"] is True and unshown["has_export_right"] is True
    assert "legal_name" not in json.dumps(product())
    assert "company_unshown" not in product()


def test_the_gone_page_holds_no_product():
    page = raw("product_page_unknown_410.html")
    assert parsers.product_object(page) is None
    assert parsers.parse_product(page) is None
    assert parsers.product_company_unshown(page) is None


# ---- store ---------------------------------------------------------------------------

def test_store_page():
    assert parsers.parse_store_page(raw("store_page.html")) == {
        "store_id": "22016332",
        "seller_id": "8aaacae6919357660191a34f4a997ee9",
        "name": "designer_watchbands",
        "link": "https://www.dhgate.com/store/22016332",
        "logo": parsers.parse_store_page(raw("store_page.html"))["logo"],
        "headline": "We are a professional mobile phone accessory factory",
        "description": parsers.parse_store_page(raw("store_page.html"))["description"],
        "location": "China",
        "opened": "2024-08",
        "tier": "2",
        "tier_note": "I/II/III tiers show underperformance in Sales, Delivery, and Service",
        "positive_feedback_percent": 99.6,
        "transactions_count": 806,
        "on_time_delivery": "Above Average",
        "repurchase_rate": "Below Average",
        "popular_searches": parsers.parse_store_page(raw("store_page.html"))["popular_searches"],
    }
    header = parsers.parse_store_page(raw("store_page.html"))
    assert header["logo"].startswith("https://www.dhresource.com/")
    assert header["description"].startswith("We provide a full range of cell phone accessories")
    assert header["popular_searches"][0] == "apple watch band" and len(header["popular_searches"]) == 3


def test_a_new_store_page_names_its_country_and_joining_month():
    # a store that joined in Nov 2026: its location box holds the store's clock (`China<br/>04:18 PM Mon Dec 7"`)
    # and `Member Nov 2026` in place of `This store has been open since` + `Mar 2025`
    header = parsers.parse_store_page(raw("store_page_new_store.html"))
    assert (header["store_id"], header["name"]) == ("22352133", "Qizhi Jewelry Home")
    assert header["location"] == "China"
    assert header["opened"] == "2026-11"
    assert header["description"].endswith("Retailers, resellers and gift wholesalers are warmly welcome.")
    assert (header["tier"], header["transactions_count"]) == ("0", 5)


def test_store_ids():
    assert parsers.parse_store_ids(raw("store_about.html")) == ("22016332", "8aaacae6919357660191a34f4a997ee9")
    assert parsers.parse_store_ids(raw("store_page.html")) == ("22016332", "8aaacae6919357660191a34f4a997ee9")
    assert parsers.parse_store_ids(raw("store_page_unknown_404.html")) == (None, None)


def test_store_about():
    about = parsers.parse_store_about(raw("store_about.html"))
    assert about["introduction"].startswith("We provide a full range of cell phone accessories")
    assert "..." not in about["introduction"][-5:]
    assert (about["company_name"], about["business_type"]) == (None, None)
    assert (about["location"], about["established"]) == ("China", "2024-08")
    assert about["main_products"][0] == "phone case" and len(about["main_products"]) == 10


def test_store_feedback():
    feedback = parsers.parse_store_feedback(raw("store_feedback.html"))
    assert feedback["review_score"] == 676
    assert feedback["ratings"] == {
        "positive": {"last_2_months": 43, "last_6_months": 152, "last_12_months": 483, "total": 692},
        "neutral": {"last_2_months": 0, "last_6_months": 1, "last_12_months": 5, "total": 10},
        "negative": {"last_2_months": 0, "last_6_months": 0, "last_12_months": 2, "total": 3},
    }
    assert feedback["main_industry"] == "Cell Phones & Accessories"
    assert len(feedback["service_scores"]) == 4
    assert feedback["service_scores"][0] == {"name": "Items as described", "score": 5.0,
                                             "compared_to_industry": "Above Average", "ratings_count": 705}


def test_feedback_of_an_unknown_seller_id_is_nulls_not_dashes():
    feedback = parsers.parse_store_feedback(raw("store_feedback_unknown.html"))
    assert feedback["review_score"] is None and feedback["main_industry"] is None
    assert all(count is None for period in feedback["ratings"].values() for count in period.values())
    assert all(score["score"] is None and score["compared_to_industry"] is None and score["ratings_count"] is None
               for score in feedback["service_scores"])
    assert parsers.parse_store_feedback("<html><body></body></html>") is None


def test_store_business_information():
    business = parsers.parse_store_business(data("store_business.json"))
    assert business == {
        "company_name": "Hongsheng Electronic Digital (Guangzhou) Co., Ltd.",
        "registration_number": "91440105MADA05A74A",
        "legal_representative": "Su Jinxia",
        "address": "57 Nanhua West Road, Haizhu District, Guangzhou",
        "status": "Enterprises in operation (open for business)",
    }
    with_unshown = parsers.parse_store_business(data("store_business.json"), unshown=True)
    assert with_unshown["registration_authority"] == \
        "Guangzhou Haizhu District Market Supervision and Administration Bureau"
    assert parsers.parse_store_business(data("store_business_unknown.json")) is None
    assert parsers.parse_store_business(None) is None


def test_store_categories():
    categories = parsers.parse_store_categories(data("store_categories.json"))
    assert len(categories) == 1
    top = categories[0]
    assert (top["id"], top["name"], top["count"], top["link"]) == ("105", "Cell Phones & Accessories", 275, None)
    assert len(top["subcategories"]) == 3
    sub = top["subcategories"][0]
    assert (sub["id"], sub["name"], sub["count"]) == ("105012", "Wearable Technology", 176)
    assert sub["link"].startswith("https://www.dhgate.com/store/category/wearable-technology/22016332-c105012")
    assert parsers.parse_store_categories(data("store_categories_empty.json")) == []


def test_store_coupons():
    coupons = parsers.parse_store_coupons(data("store_coupons.json"))
    assert len(coupons) == 15
    assert coupons[0] == {"code": "5PH8DJBELVAVKY9JZEQH", "discount": 100, "min_order_amount": 9900,
                          "expires_on": "2027-01-05", "total_count": None, "used_count": 0}
    assert all(coupon["discount"] < coupon["min_order_amount"] for coupon in coupons)
    assert parsers.parse_store_coupons(None) == []
    assert parsers.parse_store_coupons({"couponInfos": None}) == []


# ---- suggestions ---------------------------------------------------------------------

def test_suggestions():
    suggestions = parsers.parse_suggestions(load("suggestions.json"))
    assert len(suggestions) == 10 and suggestions[0] == "phone case designer"
    assert parsers.parse_suggestions(load("suggestions_none.json")) == []
    assert parsers.parse_suggestions(None) == []


# ---- transport: refusals and "no such thing" -----------------------------------------

class _Answer:
    def __init__(self, status_code, text=""):
        self.status_code = status_code
        self.text = text
        self.headers = {}


def test_the_403_page_is_a_block():
    with pytest.raises(fetch.DhgateBlocked):
        fetch._classify(_Answer(403, raw("refused_403.html")), "page")


def test_a_404_is_not_found_and_a_5xx_is_retryable():
    with pytest.raises(fetch.DhgateNotFound):
        fetch._classify(_Answer(404, raw("store_page_unknown_404.html")), "store")
    with pytest.raises(fetch.DhgateUpstreamError):
        fetch._classify(_Answer(502), "page")
    assert fetch._classify(_Answer(200, "ok"), "page") == "ok"


def test_the_variants_call_of_an_unknown_product_is_not_found():
    with pytest.raises(fetch.DhgateNotFound):
        fetch._data("variants", missing=fetch.NO_PRODUCT_STATE)(raw("product_variants_unknown.json"))
    # without a "no such record" state named, an odd state is a retryable failure
    with pytest.raises(fetch.DhgateUpstreamError):
        fetch._data("variants")(raw("product_variants_unknown.json"))


def test_a_json_call_answers_its_data():
    business = fetch._data("business")(raw("store_business.json"))
    assert business["companyname"] == "Hongsheng Electronic Digital (Guangzhou) Co., Ltd."
    assert fetch._data("categories")(raw("store_categories_empty.json")) == []


def test_a_json_call_that_answers_a_page_is_a_block():
    with pytest.raises(fetch.DhgateBlocked):
        fetch._json("reviews")(raw("refused_403.html"))
    with pytest.raises(fetch.DhgateBlocked):
        fetch._data("reviews")(raw("refused_403.html"))


def test_the_site_error_page_is_not_found():
    with pytest.raises(fetch.DhgateNotFound):
        fetch._page("store")("<html><head><title>error - DHgate.com</title></head><body></body></html>")
    assert fetch._page("store")(raw("store_page.html")).startswith("<")


@pytest.mark.parametrize("change", [{}, {"rating": 5}, {"with_images": True}, {"tag": "nice case"}, {"page": 2}])
def test_reviews_of_an_unknown_product_are_not_found_on_any_page_and_filter(monkeypatch, change):
    from dhgate import api

    def no_such_product(item_code, *args, **kwargs):
        raise fetch.DhgateNotFound(f"product {item_code} variants not found")
    monkeypatch.setattr(fetch, "fetch_product_reviews", lambda *args, **kwargs: data("product_reviews_unknown.json"))
    monkeypatch.setattr(fetch, "fetch_skus", no_such_product)
    query = {"product": "9999999999", "page": 1, "sort": "default", "rating": None, "with_images": None,
             "top_reviewers": None, "tag": None}
    with pytest.raises(fetch.DhgateNotFound):
        api._products_reviews(**dict(query, **change))
    # a product the variants call knows, with no review that passes: an empty page
    monkeypatch.setattr(fetch, "fetch_skus", lambda *args, **kwargs: data("product_variants.json"))
    answer = api._products_reviews(**dict(query, **change))
    assert answer["reviews"] == [] and answer["pagination"]["total_count"] == 0


def test_answers_with_the_unshown_company_fields_are_cached_apart(monkeypatch):
    import config
    from dhgate import api
    monkeypatch.setattr(config, "DHGATE_UNSHOWN_COMPANY_FIELDS", False)
    assert api._namespace("dhgate.product") == "dhgate.product"
    monkeypatch.setattr(config, "DHGATE_UNSHOWN_COMPANY_FIELDS", True)
    assert api._namespace("dhgate.product") != "dhgate.product"
    assert api._namespace("dhgate.store") != "dhgate.store"


def test_error_classes_carry_the_right_status():
    assert issubclass(fetch.DhgateBlocked, fetch.DhgateUpstreamError)
    assert not issubclass(fetch.DhgateNotFound, fetch.DhgateUpstreamError)
    assert not issubclass(fetch.DhgateBadRequest, fetch.DhgateUpstreamError)
