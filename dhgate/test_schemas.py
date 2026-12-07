"""Offline tests for the /dhgate/* request schemas, the reference resolvers
and the result page's query.

    python -m pytest dhgate/test_schemas.py -q
"""
import os
import sys

import pytest
from marshmallow import ValidationError

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dhgate import refs, schemas  # noqa: E402
from schema_fields import load_query  # noqa: E402

PRODUCT_LINK = "https://www.dhgate.com/product/iphone-case-designer-phone-cases-for-iphone/1073156748.html"
STORE_LINK = "https://www.dhgate.com/store/22016332"
SELLER_ID = "8aaacae6919357660191a34f4a997ee9"
CATEGORY_LINK = "https://www.dhgate.com/wholesale/cell-phone-cases/c105005002.html"
ATTRIBUTE_LINK = "https://www.dhgate.com/wholesale-refine/for-iphone-17-cell-phone-cases/s105005002-noj4-noj5.html"


def errors(schema, query):
    with pytest.raises(ValidationError) as e:
        schema().load(query)
    return e.value.normalized_messages()


# ---- refs: one param, id or link -------------------------------------------------------

@pytest.mark.parametrize("value, expected", [
    ("1073156748", "1073156748"),
    (" 1073156748 ", "1073156748"),
    (PRODUCT_LINK, "1073156748"),
    (PRODUCT_LINK + "?f=bm%7c1073156748#s1-0-1", "1073156748"),
    ("www.dhgate.com/product/x/1073156748.html", "1073156748"),
    ("https://m.dhgate.com/product/x/404047032.html", "404047032"),
    ("https://es.dhgate.com/product/x/404047032.html", "404047032"),
])
def test_resolve_product(value, expected):
    assert refs.resolve_product(value) == expected


@pytest.mark.parametrize("value", [
    "", "abc", "12345", "1234567890123", STORE_LINK, CATEGORY_LINK,
    "https://www.example.com/product/x/1073156748.html",
    "https://www.dhgate.com.example.com/product/x/1073156748.html",
])
def test_resolve_product_refuses(value):
    with pytest.raises(ValueError):
        refs.resolve_product(value)


@pytest.mark.parametrize("value, expected", [
    ("22016332", "22016332"),
    (SELLER_ID, SELLER_ID),
    (SELLER_ID.upper(), SELLER_ID),
    (STORE_LINK, "22016332"),
    (STORE_LINK + "?dspm=pcen.pd.store", "22016332"),
    ("https://www.dhgate.com/store/about-us/22016332.html", "22016332"),
    ("https://www.dhgate.com/store/category/wearable-technology/22016332-c105012.html", "22016332"),
    (f"https://www.dhgate.com/seller-feedback/sellerscore1-{SELLER_ID}.html", SELLER_ID),
    (f"https://www.dhgate.com/wholesale/search.do?supplierid={SELLER_ID}", SELLER_ID),
])
def test_resolve_store(value, expected):
    assert refs.resolve_store(value) == expected


@pytest.mark.parametrize("value", ["", "abc", "123", PRODUCT_LINK, "https://www.example.com/store/22016332",
                                   SELLER_ID[:-1], "https://www.dhgate.com/"])
def test_resolve_store_refuses(value):
    with pytest.raises(ValueError):
        refs.resolve_store(value)


def test_is_seller_id():
    assert refs.is_seller_id(SELLER_ID) is True
    assert refs.is_seller_id("22016332") is False
    assert refs.is_seller_id(None) is False


@pytest.mark.parametrize("value, expected", [
    ("105005002", "105005002"),
    ("014", "014"),
    (CATEGORY_LINK, "105005002"),
    (ATTRIBUTE_LINK, "105005002"),
    ("https://www.dhgate.com/wholesale/search.do?act=search&catalog=105005", "105005"),
])
def test_resolve_category(value, expected):
    assert refs.resolve_category(value) == expected


@pytest.mark.parametrize("value", ["", "phones", "12", PRODUCT_LINK, "https://www.example.com/wholesale/x/c105.html"])
def test_resolve_category_refuses(value):
    with pytest.raises(ValueError):
        refs.resolve_category(value)


@pytest.mark.parametrize("value, expected", [
    ("noj4", "noj4"),
    ("noj4,noj5", "noj4-noj5"),
    (" NOJ4 , noj5 , noj4 ", "noj4-noj5"),
    ("noj4 noj5", "noj4-noj5"),
    (ATTRIBUTE_LINK, "noj4-noj5"),
])
def test_resolve_attributes(value, expected):
    assert refs.resolve_attributes(value) == expected


@pytest.mark.parametrize("value", ["", ",", "no-j4", "x", "noj4;drop", CATEGORY_LINK,
                                   ",".join(f"a{i:03d}" for i in range(11))])
def test_resolve_attributes_refuses(value):
    with pytest.raises(ValueError):
        refs.resolve_attributes(value)


def test_attribute_link_parts():
    assert refs.attributes_link_parts(ATTRIBUTE_LINK) == ("105005002", ["noj4", "noj5"])
    assert refs.attributes_link_parts("noj4,noj5") is None


def test_resolve_brand():
    assert refs.resolve_brand(" 109105 ") == "109105"
    for value in ("", "apple", "109105x"):
        with pytest.raises(ValueError):
            refs.resolve_brand(value)


def test_resolve_currency():
    assert refs.resolve_currency("eur") == "EUR"
    assert refs.resolve_currency(" USD ") == "USD"
    for value in ("", "XYZ", "euro", "BTC"):
        with pytest.raises(ValueError):
            refs.resolve_currency(value)
    assert len(refs.CURRENCIES) == 52
    with pytest.raises(ValueError):
        refs.resolve_currency("PEN")        # the site's own result rows lose the price in it


def test_resolve_ship_to_takes_iso_codes_and_answers_the_site_codes():
    assert refs.resolve_ship_to("us") == "US"
    assert refs.resolve_ship_to("GB") == "UK"       # the site's own code for the United Kingdom
    assert refs.resolve_ship_to("uk") == "UK"
    assert refs.resolve_ship_to("XK") == "KV"
    for value in ("", "USA", "ZZ", "1"):
        with pytest.raises(ValueError):
            refs.resolve_ship_to(value)


def test_iso_country():
    assert refs.iso_country("UK") == "GB"
    assert refs.iso_country("us") == "US"
    assert refs.iso_country("KV") == "XK"
    assert refs.iso_country("") is None and refs.iso_country(None) is None


def test_links_out():
    assert refs.product_link("1073156748") == "https://www.dhgate.com/product/item/1073156748.html"
    assert refs.product_link("1073156748", "a-case") == "https://www.dhgate.com/product/a-case/1073156748.html"
    assert refs.resolve_product(refs.product_link("1073156748")) == "1073156748"
    assert refs.store_link("22016332") == STORE_LINK
    assert refs.store_link(None) is None
    assert refs.resolve_store(refs.store_about_link("22016332")) == "22016332"
    assert refs.resolve_store(refs.store_feedback_link(SELLER_ID)) == SELLER_ID
    assert refs.resolve_category(refs.category_link("105005002")) == "105005002"
    assert refs.category_link(None) is None


# ---- the result page's query -----------------------------------------------------------

def test_price_band_is_written_like_the_page_price_box():
    assert refs.price_band(5, 10) == "5,10"
    assert refs.price_band(None, 3) == "0,3"
    assert refs.price_band(20, None) == "20"
    assert refs.price_band(2.5, 7.25) == "2.5,7.25"
    assert refs.price_band(None, None) is None
    # never an exponent, never cut to six digits
    assert refs.price_band(None, 1000000) == "0,1000000"
    assert refs.price_band(0, 123456.78) == "0,123456.78"
    assert refs.price_band(0.5, None) == "0.5"


def test_search_params_defaults():
    assert refs.search_params(query="phone case") == {"act": "search", "searchkey": "phone case", "shipcountry": "us"}
    assert refs.search_params(category="105005002") == {"act": "search", "catalog": "105005002", "shipcountry": "us"}
    assert refs.search_params(seller_id=SELLER_ID) == {"act": "search", "supplierid": SELLER_ID, "shipcountry": "us"}


def test_search_params_pages_count_from_zero():
    assert "pageNum" not in refs.search_params(query="x", page=1)
    assert refs.search_params(query="x", page=2)["pageNum"] == 1
    assert refs.search_params(query="x", page=75)["pageNum"] == 74


@pytest.mark.parametrize("sort, expected", [
    ("best_selling", ("recentlysold", "down")),
    ("price_low_to_high", ("price", "up")),
    ("price_high_to_low", ("price", "down")),
    ("newest", ("operatedate", "down")),
    ("top_rated", ("reviewavgscore", "down")),
])
def test_search_params_sorts(sort, expected):
    params = refs.search_params(query="x", sort=sort)
    assert (params["sinfo"], params["stype"]) == expected


def test_search_params_filters():
    params = refs.search_params(query="x", category="105005002", min_price=5, max_price=10, max_min_order=2,
                                free_shipping=True, on_sale=True, four_stars_up=True, buyers_picks=True,
                                free_samples=True, customizable=True, ship_from="cn", ship_to="UK",
                                brand="109105", attributes="noj4-noj5")
    assert params == {
        "act": "search", "searchkey": "x", "catalog": "105005002", "ftype": "price", "finfo": "5,10",
        "minorder": 2, "freeshipping": 1, "ispromotion": 1, "reviewScore": 1, "onlyRefund": 1,
        "freeSamplesOnly": 1, "customizable": 1, "inventoryLocation": "cn", "brandid": "109105",
        "at": "noj4-noj5", "shipcountry": "uk",
    }
    local = refs.search_params(query="x", us_local_warehouse=True, ship_from="cn")
    assert (local["usLocalWarehouse"], local["inventoryLocation"]) == (1, "us")
    assert "sinfo" not in params and "stype" not in params


# ---- schemas ---------------------------------------------------------------------------

def test_search_defaults():
    data, error = load_query(schemas.ProductsSearchSchema, {"query": "  phone   case "})
    assert error is None
    assert data == {
        "query": "phone case", "category": None, "brand": None, "attributes": None, "page": 1,
        "sort": "best_match", "min_price": None, "max_price": None, "max_min_order": None,
        "free_shipping": None, "on_sale": None, "four_stars_up": None, "buyers_picks": None,
        "free_samples": None, "customizable": None, "us_local_warehouse": None, "ship_from": None,
        "currency": "USD", "ship_to": "US",
    }


def test_search_takes_every_filter():
    data, error = load_query(schemas.ProductsSearchSchema, {
        "query": "phone case", "category": CATEGORY_LINK, "brand": "109105", "attributes": "noj4,noj5",
        "page": "3", "sort": "price_low_to_high", "min_price": "5", "max_price": "10.5", "max_min_order": "2",
        "free_shipping": "true", "on_sale": "1", "four_stars_up": "true", "buyers_picks": "true",
        "free_samples": "true", "customizable": "true", "us_local_warehouse": "true", "ship_from": "us",
        "currency": "eur", "ship_to": "gb"})
    assert error is None
    assert (data["category"], data["brand"], data["attributes"]) == ("105005002", "109105", "noj4-noj5")
    assert (data["page"], data["sort"], data["min_price"], data["max_price"]) == (3, "price_low_to_high", 5, 10.5)
    assert (data["currency"], data["ship_to"], data["ship_from"]) == ("EUR", "UK", "us")
    assert all(data[name] is True for name in ("free_shipping", "on_sale", "four_stars_up", "buyers_picks",
                                               "free_samples", "customizable", "us_local_warehouse"))


def test_search_needs_a_query():
    assert "query" in errors(schemas.ProductsSearchSchema, {})
    assert "query" in errors(schemas.ProductsSearchSchema, {"query": "   "})


@pytest.mark.parametrize("field, value", [
    ("sort", "cheapest"),
    ("ship_from", "de"),
    ("currency", "XYZ"),
    ("ship_to", "ZZ"),
    ("page", "0"),
    ("page", "76"),
    ("page", "two"),
    ("min_price", "-1"),
    ("max_price", "cheap"),
    ("max_min_order", "0"),
    ("free_shipping", "maybe"),
    ("brand", "apple"),
    ("category", "phones"),
    ("category", "https://www.example.com/c105.html"),
])
def test_a_value_the_site_does_not_know_is_a_400(field, value):
    assert field in errors(schemas.ProductsSearchSchema, {"query": "phone case", field: value})


def test_an_unknown_param_is_a_400():
    assert "colour" in errors(schemas.ProductsSearchSchema, {"query": "phone case", "colour": "red"})


def test_min_price_above_max_price_is_a_400():
    assert "min_price" in errors(schemas.ProductsSearchSchema, {"query": "x", "min_price": "10", "max_price": "5"})
    data, error = load_query(schemas.ProductsSearchSchema, {"query": "x", "min_price": "5", "max_price": "5"})
    assert error is None and (data["min_price"], data["max_price"]) == (5, 5)


def test_attributes_need_their_category():
    assert "attributes" in errors(schemas.ProductsSearchSchema, {"query": "x", "attributes": "noj4"})
    assert "attributes" in errors(schemas.ProductsSearchSchema, {"query": "x", "category": "105005002",
                                                                 "attributes": "no-j4"})
    data, error = load_query(schemas.ProductsSearchSchema, {"query": "x", "category": "105005002",
                                                            "attributes": "noj4"})
    assert error is None and data["attributes"] == "noj4"


def test_an_attribute_link_names_its_category():
    data, error = load_query(schemas.ProductsSearchSchema, {"query": "x", "attributes": ATTRIBUTE_LINK})
    assert error is None
    assert (data["category"], data["attributes"]) == ("105005002", "noj4-noj5")
    data, error = load_query(schemas.CategoryProductsSchema, {"attributes": ATTRIBUTE_LINK})
    assert error is None and data["category"] == "105005002"


def test_category_products():
    data, error = load_query(schemas.CategoryProductsSchema, {"category": CATEGORY_LINK, "page": "2"})
    assert error is None
    assert (data["category"], data["page"], data["sort"]) == ("105005002", 2, "best_match")
    assert "query" not in data
    assert "category" in errors(schemas.CategoryProductsSchema, {})
    assert "query" in errors(schemas.CategoryProductsSchema, {"category": "105", "query": "case"})


def test_categories_list_takes_no_params():
    assert load_query(schemas.CategoriesListSchema, {}) == ({}, None)
    assert "page" in errors(schemas.CategoriesListSchema, {"page": "2"})


def test_product_details():
    data, error = load_query(schemas.ProductDetailsSchema, {"product": PRODUCT_LINK})
    assert error is None
    assert data == {"product": "1073156748", "currency": "USD", "ship_to": "US"}
    data, _ = load_query(schemas.ProductDetailsSchema, {"product": "1073156748", "currency": "gbp", "ship_to": "de"})
    assert (data["currency"], data["ship_to"]) == ("GBP", "DE")
    assert "product" in errors(schemas.ProductDetailsSchema, {})
    assert "product" in errors(schemas.ProductDetailsSchema, {"product": STORE_LINK})
    assert "product_id" in errors(schemas.ProductDetailsSchema, {"product": "1073156748", "product_id": "1"})


def test_product_reviews():
    data, error = load_query(schemas.ProductReviewsSchema, {"product": "1073156748"})
    assert error is None
    assert data == {"product": "1073156748", "page": 1, "sort": "default", "rating": None,
                    "with_images": None, "top_reviewers": None, "tag": None}
    data, error = load_query(schemas.ProductReviewsSchema, {
        "product": PRODUCT_LINK, "page": "4", "sort": "newest", "rating": "5", "with_images": "true",
        "top_reviewers": "true", "tag": "  nice  case "})
    assert error is None
    assert (data["page"], data["sort"], data["rating"], data["tag"]) == (4, "newest", 5, "nice case")


@pytest.mark.parametrize("field, value", [
    ("sort", "oldest"), ("rating", "0"), ("rating", "6"), ("rating", "good"), ("page", "1001"),
    ("with_images", "some"), ("tag", "x" * 61),
])
def test_product_reviews_refuses(field, value):
    assert field in errors(schemas.ProductReviewsSchema, {"product": "1073156748", field: value})


def test_store():
    for value, expected in ((STORE_LINK, "22016332"), ("22016332", "22016332"), (SELLER_ID.upper(), SELLER_ID)):
        data, error = load_query(schemas.StoreSchema, {"store": value})
        assert error is None and data == {"store": expected}
    assert "store" in errors(schemas.StoreSchema, {})
    assert "store" in errors(schemas.StoreSchema, {"store": PRODUCT_LINK})


def test_store_products():
    data, error = load_query(schemas.StoreProductsSchema, {"store": STORE_LINK, "category": "105012",
                                                           "sort": "newest", "page": "2", "max_price": "20"})
    assert error is None
    assert (data["store"], data["category"], data["sort"], data["page"], data["max_price"]) == \
        ("22016332", "105012", "newest", 2, 20)
    # a store's list has no brand or attribute filter
    assert "brand" in errors(schemas.StoreProductsSchema, {"store": "22016332", "brand": "109105"})
    assert "attributes" in errors(schemas.StoreProductsSchema, {"store": "22016332", "attributes": "noj4"})
    assert "query" in errors(schemas.StoreProductsSchema, {"store": "22016332", "query": "strap"})
    assert "sort" in errors(schemas.StoreProductsSchema, {"store": "22016332", "sort": "random"})


def test_store_reviews():
    data, error = load_query(schemas.StoreReviewsSchema, {"store": "22016332"})
    assert error is None and data == {"store": "22016332", "page": 1, "currency": "USD"}
    assert "page" in errors(schemas.StoreReviewsSchema, {"store": "22016332", "page": "0"})
    assert "sort" in errors(schemas.StoreReviewsSchema, {"store": "22016332", "sort": "newest"})


def test_suggestions():
    data, error = load_query(schemas.SuggestionsSchema, {"query": "phone"})
    assert error is None and data == {"query": "phone", "language": "en"}
    data, _ = load_query(schemas.SuggestionsSchema, {"query": "funda", "language": "es"})
    assert data["language"] == "es"
    assert "language" in errors(schemas.SuggestionsSchema, {"query": "phone", "language": "ko"})
    assert "query" in errors(schemas.SuggestionsSchema, {})
    assert "query" in errors(schemas.SuggestionsSchema, {"query": "x" * 101})


REQUIRED = {"query": "phone case", "product": "1073156748", "store": "22016332", "category": "105005002"}
ALL_SCHEMAS = [schemas.ProductsSearchSchema, schemas.CategoryProductsSchema, schemas.CategoriesListSchema,
               schemas.ProductDetailsSchema, schemas.ProductReviewsSchema, schemas.StoreSchema,
               schemas.StoreProductsSchema, schemas.StoreReviewsSchema, schemas.SuggestionsSchema]


@pytest.mark.parametrize("schema_cls", ALL_SCHEMAS, ids=lambda c: c.__name__)
def test_an_empty_optional_param_is_the_absent_param(schema_cls):
    # a form that sends every field: `sort=` on products/reviews was a 500, `currency=` answered a null currency
    fields = {field.data_key or name: field for name, field in schema_cls().fields.items()}
    base = {key: REQUIRED[key] for key, field in fields.items() if field.required}
    expected, error = load_query(schema_cls, base)
    assert error is None
    for key, field in fields.items():
        data, error = load_query(schema_cls, dict(base, **{key: ""}))
        if field.required:
            assert data is None and key in error["errors"]
        else:
            assert error is None and data == expected, key
    everything = {key: "  " for key in fields if key not in base}
    assert load_query(schema_cls, dict(base, **everything)) == (expected, None)


def test_the_error_body_names_the_param():
    data, error = load_query(schemas.ProductsSearchSchema, {"query": "x", "sort": "cheapest"})
    assert data is None
    assert error["error"].startswith("Invalid parameters: sort:")
    assert "sort" in error["errors"]
