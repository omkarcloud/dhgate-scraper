"""Cache TTL per /dhgate/* surface (cache.py, keyed on the validated params)."""
from datetime import timedelta

# products/search, categories/products, stores/products: prices, promotions
# and the order of a result list move through the day (a promotion ends on
# the hour; best match is reordered per visitor anyway)
LISTING_CACHE = timedelta(minutes=30)
# products/details: price, promotion clock, stock per variant
PRODUCT_CACHE = timedelta(minutes=30)
# products/reviews and stores/reviews pages: a busy product gains a few
# reviews a day
REVIEWS_CACHE = timedelta(hours=3)
# stores/details: feedback counts and coupons move daily at most
STORE_CACHE = timedelta(hours=6)
# stores/details whose category list could not be read (the site gave an
# empty one on every try): asked again soon
STORE_PARTIAL_CACHE = timedelta(minutes=10)
# a store's number <-> its seller id: fixed for the life of the store
STORE_IDS_CACHE = timedelta(days=30)
# categories/list: the directory changes with the site's own re-shelving
CATEGORIES_CACHE = timedelta(hours=24)
# products/suggestions: follow what shoppers search, slowly
SUGGESTIONS_CACHE = timedelta(hours=12)
