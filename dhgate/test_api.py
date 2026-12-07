"""Offline tests for dhgate/api.py and the transport's reading of the pages
the site answers instead of a list: a category of the directory with
nothing in it, an id it does not know, and the sign-in page it sends a
signed-out visitor to. The fetch functions are replaced by ones that answer
the fixtures; the cache is not involved (the uncached functions are called).

    python -m pytest dhgate/test_api.py -q
"""
import gzip
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dhgate import api, fetch, parsers, schemas  # noqa: E402
from schema_fields import load_query  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def raw(name):
    """A fixture's text; a large capture is stored as <name>.gz."""
    path = os.path.join(FIXTURES, name)
    if os.path.exists(path + ".gz"):
        with gzip.open(path + ".gz", "rt", encoding="utf-8") as f:
            return f.read()
    with open(path, encoding="utf-8") as f:
        return f.read()


def query(schema, **params):
    data, error = load_query(schema, {key: str(value) for key, value in params.items()})
    assert error is None, error
    return data


def answer_result_page(monkeypatch, name):
    """fetch.fetch_search answers the fixture `name`, read as the transport reads it."""
    page = raw(name)
    monkeypatch.setattr(fetch, "_get", lambda url, label, read, **request: read(page))


def test_an_empty_category_of_the_directory_is_an_empty_list(monkeypatch):
    # category 154 ("Customized Bags") is in the directory; its page holds only "recommended for you" rows
    answer_result_page(monkeypatch, "result_page_category_empty.html")
    result = api._categories_products(**query(schemas.CategoryProductsSchema, category="154"))
    assert result["category"] == {"id": "154", "name": "Customized Bags",
                                  "link": "https://www.dhgate.com/wholesale/category/c154.html"}
    assert result["products"] == []
    assert result["pagination"]["has_next"] is False and result["pagination"]["total_count"] == 0


def test_an_unknown_category_is_not_found(monkeypatch):
    answer_result_page(monkeypatch, "result_page_category_unknown.html")
    with pytest.raises(fetch.DhgateNotFound, match="category 999999999 not found"):
        api._categories_products(**query(schemas.CategoryProductsSchema, category="999999999"))


def test_a_category_of_rows_keeps_its_name(monkeypatch):
    answer_result_page(monkeypatch, "result_page_category.html")
    result = api._categories_products(**query(schemas.CategoryProductsSchema, category="105005002"))
    assert result["category"]["name"] == "Cell Phone Cases"
    assert len(result["products"]) == 40 and result["pagination"]["has_next"] is True


def test_a_members_only_list_is_not_found(monkeypatch):
    # category 212 ("Senior Care Products") sends a signed-out visitor to the sign-in page
    answer_result_page(monkeypatch, "result_page_sign_in.html")
    with pytest.raises(fetch.DhgateNotFound, match="signed-in members only"):
        api._categories_products(**query(schemas.CategoryProductsSchema, category="212"))
    with pytest.raises(fetch.DhgateNotFound, match="signed-in members only"):
        fetch.fetch_product("1052498327")
    with pytest.raises(fetch.DhgateNotFound, match="signed-in members only"):
        fetch._page("store 22054860")(raw("result_page_sign_in.html"))


def test_a_page_without_its_data_is_still_a_refusal(monkeypatch):
    answer_result_page(monkeypatch, "refused_403.html")
    with pytest.raises(fetch.DhgateBlocked):
        fetch.fetch_search({"act": "search", "searchkey": "necklace"})
    assert not fetch._members_only(raw("result_page_category.html"))
    assert parsers.result_page_props(raw("result_page_sign_in.html")) is None


def test_top_reviewers_reviews_are_one_page(monkeypatch):
    # the site answers the same 20 top-reviewer reviews on every page (250 counted): page 2 on is empty
    payload = json.loads(raw("product_reviews.json"))["data"]
    payload = {**payload, "count": 250}
    asked = []
    monkeypatch.setattr(fetch, "fetch_product_reviews", lambda product, **kwargs: asked.append(kwargs) or payload)
    first = api._products_reviews(**query(schemas.ProductReviewsSchema, product="1052498327", top_reviewers="true"))
    assert len(first["reviews"]) == 10
    assert first["pagination"] == {"page": 1, "items_per_page": 100, "total_pages": 1, "total_count": 250,
                                   "has_next": False}
    second = api._products_reviews(**query(schemas.ProductReviewsSchema, product="1052498327", top_reviewers="true",
                                           page="2"))
    assert second["reviews"] == [] and second["pagination"]["has_next"] is False
    assert asked[0]["top_reviewers"] is True
    plain = api._products_reviews(**query(schemas.ProductReviewsSchema, product="1052498327"))
    assert plain["pagination"] == {"page": 1, "items_per_page": 100, "total_pages": 3, "total_count": 250}
