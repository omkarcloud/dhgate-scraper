"""Marshmallow request schemas for every /dhgate/* route.

ONE param per input (never a sibling id / link pair):

    product     an item code (1073156748) OR a dhgate.com product link
    store       a store number (22016332), the store's 32-character seller
                id OR a dhgate.com store link
    category    a category id (105005002) OR a dhgate.com category link
    brand       a brand id from an answer's `brands`
    attributes  attribute ids from an answer's `attributes`, comma
                separated (noj4,noj5), OR the link of one of them; they
                belong to a category, so `category` goes with them (an
                attribute link names it)

`currency` picks the currency prices are written in and `ship_to` the
country prices, stock and shipping are for; the defaults are USD and US.
`min_price` / `max_price` are in US dollars whatever the currency (the
site's own price box works that way: a 5-10 band asked in euros returned
4.60 EUR rows, 2026-12-05).

The filters are the ones the site's own result pages offer (refs.SORTS,
refs.SHIP_FROM, ...); a value the site does not know is a 400 here, not a
silent no-op there.
"""
from marshmallow import ValidationError, pre_load, validate, validates_schema

from dhgate import refs
from schema_fields import (BaseSchema, ChoiceField, Flag, PageField, PositiveInt, Price, QueryField, RefField,
                           StrippedString)
from scraper_utils.schema import max_length

MAX_LISTING_PAGE = 75           # the site serves 75 pages (3,000 rows) of a result list; past that it repeats the last one
MAX_REVIEWS_PAGE = 1000         # 100 a page; a page past the end answers no reviews
MAX_TAG_LENGTH = 60


class ProductRefField(RefField):
    resolver = staticmethod(refs.resolve_product)


class StoreRefField(RefField):
    resolver = staticmethod(refs.resolve_store)


class CategoryRefField(RefField):
    resolver = staticmethod(refs.resolve_category)


class BrandRefField(RefField):
    resolver = staticmethod(refs.resolve_brand)


class AttributesField(RefField):
    resolver = staticmethod(refs.resolve_attributes)


class CurrencyRefField(RefField):
    resolver = staticmethod(refs.resolve_currency)


class ShipToField(RefField):
    resolver = staticmethod(refs.resolve_ship_to)


def _currency():
    return CurrencyRefField(required=False, load_default=refs.DEFAULT_CURRENCY, metadata={
        "description": "currency prices are written in: USD, EUR, GBP, CAD, AUD and 47 more"})


def _ship_to():
    return ShipToField(required=False, load_default=refs.DEFAULT_SHIP_TO, metadata={
        "description": "2-letter code of the country prices, stock and shipping are for"})


class _Schema(BaseSchema):
    @pre_load
    def empty_is_absent(self, data, **kwargs):
        """An optional param sent empty (`sort=`, `page=`, `currency=`: a form
        that sends every field) is the absent param. Left in, `currency=`,
        `ship_to=`, `sort=` and `language=` lost their defaults (the answer
        named a null currency; `sort=` on products/reviews was a 500) and
        `page=` / `min_price=` were refused as "not a valid integer". A
        required param sent empty is still refused."""
        required = {field.data_key or name for name, field in self.fields.items() if field.required}
        return {key: value for key, value in data.items()
                if key in required or not (isinstance(value, str) and not value.strip())}


class _MarketSchema(_Schema):
    currency = _currency()
    ship_to = _ship_to()


class _ListingSchema(_MarketSchema):
    """What every result page takes: the page, the sort and the side bar's filters."""
    page = PageField(max_page=MAX_LISTING_PAGE, metadata={
        "description": "page number; 40 products a page, plus up to 10 sponsored ones"})
    sort = ChoiceField(list(refs.SORTS), load_default=refs.DEFAULT_SORT, metadata={
        "description": "best_match, best_selling, price_low_to_high, price_high_to_low, newest or top_rated"})
    min_price = Price(metadata={"description": "lowest price, in US dollars"})
    max_price = Price(metadata={"description": "highest price, in US dollars"})
    max_min_order = PositiveInt(metadata={"description": "products whose minimum order is this many units or fewer"})
    free_shipping = Flag(metadata={"description": "products that ship free"})
    on_sale = Flag(metadata={"description": "products in a promotion"})
    four_stars_up = Flag(metadata={"description": "products rated 4 stars and up"})
    buyers_picks = Flag(metadata={"description": "the site's Buyers' Picks"})
    free_samples = Flag(metadata={"description": "products that offer a free sample"})
    customizable = Flag(metadata={"description": "products the seller customizes"})
    us_local_warehouse = Flag(metadata={"description": "products stocked in a US local warehouse"})
    ship_from = ChoiceField(list(refs.SHIP_FROM), metadata={
        "description": "where the goods are stocked: us or cn"})

    @validates_schema
    def _price_band(self, data, **kwargs):
        low, high = data.get("min_price"), data.get("max_price")
        if low is not None and high is not None and low > high:
            raise ValidationError("min_price must not be above max_price.", "min_price")


class _FacetSchema(_ListingSchema):
    """A result page that can be narrowed by brand and by the category's attributes."""
    brand = BrandRefField(required=False, load_default=None, metadata={
        "description": "a brand id from an answer's `brands`"})
    attributes = AttributesField(required=False, load_default=None, metadata={
        "description": "attribute ids from an answer's `attributes`, comma separated; needs `category`"})

    @pre_load
    def _read_attribute_link(self, data, **kwargs):
        """An attribute link names its category: it fills `category` where the caller left it out."""
        data = dict(data)
        raw = data.get("attributes")
        try:
            parts = refs.attributes_link_parts(raw) if isinstance(raw, str) else None
        except ValueError:
            return data             # the field's own resolver reports it
        if parts and not data.get("category"):
            data["category"] = parts[0]
        return data

    @validates_schema
    def _attributes_need_category(self, data, **kwargs):
        if data.get("attributes") and not data.get("category"):
            raise ValidationError("Attributes belong to a category: send `category` with them.", "attributes")


class ProductsSearchSchema(_FacetSchema):
    query = QueryField(metadata={"description": "what to search for"})
    category = CategoryRefField(required=False, load_default=None, metadata={
        "description": "narrow to a category: its id or a dhgate.com category link"})


class CategoryProductsSchema(_FacetSchema):
    category = CategoryRefField(metadata={"description": "category id, or a dhgate.com category link"})


class CategoriesListSchema(_Schema):
    pass


class ProductDetailsSchema(_MarketSchema):
    product = ProductRefField(metadata={"description": "item code, or a dhgate.com product link"})


class ProductReviewsSchema(_Schema):
    product = ProductRefField(metadata={"description": "item code, or a dhgate.com product link"})
    page = PageField(max_page=MAX_REVIEWS_PAGE, metadata={"description": "page number, 100 reviews a page"})
    sort = ChoiceField(list(refs.REVIEW_SORTS), load_default=refs.DEFAULT_REVIEW_SORT, metadata={
        "description": "default, newest or most_helpful"})
    rating = PositiveInt(validate=validate.Range(min=1, max=5), metadata={
        "description": "reviews with this many stars, 1 to 5"})
    with_images = Flag(metadata={"description": "reviews that carry a picture"})
    top_reviewers = Flag(metadata={"description": "reviews by the site's top reviewers"})
    tag = StrippedString(load_default=None, validate=max_length(MAX_TAG_LENGTH), metadata={
        "description": "reviews that mention a tag from the product's reviews_summary.tags"})


class StoreSchema(_Schema):
    store = StoreRefField(metadata={
        "description": "store number, 32-character seller id, or a dhgate.com store link"})


class StoreProductsSchema(_ListingSchema):
    store = StoreRefField(metadata={
        "description": "store number, 32-character seller id, or a dhgate.com store link"})
    category = CategoryRefField(required=False, load_default=None, metadata={
        "description": "narrow to one of the store's categories: its id (from stores/details) or a dhgate.com category link"})


class StoreReviewsSchema(_Schema):
    store = StoreRefField(metadata={
        "description": "store number, 32-character seller id, or a dhgate.com store link"})
    page = PageField(max_page=MAX_REVIEWS_PAGE, metadata={"description": "page number, 100 reviews a page"})
    currency = _currency()


class SuggestionsSchema(_Schema):
    query = QueryField(max_length=100, metadata={"description": "the start of a search"})
    language = ChoiceField(list(refs.SUGGESTION_LANGUAGES), load_default=refs.DEFAULT_LANGUAGE, metadata={
        "description": "language of the suggestions: " + ", ".join(refs.SUGGESTION_LANGUAGES)})
