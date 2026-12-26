# 🚀 DHgate Scraper

DHgate Scraper is a **free and open-source** scraper that gets you **unlimited** detailed DHgate data for free.

## ✨ What Can I Get?

- 🛒 **Full details of 37M+ product listings** — price range, wholesale price tiers, coupons, variants with stock, specs, photos, shipping & the seller's store
- ⭐ **Every buyer review, up to 1,918 on a single necklace** — rating, text, photos, the variant bought, the reviewer's country and the seller's reply
- 🏪 **Profiles of 2.54M+ suppliers** — feedback scores, transactions, business licence, coupons, categories and every product they sell
- 🗂️ **518 categories, priced in 52 currencies for 192 countries** — search any keyword or browse any category with up to 14 filters and 6 sorts

## 🛒 Example: A Full DHgate Product

```json
{
  "product_id": "1052498327",
  "title": "Pass Diamond Tester with GRA 925 Silver Ice Out Moissanite Tennis Necklace Vvs D Color Moissanite Tennis Chain for Men",
  "link": "https://www.dhgate.com/product/pass-diamond-tester-with-gra-925-silver-ice/1052498327.html",
  "min_price": 27.74,
  "max_price": 33.69,
  "currency": "USD",
  "price_tiers": [
    { "min_quantity": 1, "max_quantity": 1, "price": 31.58 },
    { "min_quantity": 2, "max_quantity": 3, "price": 30.32 }
  ],
  "coupons": [{ "type": "store_new_buyer", "code": "CPLQGT9CIFC5MFW6OODJ", "discount": 2, "min_order_amount": 32 }],
  "min_order_quantity": 1,
  "rating": 4.9,
  "reviews_count": 1918,
  "is_buyers_pick": true,
  "category": { "id": "100006008", "name": "Pendant Necklaces" },
  "specifications": [{ "name": "Material Type", "value": "925 Sterling Silver" }, { "name": "Main Stone", "value": "Moissanite" }],
  "variants": [{ "sku_id": "1370281812332855306", "options": [{ "name": "Options", "value": "3mm Yellow Gold Plated-8 Inches" }], "stock": 1000, "is_available": true }],
  "variants_count": 20,
  "shipping": { "ship_to": "US", "ships_from": "CN", "is_free": true, "cost": 0, "delivery_days_min": 10, "delivery_days_max": 20 },
  "store": { "id": "22054860", "name": "xingyun777", "tier": "5", "positive_feedback_percent": 97.8, "transactions_count": 5276, "products_count": 1084 },
  "reviews_summary": { "rating": 4.9, "reviews_count": 1918, "stars": { "5": 1858, "4": 23, "3": 11, "2": 5, "1": 21 }, "with_images_count": 76 }
}
```

*Trimmed for readability.*

## 🚀 Unlimited Free DHgate Data — Get It in 60 Seconds

1️⃣ Clone and install:
```bash
git clone https://github.com/omkarcloud/dhgate-scraper
cd dhgate-scraper
python -m pip install -r requirements.txt
```

2️⃣ Start the API:
```bash
python run.py
```

DHgate answers a home connection, so no proxy is needed.

Running it on a cloud server? DHgate's Akamai bot protection refuses server addresses. Set `DHGATE_PROXY=http://user:pass@host:port` to a datacenter proxy and keep going.

3️⃣ Get your first data:
```bash
curl "http://localhost:8000/products/details?product=1052498327"
```

```json
{
  "product_id": "1052498327",
  "title": "Pass Diamond Tester with GRA 925 Silver Ice Out Moissanite Tennis Necklace Vvs D Color Moissanite Tennis Chain for Men",
  "link": "https://www.dhgate.com/product/pass-diamond-tester-with-gra-925-silver-ice/1052498327.html",
  "currency": "USD",
  "ship_to": "US",
  "min_price": 27.74,
  "max_price": 33.69,
  "price_tiers": [{ "min_quantity": 1, "max_quantity": 1, "price": 31.58 }],
  "min_order_quantity": 1,
  "sold_count": 8116,
  "rating": 4.9,
  "reviews_count": 1918,
  "variants_count": 20,
  "shipping": { "ship_to": "US", "ships_from": "CN", "is_free": true, "delivery_days_min": 10, "delivery_days_max": 20 },
  "store": { "id": "22054860", "name": "xingyun777", "positive_feedback_percent": 97.8, "products_count": 1084 },
  "reviews": [
    { "review_id": "472578807", "rating": 5, "text": "Very Satisfied", "created_at": "2026-11-29T16:49:34Z" }
  ]
}
```

All 9 endpoints are now live at `http://localhost:8000`.

## 📚 Endpoints

9 endpoints cover everything you need.

| Endpoint | Path | Returns |
|---|---|---|
| Product Details | `/products/details` | One product in full: price tiers, variants, stock, shipping and store |
| Search Suggestions | `/products/suggestions` | The keywords DHgate suggests as you type, in 11 languages |
| Search Products / Category Products | `/products/search`, `/categories/products` | Products for any keyword or category, with rich filters and 6 sorts |
| Product Reviews | `/products/reviews` | Every review: rating, text, photos, variant bought and seller reply |
| Store Details | `/stores/details` | A store's feedback scores, business licence, coupons and categories |
| Store Products / Store Reviews | `/stores/products`, `/stores/reviews` | Every product a store sells and every review it got |
| Categories | `/categories/list` | All 518 DHgate categories with their ids and links |

## 🔍 Exploring Parameters

The same API is hosted on Omkar Cloud, and its playground is the easiest place to try parameters and see raw responses. Once a request looks right, run it locally for **unlimited free** data.

1. [Try the endpoints in the playground](https://www.omkar.cloud/tools/dhgate-scraper/playground?utm_source=github&utm_medium=readme&utm_campaign=dhgate-scraper&utm_content=exploring-parameters). Every parameter is pre-filled, so you see real data in one click. No sign-up needed.
2. [Sign up free](https://www.omkar.cloud/auth/sign-up?redirect=/tools/dhgate-scraper/playground&utm_source=github&utm_medium=readme&utm_campaign=dhgate-scraper&utm_content=exploring-parameters-sign-up) for 1,000 calls every month, no credit card.
3. Open the **Code** tab, copy the code, replace `https://dhgate-scraper.omkar.cloud` with `http://localhost:8000` and drop the `API-Key` header. It now runs against your local API.

```python
import requests

# copied from the playground, host swapped for the local API
response = requests.get(
    "http://localhost:8000/products/details",
    params={"product": "1052498327"},
)
print(response.json())
```

## 💬 Have Questions? We Have Answers.

You're a developer — we know how hard completing a project can be. So we offer full support: just message us and we'll reply ✅ with a solution within 1 working day.

[![Message Us on WhatsApp about DHgate Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/whatsapp-us.png)](https://www.omkar.cloud/l/dhgate-scraper-github-whatsapp)

[![Ask Us by Email about DHgate Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/ask-on-email.png)](mailto:happy.to.help@omkar.cloud?subject=Help%20with%20DHgate%20Scraper%20API&body=I%20need%20help%20using%20the%20DHgate%20Scraper%20API.)

## ⚡ Popular Scrapers by Omkar Cloud

- [**Google Maps Scraper (3,100+ GitHub Stars)**](https://github.com/omkarcloud/google-maps-scraper) — type "dentists in New York", get every business as a ready-to-call lead list: phones, emails, websites & reviews. Up to 100K free leads/month.
- [**G2 Scraper**](https://www.omkar.cloud/tools/g2-scraper) — G2 product details, ratings & AI-found contacts
- [**Website Email Contact Scraper**](https://www.omkar.cloud/tools/website-email-contact-scraper) — emails, phones & socials from any website
- [**AliExpress Scraper**](https://www.omkar.cloud/tools/aliexpress-scraper-api) — live product details, SKU variants, stock & shipping
- [**Booking Scraper**](https://www.omkar.cloud/tools/booking-scraper) — Booking.com hotels: prices, ratings, rooms & amenities
- [**Etsy Scraper**](https://www.omkar.cloud/tools/etsy-scraper) — Etsy products: prices, discounts, shops & variations

## ⭐ Love It? [Star It ⭐!](https://github.com/omkarcloud/dhgate-scraper)

Star the repo ⭐ and become my star hero!

It's just 1 click, but it means the world to me.

[![Star us on GitHub](https://raw.githubusercontent.com/omkarcloud/google-maps-scraper/master/screenshots/star-us.png)](https://github.com/omkarcloud/dhgate-scraper)
