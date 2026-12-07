"""Use the scraper straight from Python, no server needed.

    python main.py

Each call validates its params with the same schema the API uses (so the
defaults apply) and returns the same JSON the API does, except that a list
keeps its `pagination` block instead of next / previous links. The results
are written to output/*.json.
"""
import json
import os

from dhgate import api, schemas
from schema_fields import load_query

os.makedirs("output", exist_ok=True)


def run(schema_cls, impl, **params):
    data, error = load_query(schema_cls, {k: str(v) for k, v in params.items()})
    if error:
        raise ValueError(error)
    return impl(**data)


def save(name, data):
    path = os.path.join("output", name)
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"saved {path}")


if __name__ == "__main__":
    # one product in full: prices, wholesale price tiers, variants with stock, specs, shipping, store, reviews
    save("products_details.json", run(schemas.ProductDetailsSchema, api.products_details, product='1052498327'))

    # the keywords DHgate's search box suggests for what a shopper has typed
    save("products_suggestions.json", run(schemas.SuggestionsSchema, api.products_suggestions, query='tennis'))

    # page 1 of a search: 40 products with price, discount, minimum order, sold count, rating and store
    save("products_search.json", run(schemas.ProductsSearchSchema, api.products_search, query='tennis necklace'))
