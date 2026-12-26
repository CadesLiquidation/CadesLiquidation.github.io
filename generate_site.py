#!/usr/bin/env python3
"""Static site generator for the appliance liquidation catalog.

Reads ../cades-liquidation/inventory.json (+ listings_raw.json for descriptions)
and writes all HTML pages + copies the photos actually used into images/.

Also writes products.csv — an OpenAI discovery feed (ChatGPT business
profile, connected via "Use a hosted URL") so ChatGPT can see the active
inventory. Regenerated on every build; see build_product_feed().

Re-runnable and idempotent. It NEVER touches config.json (that file belongs to
the site owner).

Usage:  python3 generate_site.py
Run from this directory.
"""
import csv
import html
import json
import os
import re
import shutil
import sys
import urllib.parse
from datetime import date
from guides import GUIDES

HERE = os.path.dirname(os.path.abspath(__file__))
SRC_DIR = os.path.join(os.path.dirname(HERE), "cades-liquidation")
OUT_DIR = HERE
IMG_DIR = os.path.join(OUT_DIR, "images")
LISTINGS_DIR = os.path.join(OUT_DIR, "listings")

PLACEHOLDER_NAME = "Cade's Liquidation"
PLACEHOLDER_TAGLINE = "New & scratch-and-dent appliances at liquidation prices"
PLACEHOLDER_ABOUT = (
    "Cade's Liquidation is run by Cade McClellan. We sell new, scratch-and-dent, "
    "and gently used appliances at liquidation prices: washers, dryers, "
    "refrigerators, ranges, freezers, dishwashers, and ovens. Every item is "
    "inspected and priced to move."
)
PLACEHOLDER_AREA = "Bloomington-Normal, IL"
PLACEHOLDER_RATING = "4.9 \u00b7 278+ Facebook Marketplace ratings"

FILTERS = ["All", "Washers", "Dryers", "Refrigerators", "Ranges",
           "Freezers", "Dishwashers", "Ovens"]

# Categories that belong on the "More Deals" page instead of the appliance
# catalog / bundle builder / buying guides.
NON_APPLIANCE_CATS = {"Furniture", "Home Decor", "Overstock"}

# Bump when styles.css / site.js change so browsers fetch the fresh files
ASSET_VER = "72"

# Canonical public URL of the site (used for share tags, sitemap, schema)
SITE_URL = "https://cadesliquidation.com"
# Google Analytics 4 measurement ID (his GA property).
GA_MEASUREMENT_ID = "G-V2FXEV2VNY"
# SMS number for prefilled text links (matches bundle.js PHONE).
SMS_PHONE = "+13094344800"

WARRANTY_NOTE = ("New and scratch-and-dent appliances may come with a 1-year "
                 "warranty, but a warranty is not guaranteed.")

APPT_NOTE = ("By appointment only \u2014 book online or call/message to schedule a time "
             "to come see anything.")
BOOKING_URL = "https://appointments.cadesliquidation.com"

ADDRESS_SHORT = "1206 S Adelaide St Suite 7, Normal, IL"
ADDRESS_NOTE = "Back parking lot, Suite 7 \u2014 behind Popejoy"

# Retail (MSRP) values from the load manifest, keyed by listing_id.
# Shown crossed-out above the sale price. Only filled where the
# model/price match is certain.
RETAIL_PRICES = {
    "1384781360536995": 3099,  # LG 28cu French Door (LHFS28XBS)
    "1126693043068885": 2599,  # GE 27cu French Door (GNE27JYMFS)
    "1498229855523007": 1999,  # GE Side by Side (GSS28NYYFS)
    "1108880614997392": 1199,  # LG Top Freezer (LHTNS2403S)
    "1011048761394885": 1149,  # LG Gas Dryer (DLG3421W)
    "2267447970675821": 999,   # GE White Top Freezer (GTS18HGNRWW)
    "2024831725140515": 929,   # GE Electric Glass Top Range (GRF40HSVSS)
    "1868075531223938": 699,   # Whirlpool Electric Dryer (WED4107SW)
    "1810826210014141": 699,   # Whirlpool Top Load Washer (WTW4107SW)
    "949330901055818": 629,    # Hotpoint Agitator Washer (HTW265ASWWB)
    "2699586173790624": 399,   # Frigidaire Chest Freezer
    "4719106331652104": 749,   # GE Dishwasher Stainless (GDT550PYRFS)
    "1449538590452959": 1099,  # LG Gas Range w/ Air Fry (LRGN6321Y)
    "1744440383278549": 2598,  # LG Washer+Dryer Set (WM4000HBA + DLEX4000B)
    "1643544697442082": 3000,  # Frigidaire Gallery Fridge (GRMS2773AF) — MSRP per Cade
    "1585063482717437": 649,   # Whirlpool Stainless Gas Range (WFG320M0MS) — label confirmed 2026-10-01
    "1723272132838470": 2599,  # GE 27cu French Door (GNE27JYMFS/GNE27JYMYFFS) — $2,599 list at 5 retailers 2026-10-06
    "1026592053773314": 1599,  # GE Profile Dishwasher Black Stainless (PDT795SBVTS) — model read off the shipping label in his photo 2026-10-06; $1,599 list/MSRP at 6 retailers (verified again 2026-10-06)
}


def load_reviews():
    p = os.path.join(SRC_DIR, "reviews.json")
    if os.path.exists(p):
        return json.load(open(p))
    return []


def review_card(r):
    return (f'<div class="review"><div class="stars" aria-label="5 out of 5 stars">'
            f'\u2605\u2605\u2605\u2605\u2605</div>'
            f'<p>{esc(r["text"])}</p>'
            f'<p class="review-meta">{esc(r["date"])} &middot; Facebook Marketplace review</p></div>')


def reviews_modal(reviews):
    cards = "\n".join(review_card(r) for r in reviews)
    return f"""<div class="modal-backdrop" id="reviews-modal" hidden>
  <div class="modal" role="dialog" aria-modal="true" aria-label="Customer reviews">
    <div class="modal-head">
      <div>
        <p class="modal-kicker">Customer reviews</p>
        <p class="modal-rating"><span class="stars">\u2605\u2605\u2605\u2605\u2605</span>
        <strong>4.9</strong> &middot; 278 Marketplace ratings</p>
      </div>
      <button class="modal-close" data-close-modal aria-label="Close reviews">&times;</button>
    </div>
    <div class="modal-list">
{cards}
    </div>
    <p class="modal-foot">From Cade&rsquo;s public Facebook Marketplace profile.</p>
  </div>
</div>"""


def retail_html(listing_id, price_num, size=""):
    retail = RETAIL_PRICES.get(listing_id)
    if not retail or retail <= price_num:
        return ""
    if size == "lg":
        return f'<p class="retail-lg">Retail <s>${retail:,}</s></p>'
    return f'<p class="retail"><s>${retail:,}</s></p>'


def savings_html(listing_id, price_num):
    retail = RETAIL_PRICES.get(listing_id)
    if not retail or retail <= price_num:
        return ""
    save = retail - price_num
    pct = round(save / retail * 100)
    return f'<p class="savings">You save ${save:,.0f} ({pct}%)</p>'

# End of Year Sale 2026: extra 15% off all APPLIANCES, Dec 26 00:00 CT
# through Dec 31 11:59pm CT. Inventory keeps the regular Facebook price in
# price/price_num and the discounted price in sale_price; both are rendered
# and a date gate (inline script in page_shell + site.js/bundle.js, epoch
# ms CT) shows the sale price only inside the window, so publishing before
# midnight Dec 26 is safe and prices auto-revert visually on Jan 1.
# Jan 1 cleanup cron removes sale_price and regenerates.
EOY_START_MS = 1798264800000   # Dec 26, 2026 00:00 CT
EOY_NY_MS = 1798524000000      # Dec 29, 2026 00:00 CT (gold/black NY ramp)
EOY_END_MS = 1798783200000     # Jan 1, 2027 00:00 CT


def sale_price_num(item):
    try:
        return float(str(item.get("sale_price", "")).replace("$", "").replace(",", ""))
    except (ValueError, TypeError):
        return 0


def has_sale(item, sold=False):
    n = sale_price_num(item)
    return bool(n and not sold and n < (item.get("price_num") or 0))


def price_html(item, large=False, sold=False):
    """Regular price + (date-gated) sale price with the regular crossed off.
    CSS shows .eoy-sale-price only when <html> has .eoy-on (sale window)."""
    if not has_sale(item, sold):
        return esc(item["price"])
    tag = ('<span class="sale-tag">15% OFF &mdash; End of Year Sale, ends Dec 31</span>'
           if large else "")
    return (f'<span class="eoy-regular-price">{esc(item["price"])}</span>'
            f'<span class="eoy-sale-price"><s class="eoy-was">{esc(item["price"])}</s> '
            f'{esc(item["sale_price"])}{tag}</span>')


# Listing photos that are generic stock shots, not the actual unit for sale
STOCK_DIR = os.path.join(SRC_DIR, "stock")
STOCK_PHOTOS = {f for f in os.listdir(STOCK_DIR)
                if f.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))}

DAMAGE_RE = re.compile(r"\b(ding|dings|dent|dents|dented|scratch|scratches|scratched)\b",
                       re.IGNORECASE)


def filter_keys(category):
    c = category.strip().lower()
    if c == "washers & dryers":
        return ["washers", "dryers"]
    return [c]


def esc(s):
    return html.escape(s or "", quote=True)


def desc_to_html(description):
    """Turn a plain-text FB description into <p> paragraphs. Empty -> ''."""
    if not description or not description.strip():
        return ""
    paras = [p.strip() for p in re.split(r"\n\s*\n", description.strip()) if p.strip()]
    return "\n".join(f"<p>{esc(p)}</p>" for p in paras)


def meta_description(item, description):
    base = description.strip().replace("\n", " ") if description else ""
    if len(base) > 150:
        base = base[:147].rsplit(" ", 1)[0] + "..."
    if not base:
        base = f"{item['title']} for {item['price']}."
    return base


def load_data():
    with open(os.path.join(SRC_DIR, "inventory.json")) as f:
        inventory = json.load(f)
    descriptions = {}
    raw_path = os.path.join(SRC_DIR, "listings_raw.json")
    if os.path.exists(raw_path):
        with open(raw_path) as f:
            for r in json.load(f):
                if r.get("description"):
                    descriptions[r["listing_id"]] = r["description"]
    for it in inventory["items"]:
        fuel, color = detect_attrs(it, descriptions.get(it["listing_id"], ""))
        it["fuel"] = fuel
        it["color"] = color
    return inventory["items"], descriptions


FUEL_WORDS = ("gas", "electric")
COLOR_WORDS = ["stainless", "black", "white", "ivory", "slate", "bisque"]


def detect_attrs(item, description):
    """Detect fuel type and color from title+description keywords.
    Returns (fuel, color) with None where nothing is stated — never guessed."""
    text = f"{item.get('title', '')} {description or ''}".lower()
    fuel = next((f for f in FUEL_WORDS if f in text), None)
    color = next((c for c in COLOR_WORDS if c in text), None)
    return fuel, color


def resolve_photos(item):
    """Return list of (src_filename) relative to images/ for this item."""
    photos = []
    if item.get("user_photo"):
        photos.append(item["user_photo"])
    if item.get("user_photo_2"):
        photos.append(item["user_photo_2"])
    for extra in item.get("user_photos") or []:
        photos.append(extra)
    if not photos:
        photos.append(item["photo"])  # stock fallback, e.g. stock/dryer.jpg
    return photos


# Extra images used by the site that aren't tied to a listing (relative to SRC_DIR)
EXTRA_IMAGES = [
    "stock/front-load-washer.jpg",
    "stock/dryer.jpg",
    "stock/french-door-fridge.jpg",
    "stock/gas-range.jpg",
    "stock/chest-freezer.jpg",
    "stock/dishwasher.jpg",
    "stock/wall-oven.jpg",
    "stock/furniture.jpg",
    "stock/decor.jpg",
    "stock/overstock.jpg",
    "photos/warehouse-1.jpg",
    "photos/warehouse-2.jpg",
    "photos/family-lace-hide-logo.png",
    "photos/family-green-hyundai.jpg",
    "photos/photo-31-ge-frenchdoor-hero.jpg",
    "photos/cade.jpg",
    "logo/logo-header.png",
    "logo/logo-header-lockup.png",
    "logo/favicon.png",
    "logo/apple-touch-icon.png",
    "social/og-share.png",
]


def optimize_copy(src, dst, max_w=800, quality=78):
    """Copy an image into the build, downscaling large JPEGs for the web.

    Originals in SRC_DIR are never touched; only the build copy is optimized.
    """
    if src.lower().endswith((".jpg", ".jpeg")):
        try:
            from PIL import Image
            im = Image.open(src)
            if im.mode in ("RGBA", "P"):
                im = im.convert("RGB")
            if im.width > max_w:
                im.thumbnail((max_w, max_w * 10), Image.LANCZOS)
            im.save(dst, "JPEG", quality=quality, progressive=True,
                    optimize=True)
            return
        except Exception as e:
            print(f"WARNING: optimize failed for {src}: {e}", file=sys.stderr)
    shutil.copy2(src, dst)


def copy_photos(items):
    os.makedirs(IMG_DIR, exist_ok=True)
    used = set()
    for item in items:
        for src_rel in resolve_photos(item):
            src = os.path.join(SRC_DIR, src_rel)
            if not os.path.exists(src):
                print(f"WARNING: missing photo {src_rel} for {item['listing_id']}",
                      file=sys.stderr)
                continue
            name = os.path.basename(src_rel)
            used.add(name)
            optimize_copy(src, os.path.join(IMG_DIR, name))
    for rel in EXTRA_IMAGES:
        src = os.path.join(SRC_DIR, rel)
        if os.path.exists(src):
            name = os.path.basename(rel)
            optimize_copy(src, os.path.join(IMG_DIR, name))
            used.add(name)
    # remove stale images no longer referenced
    for f in os.listdir(IMG_DIR):
        if f not in used:
            os.remove(os.path.join(IMG_DIR, f))
    return used


def header(active, prefix=""):
    return f"""<header class="site-header">
  <div class="wrap header-inner">
    <a class="brand" href="{prefix}"><img src="{prefix}images/logo-header-lockup.png?v={ASSET_VER}" alt="Cade's Liquidation"><svg class="logo-hat" viewBox="0 0 120 100" aria-hidden="true"><path d="M12,80 C12,42 36,14 62,12 C88,14 104,42 104,80 Z" fill="#d32f2f"/><ellipse cx="88" cy="30" rx="18" ry="12" fill="#d32f2f" transform="rotate(-15 88 30)"/><circle cx="104" cy="36" r="9" fill="#fff" stroke="rgba(0,0,0,0.2)" stroke-width="2"/><rect x="6" y="72" width="104" height="18" rx="9" fill="#fff" stroke="rgba(0,0,0,0.2)" stroke-width="2"/></svg></a>
    <nav class="main-nav">
      <a href="{prefix}" class="{'active' if active == 'catalog' else ''}">Catalog</a>
      <a href="{prefix}bundle/" class="{'active' if active == 'bundles' else ''}">Bundles</a>
      <a href="{prefix}more/" class="{'active' if active == 'more' else ''}">More Deals</a>
      <a href="{prefix}landlords/" class="{'active' if active == 'landlords' else ''}">Landlords</a>
      <a href="{prefix}delivery-install/" class="{'active' if active == 'services' else ''}">Delivery</a>
      <a href="{prefix}about/" class="{'active' if active == 'about' else ''}">About</a>
      <a href="{prefix}faq/" class="{'active' if active == 'faq' else ''}">FAQ</a>
      <a href="{prefix}contact/" class="{'active' if active == 'contact' else ''}">Contact</a>
    </nav>
    <a class="btn btn-call" data-config-href="phoneHref" hidden><span data-config="phone">Call us</span></a>
  </div>
</header>"""


def footer(prefix="", fine_print=None):
    guide_links = "\n      ".join(
        f'<a href="{prefix}guides/{g["slug"]}/">{esc(g["h1"])}</a>'
        for g in GUIDES)
    small = (fine_print if fine_print is not None
             else f'<a href="{prefix}returns/">14-day money-back guarantee</a> '
                  "&middot; Delivery available for a charge &middot; Sales tax applies")
    return f"""<footer class="site-footer">
  <div class="wrap footer-inner">
    <div>
      <strong data-config="businessName">{esc(PLACEHOLDER_NAME)}</strong><br>
      <span data-config="serviceArea">{esc(PLACEHOLDER_AREA)}</span> &middot;
      <span data-config="tagline">{esc(PLACEHOLDER_TAGLINE)}</span>
    </div>
    <div class="footer-contact">
      <a class="btn btn-fb" data-config-href="facebookGroupUrl" hidden>Visit our Facebook group: <span data-config="facebookGroupName"></span></a>
    </div>
    <nav class="footer-guides" aria-label="Buying guides">
      <strong>Buying guides</strong>
      {guide_links}
    </nav>
  </div>
  <div class="wrap footer-small">{small} &middot; <a class="directions-link" href="https://www.google.com/maps/dir/?api=1&amp;destination=Cade%27s+Liquidation+1206+S+Adelaide+St+Suite+7+Normal+IL+61761" target="_blank" rel="noopener">{esc(ADDRESS_SHORT)}</a> &middot; <a href="{prefix}delivery-install/">Delivery &amp; Installation</a> &middot; <a href="{prefix}family/">Our Family Businesses</a> &middot; <a href="{prefix}privacy/">Privacy Policy</a> &middot; <a href="{prefix}terms/">Terms &amp; Conditions</a></div>
</footer>
<div class="dir-chooser" id="dir-chooser" hidden>
  <div class="dir-chooser-backdrop" data-dir-close></div>
  <div class="dir-chooser-card" role="dialog" aria-modal="true" aria-labelledby="dir-chooser-title">
    <button type="button" class="dir-chooser-x" data-dir-close aria-label="Close">&times;</button>
    <h2 id="dir-chooser-title">Get directions</h2>
    <p class="dir-chooser-addr">{esc(ADDRESS_SHORT)} 61761<br>{esc(ADDRESS_NOTE)} &middot; by appointment only</p>
    <a class="dir-option" href="https://maps.apple.com/?daddr=Cade%27s+Liquidation+1206+S+Adelaide+St+Suite+7+Normal+IL+61761&amp;dirflg=d" target="_blank" rel="noopener">Apple Maps</a>
    <a class="dir-option" href="https://www.google.com/maps/dir/?api=1&amp;destination=Cade%27s+Liquidation+1206+S+Adelaide+St+Suite+7+Normal+IL+61761" target="_blank" rel="noopener">Google Maps</a>
    <a class="dir-option" href="https://waze.com/ul?q=Cade%27s+Liquidation+1206+S+Adelaide+St+Suite+7+Normal+IL+61761&amp;navigate=yes" target="_blank" rel="noopener">Waze</a>
    <button type="button" class="dir-cancel" data-dir-close>Cancel</button>
  </div>
</div>
<script src="{prefix}site.js?v={ASSET_VER}"></script>"""


def page_shell(title, meta_desc, body, active, prefix="", og_image=None,
               page_url="", json_ld=None, noindex=False, fine_print=None,
               preload=None):
    og_tags = ""
    if og_image:
        abs_img = f"{SITE_URL}/images/{og_image}"
        abs_url = f"{SITE_URL}/{page_url}"
        og_tags = f"""
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(meta_desc)}">
<meta property="og:type" content="website">
<meta property="og:url" content="{esc(abs_url)}">
<meta property="og:image" content="{esc(abs_img)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{esc(title)}">
<meta name="twitter:description" content="{esc(meta_desc)}">
<meta name="twitter:image" content="{esc(abs_img)}">"""
    ld_tag = (f'\n<script type="application/ld+json">\n{json_ld}\n</script>'
              if json_ld else "")
    robots = '\n<meta name="robots" content="noindex">' if noindex else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(meta_desc)}">{robots}{og_tags}{ld_tag}
<link rel="canonical" href="{esc(f'{SITE_URL}/{page_url}')}">
<!-- Google tag (gtag.js) — library loads after page load so analytics
     never blocks rendering or interactivity -->
<script>
  window.dataLayer = window.dataLayer || [];
  function gtag(){{dataLayer.push(arguments);}}
  gtag('js', new Date());
  window.addEventListener('load', function() {{
    var s = document.createElement('script');
    s.async = true;
    s.src = 'https://www.googletagmanager.com/gtag/js?id={GA_MEASUREMENT_ID}';
    document.head.appendChild(s);
    gtag('config', '{GA_MEASUREMENT_ID}');
  }});
</script>
<script>(function(){{var n=Date.now();if(n>={EOY_START_MS}&&n<{EOY_END_MS}){{document.documentElement.classList.add("eoy-on");if(n>={EOY_NY_MS})document.documentElement.classList.add("eoy-ny");}}else if(n>={EOY_END_MS}){{document.documentElement.classList.add("eoy-over");}}}})();</script>
<link rel="stylesheet" href="{prefix}styles.css?v={ASSET_VER}">
<link rel="icon" type="image/png" href="{prefix}images/favicon.png">
<link rel="apple-touch-icon" href="{prefix}images/apple-touch-icon.png">
{f'<link rel="preload" as="image" href="{prefix}images/{preload}?v={ASSET_VER}" fetchpriority="high">' if preload else ""}
</head>
<body>
{header(active, prefix)}
<main>
{body}
</main>
{footer(prefix, fine_print)}
</body>
</html>
"""


def card_html(item, photo_file, prefix="", sold_badge=False):
    cats = " ".join(filter_keys(item["category"]))
    stock = photo_file in STOCK_PHOTOS
    dropped = (item.get("prev_price_num") or 0) > (item.get("price_num") or 0)
    # Pending wins: no price-drop tag alongside the PENDING badge (they overlap).
    # During the EOY sale the crossed-off regular price replaces the
    # price-drop tag/line (CSS hides .eoy-hide-on-sale while .eoy-on),
    # so the two never stack or overlap.
    drop_badge = ('<span class="drop-badge eoy-hide-on-sale">Price drop</span>'
                  if dropped and not sold_badge and not item.get("pending") else "")
    drop_line = (f'<p class="price-drop eoy-hide-on-sale">was {esc(item["prev_price"])}</p>'
                 if dropped and not sold_badge else "")
    # Pending wins: no 15% OFF image badge on a pending item (the sale
    # price still shows, crossed-off regular beside it).
    eoy_badge = ('<span class="eoy-badge">15% OFF</span>'
                 if has_sale(item, sold_badge) and not item.get("pending") else "")
    img_html = (f'<div class="card-img{" stock-photo" if stock else ""}">'
                f'<img src="{prefix}images/{esc(photo_file)}?v={ASSET_VER}" alt="{esc(item["title"])}" loading="lazy">'
                + (f'<span class="stock-badge{" stock-badge-low" if sold_badge else ""}">Stock photo &mdash; not the actual unit</span>'
                   if stock else "")
                + ('<span class="sold-badge">SOLD</span>' if sold_badge else "")
                + ('<span class="pending-badge">PENDING</span>'
                   if item.get("pending") and not sold_badge else "")
                + drop_badge
                + eoy_badge
                + "</div>")
    return f"""<article class="card" data-cats="{cats}" data-fuel="{item.get('fuel') or ''}" data-color="{item.get('color') or ''}">
  <a href="{prefix}listings/{item['listing_id']}/" class="card-link">
    {img_html}
    <div class="card-body">
      <span class="badge">{esc(item['category'])}</span>
      <h3>{esc(item['title'])}</h3>
      {retail_html(item['listing_id'], item.get('price_num', 0))}
      <p class="price">{price_html(item, sold=sold_badge)}</p>
      {drop_line}
    </div>
  </a>
</article>"""


def more_card_html(item, photo_file, description, prefix=""):
    """Card for a non-appliance (More Deals) item. Links to its on-site detail
    page, which carries the text-Cade CTA and the Facebook listing button."""
    cats = " ".join(filter_keys(item["category"]))
    desc = (description or "").strip().replace("\n", " ")
    if len(desc) > 140:
        desc = desc[:137].rsplit(" ", 1)[0] + "..."
    desc_html = f'<p class="more-desc">{esc(desc)}</p>' if desc else ""
    return f"""<article class="card" data-cats="{cats}">
  <a href="{prefix}listings/{item['listing_id']}/" class="card-link">
    <div class="card-img">
      <img src="{prefix}images/{esc(photo_file)}?v={ASSET_VER}" alt="{esc(item['title'])}" loading="lazy">
      {'<span class="pending-badge">PENDING</span>' if item.get("pending") else ""}
    </div>
    <div class="card-body">
      <span class="badge">{esc(item['category'])}</span>
      <h3>{esc(item['title'])}</h3>
      <p class="price">{esc(item['price'])}</p>
      {desc_html}
    </div>
  </a>
</article>"""


DIBS_CATEGORIES = [
    "Refrigerator", "Washer", "Dryer", "Washer & dryer set",
    "Range / stove", "Dishwasher", "Freezer", "Oven", "Something else",
]
DIBS_CATEGORY_MAP = {
    "Refrigerators": "Refrigerator",
    "Washers": "Washer",
    "Dryers": "Dryer",
    "Washers & Dryers": "Washer & dryer set",
    "Ranges": "Range / stove",
    "Dishwashers": "Dishwasher",
    "Freezers": "Freezer",
    "Ovens": "Oven",
}


def first_dibs_section(source, item=None, variant=None):
    """First-dibs signup: name + cell + what they're hunting, emailed via
    FormSubmit (same inbox as the contact form). On listing pages the item's
    category is preselected; sold pages carry the missed item as a field,
    active pages carry the viewed item."""
    cfg = json.load(open(os.path.join(HERE, "config.json")))
    email = cfg.get("email", "contact@cadesliquidation.com")
    preselect = DIBS_CATEGORY_MAP.get(item["category"]) if item else None
    options = "\n        ".join(
        '<option{}>{}</option>'.format(
            " selected" if c == preselect else "", c)
        for c in DIBS_CATEGORIES)
    missed = ""
    if item and variant == "active":
        missed = (f'\n    <input type="hidden" name="viewed_item" '
                  f'value="{esc(item["title"])} \u2014 {esc(item["price"])}">')
        heading = "Get first dibs on the next one"
        copy = ("Pieces like this move fast. Join the first dibs list "
                "and we&rsquo;ll text you when the next "
                f"{esc((preselect or 'one').lower())} comes in &mdash; "
                "before it&rsquo;s posted for everyone else.")
    elif item:
        missed = (f'\n    <input type="hidden" name="missed_item" '
                  f'value="{esc(item["title"])} \u2014 {esc(item["price"])}">')
        heading = "Missed this one? Get first dibs on the next."
        copy = ("This one&rsquo;s gone &mdash; but more come in every week. "
                "Join the first dibs list and we&rsquo;ll text you when the "
                f"next {esc((preselect or 'one').lower())} lands, "
                "before it&rsquo;s posted.")
    else:
        heading = "Get first dibs on new arrivals"
        copy = ("The best pieces go fast &mdash; sometimes the same day "
                "they&rsquo;re posted. Tell us what you&rsquo;re hunting "
                "and we&rsquo;ll text you before the next one hits "
                "the catalog.")
    return f"""<section class="wrap" id="first-dibs">
  <div class="dibs-box">
    <div class="dibs-copy">
      <h2>{heading}</h2>
      <p>{copy}</p>
      <p class="dibs-fine">We only text when something matches what you&rsquo;re hunting. No spam, ever.</p>
    </div>
    <div class="dibs-card">
      <form class="contact-form dibs-form" action="https://formsubmit.co/{esc(email)}" method="POST">
    <input type="hidden" name="_subject" value="First dibs signup &mdash; Cade&apos;s Liquidation">
    <input type="hidden" name="_template" value="table">
    <input type="hidden" name="_captcha" value="false">
    <input type="hidden" name="_next" value="{SITE_URL}/thankyou/">
    <input type="hidden" name="_autoresponse" value="You&apos;re on the first dibs list at Cade&apos;s Liquidation! We&apos;ll text you when something you&apos;re hunting comes in.">
    <input type="hidden" name="source" value="{esc(source)}">{missed}
    <input type="text" name="_honey" class="hp" tabindex="-1" autocomplete="off" aria-hidden="true">
    <div class="form-row">
      <div class="form-field">
        <label for="fd-name">Name</label>
        <input id="fd-name" type="text" name="name" required autocomplete="name">
      </div>
      <div class="form-field">
        <label for="fd-phone">Cell phone</label>
        <input id="fd-phone" type="tel" name="phone" required autocomplete="tel">
      </div>
    </div>
    <div class="form-field">
      <label for="fd-email">Email <span class="opt">(optional)</span></label>
      <input id="fd-email" type="email" name="email" autocomplete="email">
    </div>
    <div class="form-field">
      <label for="fd-hunting">What are you hunting?</label>
      <select id="fd-hunting" name="hunting">
        {options}
      </select>
    </div>
    <div class="form-field">
      <label for="fd-notes">Anything specific? <span class="opt">(optional)</span></label>
      <input id="fd-notes" type="text" name="notes" placeholder="Size, color, budget&hellip;">
    </div>
    <button class="btn btn-call btn-lg" type="submit">Join the first dibs list</button>
      </form>
    </div>
  </div>
</section>"""


def build_index(items, photo_of, sold):
    filters = "\n".join(
        f'<button class="filter-btn{" active" if f == "All" else ""}" data-filter="{f.lower()}">{f}</button>'
        for f in FILTERS
    )
    cards = "\n".join(card_html(it, photo_of[it["listing_id"]][0]) for it in items)
    delivery_href = (f"sms:{SMS_PHONE}?&body=" +
                     urllib.parse.quote("Hi Cade, can I get a delivery quote?"))

    categories = [
        ("Washers", "front-load-washer.jpg", "washers"),
        ("Dryers", "dryer.jpg", "dryers"),
        ("Refrigerators", "french-door-fridge.jpg", "refrigerators"),
        ("Ranges", "gas-range.jpg", "ranges"),
        ("Freezers", "chest-freezer.jpg", "freezers"),
        ("Dishwashers", "dishwasher.jpg", "dishwashers"),
        ("Ovens", "wall-oven.jpg", "ovens"),
    ]
    tiles = "\n".join(
        f'<button class="cat-tile" data-goto-filter="{key}">'
        f'<img src="images/{img}?v={ASSET_VER}" alt="{label}" loading="lazy">'
        f"<span>{label}</span></button>"
        for label, img, key in categories
    )

    featured_items = sorted(items, key=lambda it: it.get("price_num", 0), reverse=True)[:3]
    featured = "\n".join(card_html(it, photo_of[it["listing_id"]][0]) for it in featured_items)

    sold_sorted = sorted(sold, key=lambda it: it.get("sold_date", ""), reverse=True)[:4]
    sold_cards = "\n".join(
        card_html(it, photo_of[it["listing_id"]][0], sold_badge=True) for it in sold_sorted)
    sold_section = f"""<section class="wrap">
  <h2 class="section-title">Recently sold</h2>
  <p class="section-sub">These moved fast.</p>
  <div class="grid">
{sold_cards}
  </div>
</section>""" if sold_sorted else ""


    # Christmas lights strung across the top of the hero (remove in January).
    # Wire sags in 4 swags; bulb tops follow the wire (quarter points 21px,
    # midpoints 25px) so each bulb hangs from the wire by its stem.
    _light_colors = ["b-red", "b-gold", "b-green", "b-blue"]
    _light_pos = [(6.25, 21), (12.5, 25), (18.75, 21), (31.25, 21), (37.5, 25),
                  (43.75, 21), (56.25, 21), (62.5, 25), (68.75, 21), (81.25, 21),
                  (87.5, 25), (93.75, 21)]
    _bulbs = "\n".join(
        f'<span class="bulb {_light_colors[i % 4]}" '
        f'style="left:{x}%;top:{y}px;animation-delay:{(i * 0.2):.1f}s"></span>'
        for i, (x, y) in enumerate(_light_pos))
    _lights = ('<div class="xmas-lights" aria-hidden="true">\n'
        '<svg class="wire" viewBox="0 0 1200 30" preserveAspectRatio="none" aria-hidden="true">'
        '<path d="M0,4 Q150,34 300,4 Q450,34 600,4 Q750,34 900,4 Q1050,34 1200,4" '
        'fill="none" stroke="rgba(0,0,0,0.55)" stroke-width="2"/></svg>\n'
        f'{_bulbs}\n</div>')

    # Merry Christmas popup — Christmas Day 2026 ONLY (homepage only).
    # site.js gates it: shows ~1s after load, once per visitor per day
    # (localStorage date key), and never after Fri Dec 25, 2026 11:59pm CT
    # (epoch 1798264800 = midnight CT Dec 26). Safe to leave in the markup
    # after Christmas; remove with the rest of the Christmas theme in January.
    _popup_pos = [(8.33, 21), (16.67, 25), (25, 21), (41.67, 21), (50, 25),
                  (58.33, 21), (75, 21), (83.33, 25), (91.67, 21)]
    _popup_bulbs = "\n".join(
        f'<span class="bulb {_light_colors[i % 4]}" '
        f'style="left:{x}%;top:{y}px;animation-delay:{(i * 0.2):.1f}s"></span>'
        for i, (x, y) in enumerate(_popup_pos))
    _xmas_popup = f"""<div class="xmas-popup" id="xmas-popup" hidden>
  <div class="xmas-popup-backdrop" data-xmas-close></div>
  <div class="xmas-popup-card" role="dialog" aria-modal="true" aria-labelledby="xmas-popup-title" aria-describedby="xmas-popup-desc">
    <div class="xmas-lights xmas-popup-lights" aria-hidden="true">
      <svg class="wire" viewBox="0 0 1200 30" preserveAspectRatio="none" aria-hidden="true"><path d="M0,4 Q200,34 400,4 Q600,34 800,4 Q1000,34 1200,4" fill="none" stroke="rgba(255,255,255,0.35)" stroke-width="2"/></svg>
{_popup_bulbs}
    </div>
    <button type="button" class="xmas-popup-x" data-xmas-close aria-label="Close Merry Christmas message">&times;</button>
    <div class="xmas-popup-inner">
      <p class="xmas-popup-kicker" aria-hidden="true"><span class="xmas-star">&#10022;</span> <span class="xmas-star">&#10022;</span> <span class="xmas-star">&#10022;</span></p>
      <h2 class="xmas-popup-title" id="xmas-popup-title"><span class="xmas-popup-merry">MERRY</span> <span class="xmas-popup-christmas">CHRISTMAS!</span></h2>
      <p class="xmas-popup-from">from Cade&rsquo;s Liquidation</p>
      <p class="xmas-popup-desc" id="xmas-popup-desc">Thank you to all our customers and your families for supporting our small local business this year. We hope your day is filled with family, good food, and a little time to relax.</p>
      <button type="button" class="btn xmas-popup-btn" data-xmas-close>Merry Christmas!</button>
    </div>
  </div>
</div>"""

    # Happy New Year popup — Jan 1, 2027 ONLY (homepage only), pure
    # greeting (no promo/shop/call buttons). site.js gates it once per
    # visitor that day and fires fireworks when it closes.
    _ny_popup = f"""<div class="xmas-popup ny-popup" id="ny-popup" hidden>
  <div class="xmas-popup-backdrop" data-ny-close></div>
  <div class="xmas-popup-card ny-popup-card" role="dialog" aria-modal="true" aria-labelledby="ny-popup-title" aria-describedby="ny-popup-desc">
    <button type="button" class="xmas-popup-x" data-ny-close aria-label="Close Happy New Year message">&times;</button>
    <div class="xmas-popup-inner">
      <p class="xmas-popup-kicker" aria-hidden="true"><span class="xmas-star">&#10022;</span> <span class="xmas-star">&#10022;</span> <span class="xmas-star">&#10022;</span></p>
      <h2 class="xmas-popup-title" id="ny-popup-title"><span class="ny-popup-happy">HAPPY</span> <span class="ny-popup-newyear">NEW YEAR!</span></h2>
      <p class="xmas-popup-from">from Cade&rsquo;s Liquidation</p>
      <p class="xmas-popup-desc" id="ny-popup-desc">Thank you for supporting our small local business this past year. Here&rsquo;s to a happy, healthy 2027 for you and your family.</p>
      <button type="button" class="btn xmas-popup-btn ny-popup-btn" data-ny-close>Happy New Year!</button>
    </div>
  </div>
</div>"""

    body = f"""<section class="hero">
{_lights}
  <div class="wrap hero-inner">
    <div class="hero-copy">
      <p class="eyebrow"><span data-config="serviceArea">{esc(PLACEHOLDER_AREA)}</span> &middot; Scratch-and-dent deals</p>
      <h1 data-config="businessName">{esc(PLACEHOLDER_NAME)}</h1>
      <p class="tagline" data-config="tagline">{esc(PLACEHOLDER_TAGLINE)}</p>
      <button class="rating rating-btn" id="reviews-open" type="button" title="Read customer reviews"><span class="stars">\u2605\u2605\u2605\u2605\u2605</span> <span class="rating-text" data-config="ratingText">{esc(PLACEHOLDER_RATING)}</span></button>
      <div class="hero-cta">
        <a class="btn btn-call btn-lg" data-config-href="phoneHref" hidden>Call or text: <span data-config="phone"></span></a>
        <a class="btn btn-bundle btn-lg" href="bundle/">Build a bundle &amp; save</a>
        <a class="btn btn-book btn-lg" href="{BOOKING_URL}" target="_blank" rel="noopener">Book a viewing</a>
      </div>
      <p class="appt-note appt-note-hero">{esc(APPT_NOTE)}</p>
    </div>
    <div class="hero-collage">
      <img class="collage-main" src="images/photo-31-ge-frenchdoor-hero.jpg?v={ASSET_VER}" alt="GE French door refrigerator" fetchpriority="high">
      <img class="collage-a" src="images/photo-12-lg-set-black.jpg?v={ASSET_VER}" alt="Washer and dryer set">
      <img class="collage-b" src="images/photo-18-frigidaire-gallery.jpg?v={ASSET_VER}" alt="Refrigerator">
    </div>
  </div>
</section>
<section class="wrap">
  <div class="xmas-band holidays-band">
    <div>
      <strong><span class="xmas-star">&#10022;</span> Happy Holidays <span class="xmas-star">&#10022;</span></strong>
      <p>New appliances in stock now &mdash; every piece is one of a kind. Text Cade to claim yours before it&rsquo;s gone.</p>
    </div>
    <a class="btn btn-call btn-lg" href="#catalog">Shop the catalog</a>
  </div>
  <div class="eoy-band">
    <div>
      <strong><span class="xmas-star">&#10022;</span> END OF YEAR SALE <span class="xmas-star">&#10022;</span></strong>
      <p class="eoy-band-main">Extra 15% off all appliances &mdash; Dec 26&ndash;31. Every piece is one of a kind; text Cade to claim yours before it&rsquo;s gone.</p>
      <p class="eoy-ny-line">Ring in the New Year &mdash; Happy New Year! The sale ends Dec 31, so don&rsquo;t wait.</p>
    </div>
    <a class="btn btn-call btn-lg" href="#catalog">Shop the catalog</a>
  </div>
</section>
<section class="trustbar">
  <div class="wrap trustbar-inner">
    <div class="trust"><strong>4.9\u2605</strong><span>278+ Marketplace ratings</span></div>
    <div class="trust"><strong>14-day</strong><span>money-back guarantee</span></div>
    <div class="trust"><strong>Delivery</strong><span>available for a charge</span></div>
    <div class="trust"><strong>Inspected</strong><span>every item checked</span></div>
  </div>
</section>
<section class="wrap">
  <h2 class="section-title">Shop by category</h2>
  <div class="cat-tiles">{tiles}</div>
</section>
<section class="wrap">
  <h2 class="section-title">Featured deals</h2>
  <div class="grid featured-grid">{featured}</div>
</section>
<section class="wrap">
  <h2 class="section-title">How buying works</h2>
  <div class="steps">
    <div class="step"><span class="step-n">1</span><div><strong>Browse the catalog</strong><p>Every listing has real photos, the price, and what it would cost new.</p></div></div>
    <div class="step"><span class="step-n">2</span><div><strong>Call or text Cade</strong><p>Ask questions or claim it before someone else does &mdash; each piece is one of a kind.</p></div></div>
    <div class="step"><span class="step-n">3</span><div><strong>Pick up or get delivery</strong><p>See it by appointment at the warehouse, or have it delivered for a charge.</p></div></div>
  </div>
</section>
<section class="wrap" id="catalog">
  <h2 class="section-title">Full catalog</h2>
  <div class="catalog-toolbar">
    <input type="search" id="catalog-search" placeholder="Search appliances..." aria-label="Search appliances">
  </div>
  <div class="filters">{filters}</div>
  <div class="grid" id="catalog-grid">
{cards}
  </div>
  <p class="grid-empty" id="grid-empty" hidden>No items match right now.</p>
</section>
{sold_section}
<section class="wrap">
  <div class="bundle-promo">
    <div>
      <strong>One family, three local businesses</strong>
      <p>My mom runs Lace &amp; Hide Mercantile in McLean and my dad Gus sells cars at Green Hyundai in Springfield. Shop with one of us, get 15% off with the others.</p>
    </div>
    <a class="btn btn-call btn-lg" href="family/">Meet the family</a>
  </div>
</section>
<section class="visit-band">
  <div class="wrap visit-inner">
    <img src="images/warehouse-2.jpg?v={ASSET_VER}" alt="Our warehouse stocked with appliances" loading="lazy">
    <div class="visit-copy">
      <h2>Come see it in person</h2>
      <p>Our warehouse is stocked with washers, dryers, refrigerators, ranges and more
      &mdash; all inspected and priced to move.</p>
      <p class="appt-note">{esc(APPT_NOTE)}</p>
      <p class="visit-address"><a class="directions-link" href="https://www.google.com/maps/dir/?api=1&amp;destination=Cade%27s+Liquidation+1206+S+Adelaide+St+Suite+7+Normal+IL+61761" target="_blank" rel="noopener">{esc(ADDRESS_SHORT)} &mdash; get directions</a><br>{esc(ADDRESS_NOTE)}</p>
      <div class="hero-cta" style="margin-top:16px">
        <a class="btn btn-call btn-lg" data-config-href="phoneHref" hidden>Call or text: <span data-config="phone"></span></a>
      </div>
    </div>
  </div>
</section>
<section class="wrap">
  <div class="delivery-band">
    <div>
      <strong>Need it delivered?</strong>
      <p><strong>$50 flat</strong> &mdash; delivery to your door anywhere in Bloomington-Normal, IL on appliances bought from Cade&rsquo;s Liquidation.</p>
      <p class="delivery-fine">Bought an appliance or large furniture piece somewhere else? Pickup + delivery starts at $139, delivery + basic hookup at $159, and install-only at $99. <a href="delivery-install/" class="delivery-link">See delivery &amp; install pricing &rarr;</a></p>
    </div>
    <a class="btn btn-call" href="{delivery_href}">Text Cade for a quote</a>
  </div>
</section>
<section class="wrap">
  <div class="bundle-promo">
    <div>
      <strong>Landlords &amp; property managers</strong>
      <p>Liquidation prices, bundle discounts, and delivery + installation &mdash; fill a vacancy without paying retail.</p>
    </div>
    <a class="btn btn-call btn-lg" href="landlords/">Get a landlord quote</a>
  </div>
</section>
{reviews_modal(load_reviews())}\n{_xmas_popup}\n{_ny_popup}"""
    local_ld = json.dumps({
        "@context": "https://schema.org",
        "@type": "Store",
        "name": PLACEHOLDER_NAME,
        "description": PLACEHOLDER_TAGLINE,
        "telephone": "+13094344800",
        "url": SITE_URL + "/",
        "image": f"{SITE_URL}/images/og-share.png",
        "address": {
            "@type": "PostalAddress",
            "streetAddress": "1206 S Adelaide St Suite 7",
            "addressLocality": "Normal",
            "addressRegion": "IL",
            "addressCountry": "US",
        },
        "areaServed": PLACEHOLDER_AREA,
        "aggregateRating": {
            "@type": "AggregateRating",
            "ratingValue": "4.9",
            "reviewCount": "278",
        },
        "priceRange": "$",
    }, indent=2)
    return page_shell(
        f"{PLACEHOLDER_NAME} | Discount Appliances in {PLACEHOLDER_AREA}",
        f"Shop new and scratch-and-dent washers, dryers, refrigerators, ranges, "
        f"freezers, dishwashers and ovens at liquidation prices in {PLACEHOLDER_AREA}. "
        f"14-day money-back guarantee.",
        body, "catalog",
        og_image="og-share.png", page_url="",
        json_ld=local_ld, preload="photo-31-ge-frenchdoor-hero.jpg")


def related_items(item, items, n=4):
    """Up to n active listings similar to `item`: same category first,
    then everything else. Never the item itself."""
    same = [it for it in items
            if it["listing_id"] != item["listing_id"]
            and it.get("status") != "sold"
            and it["category"] == item["category"]]
    rest = [it for it in items
            if it["listing_id"] != item["listing_id"]
            and it.get("status") != "sold"
            and it["category"] != item["category"]]
    return (same + rest)[:n]


def seo_title(item):
    """Title tag for a listing page, kept within ~70 chars for search engines."""
    suffix = f" | {PLACEHOLDER_NAME}"
    base = f"{item['title']}{suffix}"
    if len(base) <= 70:
        return base
    budget = 70 - len(suffix) - 1  # room for the ellipsis
    t = item["title"][:budget].rsplit(" ", 1)[0]
    return f"{t}\u2026{suffix}"


def build_detail(item, descriptions, photo_files, items, photo_of):
    desc = descriptions.get(item["listing_id"], "")
    desc_html = desc_to_html(desc)
    if not desc_html:
        desc_html = ("<p>Contact us for full details, dimensions, and current "
                     "availability on this item.</p>")
    stock_badge = ('<span class="stock-badge">Stock photo &mdash; not the actual unit</span>'
                   if photo_files[0] in STOCK_PHOTOS else "")
    # Pending wins: no 15% OFF image badge when sale-pending (banner shows).
    if has_sale(item) and not item.get("pending"):
        stock_badge += '<span class="eoy-badge">15% OFF</span>'
    if len(photo_files) > 1:
        main = photo_files[0]
        total = len(photo_files)
        collapsed = total > 5
        thumb_btns = []
        for i, pf in enumerate(photo_files[1:], start=1):
            cls = "thumb"
            extra = ""
            if collapsed and i == 5:
                cls += " thumb-more"
                extra = f' data-remaining="{total - 5}"'
            thumb_btns.append(
                f'<button class="{cls}"{extra} data-full="../../images/{esc(pf)}?v={ASSET_VER}">'
                f'<img src="../../images/{esc(pf)}?v={ASSET_VER}" alt="{esc(item["title"])} - photo {i + 1}"></button>'
            )
        thumbs = "\n".join(thumb_btns)
        gallery = f"""<div class="gallery">{stock_badge}
      <img id="gallery-main" src="../../images/{esc(main)}?v={ASSET_VER}" alt="{esc(item['title'])}">
      <span class="zoom-hint">Tap to zoom</span>
      <div class="thumbs{" collapsed" if collapsed else ""}">{thumbs}</div>
    </div>"""
    else:
        gallery = (f'<div class="gallery">{stock_badge}<img id="gallery-main" src="../../images/{esc(photo_files[0])}?v={ASSET_VER}" '
                   f'alt="{esc(item["title"])}"><span class="zoom-hint">Tap to zoom</span></div>')
    mp_url = item.get("url", "")
    mp_button = (f'<a class="btn btn-fb btn-lg" href="{esc(mp_url)}">View this listing on Facebook Marketplace</a>'
                 if mp_url else "")
    cond = "Scratch & Dent" if DAMAGE_RE.search(desc) else item.get("condition", "New")
    sold = item.get("status") == "sold"
    sold_banner = ('<div class="sold-banner">This item has sold &mdash; '
                   '<a href="../../">browse the current catalog</a></div>'
                   if sold else "")
    pending_banner = ('<div class="pending-banner">Sale pending &mdash; someone is '
                      'coming to look at this one. Text Cade to get in line if '
                      'it falls through.</div>'
                      if item.get("pending") and not sold else "")
    one_only = ("" if sold else
                '<p class="one-only">Multiple available &mdash; same model, dents in different spots.</p>'
                if item.get("multi") else
                '<p class="one-only">One only &mdash; when it&rsquo;s gone, it&rsquo;s gone.</p>')
    ask_body = urllib.parse.quote(
        f"Hi Cade, is this still available? {item['title']} ({item['price']})")
    ask_href = f"sms:{SMS_PHONE}?&body={ask_body}"
    ask_sale_attr = ""
    if has_sale(item):
        ask_sale_body = urllib.parse.quote(
            f"Hi Cade, is this still available? {item['title']} "
            f"({item['sale_price']} End of Year Sale, was {item['price']})")
        ask_sale_attr = f' data-eoy-href="sms:{SMS_PHONE}?&body={ask_sale_body}"'
    dropped = (item.get("prev_price_num") or 0) > (item.get("price_num") or 0)
    drop_line = (f'<p class="price-drop eoy-hide-on-sale">Price dropped from {esc(item["prev_price"])}</p>'
                 if dropped and not sold and not item.get("orig_price_num") else "")
    orig_num = item.get("orig_price_num") or 0
    orig_html = (f'<p class="retail-lg">Retail <s>${orig_num:,.0f}</s></p>'
                 if orig_num and orig_num > (item.get("price_num") or 0) else "")
    sale_perk = ('<p class="sale-perk eoy-sale-only">End of Year Sale: extra 15% off all appliances, Dec 26&ndash;31. '
                 'The sale price above is the price through Dec 31 &mdash; text Cade to claim it.</p>'
                 if has_sale(item, sold) else "")
    booking_url = f"{BOOKING_URL}/?item={urllib.parse.quote(item['title'])}"
    cta = ("" if sold else f"""<div class="detail-cta">
      <div class="detail-cta-main">
        <a class="btn btn-call btn-lg" data-config-href="phoneHref" hidden>Call or text about this item: <span data-config="phone"></span></a>
        <a class="btn btn-book btn-lg" href="{booking_url}" target="_blank" rel="noopener">Book a viewing</a>
        {mp_button}
      </div>
      <div class="detail-cta-sub">
        <a class="btn btn-ghost" href="{ask_href}"{ask_sale_attr}>Is this still available?</a>
        <button type="button" class="btn btn-ghost" id="share-listing">Share this listing</button>
      </div>
    </div>""")
    body = f"""<div class="wrap detail">
  <p class="breadcrumb"><a href="../../">&larr; Back to catalog</a></p>
  {sold_banner}{pending_banner}
  {gallery}
  <div class="detail-info">
    <span class="badge">{esc(item['category'])}</span>
    <h1>{esc(item['title'])}</h1>
    {orig_html or retail_html(item['listing_id'], item.get('price_num', 0), size="lg")}
    <p class="price price-lg">{price_html(item, large=True, sold=sold)}</p>
    {drop_line}
    {savings_html(item['listing_id'], item.get('price_num', 0))}
    {one_only}
    {sale_perk}
    <div class="description" id="listing-desc">{desc_html}</div>
    <button type="button" class="desc-toggle" id="desc-toggle" hidden>View more</button>
    <dl class="facts">
      <div><dt>Condition</dt><dd>{esc(cond)}</dd></div>
      <div><dt>Category</dt><dd>{esc(item['category'])}</dd></div>
      <div><dt>Price</dt><dd>{price_html(item, sold=sold)}</dd></div>
    </dl>
    {cta}
    <p class="appt-note">{esc(APPT_NOTE)}</p>
    <p class="guarantee-note">14-day money-back guarantee &middot; Delivery available for a charge &middot; Sales tax applies<br><span class="warranty-note">{esc(WARRANTY_NOTE)}</span></p>
  </div>
</div>"""
    related = related_items(item, items)
    related_html = ""
    if related:
        cards = "\n".join(card_html(it, photo_of[it["listing_id"]][0], prefix="../../")
                          for it in related)
        related_html = f"""<section class="wrap">
  <h2 class="section-title">Similar listings</h2>
  <div class="grid">
{cards}
  </div>
</section>"""
    promo_html = ("" if sold else """<section class="wrap">
  <div class="bundle-promo">
    <div>
      <strong>Save up to 15% by bundling</strong>
      <p>Combine this with other appliances and unlock bundle discounts automatically.</p>
    </div>
    <a class="btn btn-bundle btn-lg" href="../../bundle/">Build a bundle</a>
  </div>
</section>""")
    dibs_html = (first_dibs_section("Sold page", item) if sold
                 else first_dibs_section("Listing page", item,
                                         variant="active"))
    if sold:
        body = body + dibs_html + promo_html + related_html
    else:
        body = body + promo_html + related_html + dibs_html
    product_ld = json.dumps({
        "@context": "https://schema.org",
        "@type": "Product",
        "name": item["title"],
        "image": f"{SITE_URL}/images/{photo_files[0]}",
        "description": meta_description(item, desc),
        "offers": {
            "@type": "Offer",
            "price": item.get("price_num", 0),
            "priceCurrency": "USD",
            "availability": ("https://schema.org/OutOfStock" if sold
                             else "https://schema.org/InStock"),
            "url": f"{SITE_URL}/listings/{item['listing_id']}/",
            # 14-day money-back guarantee — shown verbatim on every appliance
            # detail page, so it belongs in structured data too.
            "hasMerchantReturnPolicy": {
                "@type": "MerchantReturnPolicy",
                "applicableCountry": "US",
                "returnPolicyCategory":
                    "https://schema.org/MerchantReturnFiniteReturnWindow",
                "merchantReturnDays": 14,
            },
        },
    }, indent=2)
    return page_shell(
        seo_title(item),
        meta_description(item, desc),
        body, "catalog", prefix="../../",
        og_image=photo_files[0],
        page_url=f"listings/{item['listing_id']}/",
        json_ld=product_ld, noindex=sold)


def build_more_detail(item, descriptions, photo_files, more_items, photo_of):
    """Detail page for a More Deals (non-appliance) item. Mirrors the appliance
    detail page: photo, price, description, text-Cade CTA and Facebook button.
    No retail/savings lines and no 'one only' note — quantities vary on these."""
    desc = descriptions.get(item["listing_id"], "")
    desc_html = desc_to_html(desc)
    if not desc_html:
        desc_html = ("<p>Contact us for full details, dimensions, and current "
                     "availability on this item.</p>")
    if len(photo_files) > 1:
        total = len(photo_files)
        collapsed = total > 5
        thumb_btns = []
        for i, pf in enumerate(photo_files[1:], start=1):
            cls = "thumb"
            extra = ""
            if collapsed and i == 5:
                cls += " thumb-more"
                extra = f' data-remaining="{total - 5}"'
            thumb_btns.append(
                f'<button class="{cls}"{extra} data-full="../../images/{esc(pf)}?v={ASSET_VER}">'
                f'<img src="../../images/{esc(pf)}?v={ASSET_VER}" alt="{esc(item["title"])} - photo {i + 1}"></button>'
            )
        thumbs = "\n".join(thumb_btns)
        gallery = f"""<div class="gallery">
      <img id="gallery-main" src="../../images/{esc(photo_files[0])}?v={ASSET_VER}" alt="{esc(item['title'])}">
      <span class="zoom-hint">Tap to zoom</span>
      <div class="thumbs{" collapsed" if collapsed else ""}">{thumbs}</div>
    </div>"""
    else:
        gallery = (f'<div class="gallery"><img id="gallery-main" src="../../images/{esc(photo_files[0])}?v={ASSET_VER}" '
                   f'alt="{esc(item["title"])}"><span class="zoom-hint">Tap to zoom</span></div>')
    mp_url = item.get("url", "")
    mp_button = (f'<a class="btn btn-fb btn-lg" href="{esc(mp_url)}">View this listing on Facebook Marketplace</a>'
                 if mp_url else "")
    sold = item.get("status") == "sold"
    sold_banner = ('<div class="sold-banner">This item has sold &mdash; '
                   '<a href="../../more/">browse more deals</a></div>'
                   if sold else "")
    pending_banner = ('<div class="pending-banner">Sale pending &mdash; someone is '
                      'coming to look at this one. Text Cade to get in line if '
                      'it falls through.</div>'
                      if item.get("pending") and not sold else "")
    ask_body = urllib.parse.quote(
        f"Hi Cade, is this still available? {item['title']} ({item['price']})")
    ask_href = f"sms:{SMS_PHONE}?&body={ask_body}"
    booking_url = f"{BOOKING_URL}/?item={urllib.parse.quote(item['title'])}"
    cta = ("" if sold else f"""<div class="detail-cta">
      <div class="detail-cta-main">
        <a class="btn btn-call btn-lg" data-config-href="phoneHref" hidden>Call or text about this item: <span data-config="phone"></span></a>
        <a class="btn btn-book btn-lg" href="{booking_url}" target="_blank" rel="noopener">Book a viewing</a>
        {mp_button}
      </div>
      <div class="detail-cta-sub">
        <a class="btn btn-ghost" href="{ask_href}">Is this still available?</a>
        <button type="button" class="btn btn-ghost" id="share-listing">Share this listing</button>
      </div>
    </div>""")
    body = f"""<div class="wrap detail">
  <p class="breadcrumb"><a href="../../more/">&larr; Back to More Deals</a></p>
  {sold_banner}{pending_banner}
  {gallery}
  <div class="detail-info">
    <span class="badge">{esc(item['category'])}</span>
    <h1>{esc(item['title'])}</h1>
    <p class="price price-lg">{esc(item['price'])}</p>
    <div class="description" id="listing-desc">{desc_html}</div>
    <button type="button" class="desc-toggle" id="desc-toggle" hidden>View more</button>
    <dl class="facts">
      <div><dt>Condition</dt><dd>{esc(item.get('condition', 'New') or 'New')}</dd></div>
      <div><dt>Category</dt><dd>{esc(item['category'])}</dd></div>
      <div><dt>Price</dt><dd>{esc(item['price'])}</dd></div>
    </dl>
    {cta}
    <p class="appt-note">{esc(APPT_NOTE)}</p>
    <p class="guarantee-note">Furniture, decor &amp; overstock finds &middot; Delivery available for a charge</p>
  </div>
</div>"""
    others = [it for it in more_items if it["listing_id"] != item["listing_id"]
              and it.get("status") != "sold"][:4]
    related_html = ""
    if others and not sold:
        cards = "\n".join(more_card_html(it, photo_of[it["listing_id"]][0],
                                         descriptions.get(it["listing_id"], ""),
                                         prefix="../../")
                          for it in others)
        related_html = f"""<section class="wrap">
  <h2 class="section-title">More deals</h2>
  <div class="grid">
{cards}
  </div>
</section>"""
    dibs_html = (first_dibs_section("Sold page", item) if sold
                 else first_dibs_section("Listing page", item,
                                         variant="active"))
    body = body + (dibs_html + related_html if sold
                  else related_html + dibs_html)
    product_ld = json.dumps({
        "@context": "https://schema.org",
        "@type": "Product",
        "name": item["title"],
        "image": f"{SITE_URL}/images/{photo_files[0]}",
        "description": meta_description(item, desc),
        "offers": {
            "@type": "Offer",
            "price": item.get("price_num", 0),
            "priceCurrency": "USD",
            "availability": ("https://schema.org/OutOfStock" if sold
                             else "https://schema.org/InStock"),
            "url": f"{SITE_URL}/listings/{item['listing_id']}/",
        },
    }, indent=2)
    return page_shell(
        seo_title(item),
        meta_description(item, desc),
        body, "more", prefix="../../",
        og_image=photo_files[0],
        page_url=f"listings/{item['listing_id']}/",
        json_ld=product_ld, noindex=sold,
        fine_print="Delivery available for a charge")


def build_about(prefix="../"):
    body = f"""<div class="wrap prose">
  <h1>About us</h1>
  <p data-config="aboutText">{esc(PLACEHOLDER_ABOUT)}</p>
  <h2>Meet Cade</h2>
  <div class="owner">
    <img src="{prefix}images/cade.jpg" alt="Cade McClellan, owner of Cade's Liquidation" loading="lazy">
    <div>
      <p>I&rsquo;m <strong>Cade McClellan</strong> &mdash; I&rsquo;ve lived in Bloomington, Illinois
      practically my whole life, and I&rsquo;m currently at ISU working toward my Bachelor of Science
      degree. I&rsquo;ve always had an entrepreneur mindset and a real fascination with businesses
      and having my own.</p>
      <p>Growing up I did every side hustle I could get my hands on &mdash; mowing grass, working on
      cars, computer programming. When I graduated high school in 2023, I went out on a limb and bought
      my first pallets of liquidation, had them shipped to my parents&rsquo; house, and set up shop
      under a carport in the backyard.</p>
      <p>Over the past three years I&rsquo;ve kept building the business while going to college full
      time. The plan is to turn it into a full-time store after graduation.</p>
    </div>
  </div>
  <figure class="about-photo">
    <img src="{prefix}images/warehouse-1.jpg" alt="Inside our appliance warehouse" loading="lazy">
    <figcaption>Inside the warehouse &mdash; new inventory arrives regularly.</figcaption>
  </figure>
  <p>We specialize in <strong>scratch-and-dent</strong> appliances: brand-new units with
  small cosmetic dings or dents (usually on the sides, where you'll never see them)
  sold at a fraction of retail. We also carry new in-box and gently used appliances.</p>
  <h2>What we sell</h2>
  <ul>
    <li>Washers &amp; dryers (top-load, front-load, gas and electric)</li>
    <li>Refrigerators (French door, side-by-side, top-freezer)</li>
    <li>Ranges (gas and electric, including models with Air Fry)</li>
    <li>Chest freezers</li>
    <li>Dishwashers</li>
    <li>Wall ovens and double ovens</li>
  </ul>
  <h2>How buying works</h2>
  <p>Browse the catalog, find something you like, and get in touch. <strong>{esc(APPT_NOTE)}</strong>
  We&rsquo;re located at <a class="directions-link" href="https://www.google.com/maps/dir/?api=1&amp;destination=Cade%27s+Liquidation+1206+S+Adelaide+St+Suite+7+Normal+IL+61761" target="_blank" rel="noopener">{esc(ADDRESS_SHORT)}</a> (back parking lot, Suite 7, behind Popejoy).
  Every sale includes our 14-day money-back guarantee. Delivery is available for a charge, and sales tax
  applies. Serving <span data-config="serviceArea">{esc(PLACEHOLDER_AREA)}</span> and
  surrounding areas.</p>
  <h2>Part of a family of businesses</h2>
  <p>Cade&rsquo;s Liquidation is one of three family-run businesses in central
  Illinois &mdash; his mom runs a western boutique on Route 66 in McLean, and
  his dad sells cars in Springfield.
  <a href="{prefix}family/">Meet the family businesses &rarr;</a></p>
  <div class="hero-cta">
    <a class="btn btn-call btn-lg" data-config-href="phoneHref" hidden>Call or text: <span data-config="phone"></span></a>
    <a class="btn btn-fb btn-lg" data-config-href="facebookGroupUrl" hidden>Facebook group: <span data-config="facebookGroupName"></span></a>
  </div>
</div>"""
    return page_shell(
        f"About | {PLACEHOLDER_NAME}",
        f"About {PLACEHOLDER_NAME}: new, scratch-and-dent and used appliances "
        f"at liquidation prices in {PLACEHOLDER_AREA}.",
        body, "about",
        og_image="og-share.png", page_url="about/", prefix="../")


def build_guide(g, items, photo_of):
    slug = g["slug"]
    sections = "\n".join(
        f"<h2>{h}</h2>\n{body}" for h, body in g["sections"])
    listings_html = ""
    if g.get("category"):
        cats = [g["category"]]
        if g["category"] in ("Washers", "Dryers"):
            cats.append("Washers & Dryers")
        cat_items = [it for it in items if it["category"] in cats]
        if cat_items:
            cards = "\n".join(
                card_html(it, photo_of[it["listing_id"]][0], prefix="../../")
                for it in cat_items)
            listings_html = f"""<h2>Current {esc(g["category"]).lower()} in stock</h2>
<p>Live inventory &mdash; when it's gone, it's gone.</p>
<div class="grid">
{cards}
</div>"""
        else:
            listings_html = (f"<h2>Current {esc(g['category']).lower()} in stock</h2>"
                             "<p>Nothing in this category at the moment &mdash; "
                             '<a href="../../#catalog">check the full catalog</a> '
                             "or text us and we'll keep an eye out.</p>")
    others = [o for o in GUIDES if o["slug"] != slug]
    more = "\n".join(
        f'<a href="../{o["slug"]}/">{esc(o["h1"])}</a>'
        for o in others)
    cta = ("""<div class="guide-cta">
      <strong>Found what you need?</strong>
      <p>Every unit is tested before it's listed and backed by a 14-day money-back guarantee.</p>
      <div class="hero-cta">
        <a class="btn btn-call btn-lg" data-config-href="phoneHref" hidden>Call or text: <span data-config="phone"></span></a>
        <a class="btn btn-bundle btn-lg" href="../../bundle/">Build a bundle &amp; save</a>
      </div>
    </div>""" if g.get("cta") else "")
    body = f"""<div class="wrap guide">
  <p class="breadcrumb"><a href="../../">&larr; Back to home</a></p>
  <h1>{esc(g["h1"])}</h1>
  <div class="guide-intro">{g["intro"]}</div>
  {sections}
  {listings_html}
  {cta}
  <div class="more-guides">
    <strong>More buying guides</strong>
    <nav>{more}</nav>
  </div>
</div>"""
    return page_shell(g["title"], g["meta"], body, "", prefix="../../",
                      og_image="og-share.png", page_url=f"guides/{slug}/")


def html_to_text(s):
    """Crude HTML -> plain text for llms-full.txt (guides are simple markup)."""
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"</(p|li|h[1-6]|tr)>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s)
    return "\n".join(ln.strip() for ln in s.split("\n") if ln.strip())


def build_llms_full(appliances, more_items):
    """Full-content companion to llms.txt (the llms-full.txt convention).
    Regenerated on every build so the inventory section never goes stale."""
    parts = []
    with open(os.path.join(HERE, "llms.txt")) as f:
        parts.append(f.read().rstrip())
    parts.append("\n---\n\n# Full content\n")
    parts.append("What follows is the complete text of the site's buying guides, "
                 "plus the current inventory as of this build.\n")
    for g in GUIDES:
        parts.append(f"\n## {html_to_text(g['h1'])}\n")
        parts.append(f"URL: {SITE_URL}/guides/{g['slug']}/\n")
        parts.append(html_to_text(g["intro"]) + "\n")
        for heading, body in g["sections"]:
            parts.append(f"\n### {html_to_text(heading)}\n")
            parts.append(html_to_text(body) + "\n")
    parts.append("\n## Current inventory\n")
    parts.append("(One only per appliance — when it's gone, it's gone. "
                 "More Deals items may have multiple available.)\n")
    for it in appliances:
        parts.append(f"- {it.get('title', '')} — {it.get('price', '')} "
                     f"({it.get('category', '')}) — "
                     f"{SITE_URL}/listings/{it['listing_id']}/")
    if more_items:
        parts.append("\n### More Deals (furniture, decor & overstock)\n")
        for it in more_items:
            parts.append(f"- {it.get('title', '')} — {it.get('price', '')} "
                         f"({it.get('category', '')}) — "
                         f"{SITE_URL}/listings/{it['listing_id']}/")
    return "\n".join(parts).rstrip() + "\n"


def build_faq():
    faqs = [
        ("What is your return policy?",
         "Every appliance comes with a 14-day money-back guarantee. If something "
         "isn't right, let us know within 14 days and we'll make it right. "
         '<a href="../returns/">Read the full return policy &rarr;</a>'),
        ("Do you deliver?",
         "Yes — delivery is $50 flat to your door anywhere in Bloomington-Normal, IL "
         "on appliances bought from Cade's Liquidation. Outside the area, contact us "
         "for a quote. Bought an appliance or large furniture piece somewhere else? "
         "Pickup + delivery starts at $139 and install-only at $99 — "
         '<a href="../delivery-install/">see delivery &amp; install pricing &rarr;</a>'),
        ("Does sales tax apply?",
         "Yes, sales tax applies to all purchases."),
        ("What does \"scratch-and-dent\" mean?",
         "These are brand-new appliances with minor cosmetic imperfections — "
         "usually small dings or dents on the sides. They work like new and are "
         "priced well below retail because of the cosmetic flaws."),
        ("Is there a warranty?",
         WARRANTY_NOTE + " Some listings include a manufacturer warranty — check "
         "the item description for details."),
        ("Do I need an appointment to come see something?",
         APPT_NOTE),
        ("What condition are the appliances in?",
         "Most of our inventory is new (including scratch-and-dent). We also carry "
         "select gently used items, always clearly marked with their condition."),
        ("How do I buy an item?",
         "Find an appliance in the catalog and contact us. We'll confirm "
         "availability and arrange pickup or delivery."),
        ("Where are you located?",
         f"We serve {PLACEHOLDER_AREA} and the surrounding areas. Contact us for "
         "pickup details."),
    ]
    items_html = "\n".join(
        f"<details><summary>{esc(q)}</summary><p>{a}</p></details>"
        for q, a in faqs
    )
    # escape answers that contain the placeholder area already handled above
    body = f"""<div class="wrap prose">
  <h1>FAQ &amp; Policies</h1>
{items_html}
</div>"""
    return page_shell(
        f"FAQ & Policies | {PLACEHOLDER_NAME}",
        "Policies: 14-day money-back guarantee, delivery available for a charge, "
        "sales tax applies. Answers about scratch-and-dent appliances.",
        body, "faq",
        og_image="og-share.png", page_url="faq/", prefix="../")


def build_returns():
    body = """<div class="wrap prose">
  <h1>Return policy</h1>
  <p>Every appliance we sell comes with a <strong>14-day money-back guarantee</strong>.
  If something isn't right, let us know within 14 days of your purchase and we'll
  make it right.</p>
  <h2>How it works</h2>
  <ul>
    <li>The guarantee covers <strong>appliances</strong> &mdash; washers, dryers,
    refrigerators, ranges, freezers, dishwashers, and wall ovens.</li>
    <li>You have <strong>14 days</strong> from the day you buy it to let us know
    something isn't right.</li>
    <li>Call or text us and we'll make it right &mdash; including a refund if
    that's what it takes.</li>
  </ul>
  <h2>What isn't covered</h2>
  <p>New and scratch-and-dent appliances may come with a 1-year manufacturer
  warranty, but a warranty is not guaranteed. Some listings include a manufacturer
  warranty &mdash; check the item description for details.</p>
  <p>Furniture, decor, and overstock finds (our More Deals items) are not covered
  by the 14-day guarantee &mdash; if you have a question about an item, ask us
  before you buy and we'll tell you straight.</p>
  <div class="hero-cta">
    <a class="btn btn-call btn-lg" data-config-href="phoneHref" hidden>Call or text: <span data-config="phone"></span></a>
    <a class="btn btn-bundle btn-lg" href="../">Browse the catalog</a>
  </div>
</div>"""
    return page_shell(
        f"Return policy | {PLACEHOLDER_NAME}",
        "Our return policy: every appliance comes with a 14-day money-back "
        "guarantee. If something isn't right, let us know within 14 days and "
        "we'll make it right.",
        body, "",
        og_image="og-share.png", page_url="returns/", prefix="../")


def build_privacy():
    body = """<div class="wrap prose">
  <h1>Privacy Policy</h1>
  <p><strong>Effective December 11, 2026.</strong> Cade's Liquidation is operated
  by Gold Hill Sales LLC. This policy explains what information we collect through
  cadesliquidation.com, our appointment scheduler, and related customer communications,
  and how we use it.</p>
  <h2>Information we collect</h2>
  <ul>
    <li><strong>Contact and appointment information</strong> you provide, such as your
    name, cell phone number, email address, the item you want to see, appointment
    details, and notes.</li>
    <li><strong>Customer-service information</strong> from calls, texts, emails, forms,
    purchases, deliveries, returns, and warranty or service questions.</li>
    <li><strong>Transaction information</strong> needed to complete a sale. Card payments
    are processed by our payment provider; we do not store full card numbers on this
    website.</li>
    <li><strong>Website information</strong>, such as pages visited, device/browser type,
    and approximate location, collected through cookies and analytics tools to understand
    and improve the website.</li>
  </ul>
  <h2>How we use information</h2>
  <ul>
    <li>To respond to questions and provide customer service.</li>
    <li>To schedule, confirm, remind you about, reschedule, or cancel appointments.</li>
    <li>To complete purchases, deliveries, returns, and related records.</li>
    <li>To operate, secure, and improve our website and business.</li>
    <li>To meet legal, tax, accounting, and safety obligations.</li>
  </ul>
  <h2>Text messages</h2>
  <p>If you provide your cell phone number and agree to receive texts, we may send
  appointment requests, confirmations, reminders, rescheduling or cancellation notices,
  and customer-service messages. Message frequency varies. Message and data rates may
  apply. Reply <strong>STOP</strong> to opt out or <strong>HELP</strong> for help.
  Consent to receive text messages is not a condition of purchase.</p>
  <p><strong>Mobile information and text-message opt-in data will not be sold or shared
  with third parties or affiliates for their marketing or promotional purposes.</strong>
  We may share information with service providers that help us send messages or operate
  our systems, only as needed to provide those services.</p>
  <h2>Sharing information</h2>
  <p>We do not sell personal information. We may share information with service providers
  that help us operate the website, scheduler, payments, communications, analytics, and
  business records; when required by law; to protect our rights, customers, or property;
  or as part of a sale or transfer of the business.</p>
  <h2>Cookies and analytics</h2>
  <p>We use cookies and similar technologies for website functionality and analytics.
  You can limit cookies through your browser settings, although some website features
  may not work as intended.</p>
  <h2>Retention and security</h2>
  <p>We keep information only as long as reasonably needed for the purposes above,
  including legal, tax, accounting, and dispute-resolution needs. We use reasonable
  safeguards, but no website or electronic transmission is completely secure.</p>
  <h2>Your choices</h2>
  <p>You may ask us to access, correct, or delete personal information we hold about you,
  subject to legal and business-record requirements. You may opt out of text messages at
  any time by replying STOP.</p>
  <h2>Children</h2>
  <p>Our website and services are intended for adults and are not directed to children
  under 13.</p>
  <h2>Changes</h2>
  <p>We may update this policy from time to time. The updated version will be posted on
  this page with a new effective date.</p>
  <h2>Contact us</h2>
  <p>Cade's Liquidation / Gold Hill Sales LLC<br>
  1206 S Adelaide St Suite 7, Normal, IL 61761<br>
  <a href="tel:+13094344800">(309) 434-4800</a><br>
  <a href="mailto:contact@cadesliquidation.com">contact@cadesliquidation.com</a></p>
</div>"""
    return page_shell(
        f"Privacy Policy | {PLACEHOLDER_NAME}",
        "Privacy Policy for Cade's Liquidation, including appointment and text-message privacy.",
        body, "", og_image="og-share.png", page_url="privacy/", prefix="../")


def build_terms():
    body = """<div class="wrap prose">
  <h1>Terms &amp; Conditions</h1>
  <p><strong>Effective December 11, 2026.</strong> These Terms &amp; Conditions apply to
  cadesliquidation.com, our appointment scheduler, customer communications, and purchases
  from Cade's Liquidation, operated by Gold Hill Sales LLC. By using the website or
  scheduler, you agree to these terms.</p>
  <h2>Products, prices, and availability</h2>
  <p>Many items are one of a kind and may sell before an appointment. Listings, prices,
  descriptions, photos, and availability may change or contain errors, and an item is not
  reserved unless we expressly confirm that it is held for you. Prices do not include
  applicable sales tax or delivery charges unless stated otherwise.</p>
  <h2>Appointments</h2>
  <p>Submitting an appointment request does not guarantee the requested time or hold an
  item. An appointment is set only after we confirm it. Please arrive on time and let us
  know as soon as possible if you need to reschedule or cancel. We may reschedule or
  cancel an appointment when reasonably necessary.</p>
  <h2>Purchases, delivery, and returns</h2>
  <p>Delivery is available for a charge where offered. Delivery timing, placement,
  installation, haul-away, and related services are only included when expressly agreed.
  Appliance purchases are covered by our <a href="../returns/">14-day money-back
  guarantee</a> as described on the return policy page. More Deals furniture, decor, and
  overstock items are not covered by that guarantee unless stated otherwise in writing.
  Manufacturer warranties, when available, are provided by the manufacturer and are not
  guaranteed unless the listing says so.</p>
  <h2>Text-message terms</h2>
  <p>By providing your cell phone number and checking the consent box in our appointment
  scheduler, you agree to receive appointment-related and customer-service text messages
  from Cade's Liquidation, including request updates, confirmations, reminders, and
  rescheduling or cancellation notices. Message frequency varies. Message and data rates
  may apply. Reply <strong>STOP</strong> to opt out or <strong>HELP</strong> for help.
  Consent is not a condition of purchase. Carriers are not liable for delayed or
  undelivered messages.</p>
  <h2>Website use</h2>
  <p>You agree not to misuse the website or scheduler, submit false information, interfere
  with their operation or security, or use them for unlawful purposes. Website content,
  photos, logos, and listings may not be copied for commercial use without permission.</p>
  <h2>Disclaimer and limitation of liability</h2>
  <p>The website and scheduler are provided on an &ldquo;as is&rdquo; and &ldquo;as
  available&rdquo; basis. To the fullest extent allowed by law, Cade's Liquidation and
  Gold Hill Sales LLC are not liable for indirect, incidental, or consequential damages
  arising from use of the website, scheduler, or text messages. Nothing in these terms
  limits rights or remedies that cannot be limited under applicable law, or the return
  rights stated in our return policy.</p>
  <h2>Privacy</h2>
  <p>Our <a href="../privacy/">Privacy Policy</a> explains how we collect, use, and share
  personal information, including mobile numbers and text-message opt-in data.</p>
  <h2>Governing law and changes</h2>
  <p>These terms are governed by Illinois law. We may update them from time to time; the
  updated version will be posted on this page with a new effective date.</p>
  <h2>Contact us</h2>
  <p>Cade's Liquidation / Gold Hill Sales LLC<br>
  1206 S Adelaide St Suite 7, Normal, IL 61761<br>
  <a href="tel:+13094344800">(309) 434-4800</a><br>
  <a href="mailto:contact@cadesliquidation.com">contact@cadesliquidation.com</a></p>
</div>"""
    return page_shell(
        f"Terms & Conditions | {PLACEHOLDER_NAME}",
        "Terms and Conditions for Cade's Liquidation, including appointments and text messages.",
        body, "", og_image="og-share.png", page_url="terms/", prefix="../")


def build_contact():
    cfg = json.load(open(os.path.join(HERE, "config.json")))
    email = cfg.get("email", "contact@cadesliquidation.com")
    body = f"""<div class="wrap prose">
  <h1>Contact us</h1>
  <p>Question about a product, want to book a visit, or talking bulk orders?
  Reach out &mdash; we usually reply the same day.</p>
  <div class="contact-grid">
    <a class="contact-card" data-config-href="phoneHref" hidden>
      <strong>Call or text</strong>
      <span data-config="phone"></span>
    </a>
    <a class="contact-card" data-config-href="emailHref" hidden>
      <strong>Email</strong>
      <span data-config="email"></span>
    </a>
    <a class="contact-card" href="{BOOKING_URL}" target="_blank" rel="noopener">
      <strong>Book a viewing</strong>
      <span>{esc(ADDRESS_SHORT)} &mdash; by appointment only</span>
    </a>
  </div>
  <h2>Find us</h2>
  <p><strong>By appointment only</strong> &mdash; back parking lot, Suite 7,
  behind Popejoy. {esc(ADDRESS_SHORT)} 61761. Book a viewing above
  before heading over so we&rsquo;re there to meet you.</p>
  <div class="contact-map">
    <iframe title="Map to Cade's Liquidation, 1206 S Adelaide St Suite 7, Normal, IL"
      src="https://www.google.com/maps?q=Cade%27s+Liquidation+1206+S+Adelaide+St+Suite+7+Normal+IL+61761&amp;output=embed"
      loading="lazy" referrerpolicy="no-referrer-when-downgrade"
      allowfullscreen></iframe>
  </div>
  <p class="contact-map-actions">
    <a class="btn btn-fb directions-link" href="https://www.google.com/maps/dir/?api=1&amp;destination=Cade%27s+Liquidation+1206+S+Adelaide+St+Suite+7+Normal+IL+61761" target="_blank" rel="noopener">Get directions</a>
  </p>
  <h2>Send a message</h2>
  <form class="contact-form" action="https://formsubmit.co/{esc(email)}" method="POST">
    <input type="hidden" name="_subject" value="New contact form message &mdash; Cade&apos;s Liquidation">
    <input type="hidden" name="_template" value="table">
    <input type="hidden" name="_captcha" value="false">
    <input type="hidden" name="_next" value="{SITE_URL}/thankyou/">
    <input type="hidden" name="_autoresponse" value="Thanks for reaching out to Cade&apos;s Liquidation! We got your message and will get back to you shortly.">
    <input type="text" name="_honey" class="hp" tabindex="-1" autocomplete="off" aria-hidden="true">
    <div class="form-row">
      <div class="form-field">
        <label for="cf-name">Name</label>
        <input id="cf-name" type="text" name="name" required autocomplete="name">
      </div>
      <div class="form-field">
        <label for="cf-phone">Phone <span class="opt">(optional)</span></label>
        <input id="cf-phone" type="tel" name="phone" autocomplete="tel">
      </div>
    </div>
    <div class="form-field">
      <label for="cf-email">Email</label>
      <input id="cf-email" type="email" name="email" required autocomplete="email">
    </div>
    <div class="form-field">
      <label for="cf-reason">What are you reaching out about?</label>
      <select id="cf-reason" name="reason">
        <option>Question about a product</option>
        <option>Book an appointment</option>
        <option>Delivery question</option>
        <option>Business or bulk order</option>
        <option>Other</option>
      </select>
    </div>
    <div class="form-field">
      <label for="cf-msg">Message</label>
      <textarea id="cf-msg" name="message" rows="5" required></textarea>
    </div>
    <button class="btn btn-call btn-lg" type="submit">Send message</button>
  </form>
</div>"""
    return page_shell(
        f"Contact Us | {PLACEHOLDER_NAME}",
        f"Contact {PLACEHOLDER_NAME}: call, text, or email us about products, "
        f"appointments, delivery, or bulk orders in {PLACEHOLDER_AREA}.",
        body, "contact",
        og_image="og-share.png", page_url="contact/", prefix="../")


def build_landlords():
    cfg = json.load(open(os.path.join(HERE, "config.json")))
    email = cfg.get("email", "contact@cadesliquidation.com")
    body = f"""<div class="wrap prose">
  <h1>Appliances for landlords &amp; property managers</h1>
  <p>An empty unit is losing rent every day it sits without a working fridge,
  range, or washer. Retail stores charge retail prices and make you arrange
  your own delivery. We sell new and scratch-and-dent appliances at
  liquidation prices &mdash; and we can deliver and install them, so one call
  gets the unit rent-ready.</p>
  <div class="steps">
    <div class="step"><span class="step-n">1</span><div><strong>Liquidation prices</strong><p>Brand-new appliances with a ding or scratch, priced well under retail. Your tenant cares that it works &mdash; not about a dent on the side.</p></div></div>
    <div class="step"><span class="step-n">2</span><div><strong>Delivery + installation</strong><p>Delivery is a flat $50 anywhere in Bloomington-Normal, and installation is available for an additional charge. One trip and the unit is ready to show. In an emergency &mdash; a tenant&rsquo;s fridge quits mid-lease &mdash; same-day delivery and installation is often available.*</p></div></div>
    <div class="step"><span class="step-n">3</span><div><strong>Bundle &amp; save</strong><p>Outfitting more than one unit? Bundle discounts apply automatically: 3% off 2 items, 8% off 3, and 15% off 4 or more.</p></div></div>
  </div>
  <p class="fine-print">*Same-day service depends on current stock and the day&rsquo;s schedule. An urgent fee may apply &mdash; we&rsquo;ll quote it up front before you commit.</p>
  <h2>Who this is for</h2>
  <p>Single-unit landlords, multi-family owners, student-rental managers
  turning units over between semesters, house flippers, and Airbnb hosts
  &mdash; anyone who buys appliances more than once and would rather not pay
  retail every time. Every unit is inspected and backed by our 14-day
  money-back guarantee.</p>
  <h2>Get a quote</h2>
  <p>Tell us what you need and we&rsquo;ll quote from current stock &mdash;
  usually the same day. Prefer to talk? Call or text
  <a data-config-href="phoneHref" hidden><span data-config="phone"></span></a>.</p>
  <form class="contact-form" action="https://formsubmit.co/{esc(email)}" method="POST">
    <input type="hidden" name="_subject" value="Landlord quote request &mdash; Cade&apos;s Liquidation">
    <input type="hidden" name="_template" value="table">
    <input type="hidden" name="_captcha" value="false">
    <input type="hidden" name="_next" value="{SITE_URL}/thankyou/">
    <input type="hidden" name="_autoresponse" value="Thanks for reaching out to Cade&apos;s Liquidation! We got your quote request and will get back to you shortly with pricing from current stock.">
    <input type="text" name="_honey" class="hp" tabindex="-1" autocomplete="off" aria-hidden="true">
    <div class="form-row">
      <div class="form-field">
        <label for="lf-name">Name</label>
        <input id="lf-name" type="text" name="name" required autocomplete="name">
      </div>
      <div class="form-field">
        <label for="lf-phone">Phone</label>
        <input id="lf-phone" type="tel" name="phone" required autocomplete="tel">
      </div>
    </div>
    <div class="form-row">
      <div class="form-field">
        <label for="lf-email">Email</label>
        <input id="lf-email" type="email" name="email" required autocomplete="email">
      </div>
      <div class="form-field">
        <label for="lf-company">Company <span class="opt">(optional)</span></label>
        <input id="lf-company" type="text" name="company" autocomplete="organization">
      </div>
    </div>
    <div class="form-row">
      <div class="form-field">
        <label for="lf-units">How many units do you manage?</label>
        <select id="lf-units" name="units">
          <option>1 property</option>
          <option>2&ndash;5 units</option>
          <option>6&ndash;20 units</option>
          <option>20+ units</option>
        </select>
      </div>
      <div class="form-field">
        <label for="lf-services">What do you need from us?</label>
        <select id="lf-services" name="services">
          <option>Delivery + installation</option>
          <option>Delivery only</option>
          <option>Appliances only &mdash; I&rsquo;ll pick up</option>
        </select>
      </div>
    </div>
    <div class="form-field">
      <label for="lf-msg">What appliances do you need?</label>
      <textarea id="lf-msg" name="message" rows="4" required placeholder="e.g. 2 refrigerators, 1 range, 3 washer/dryer sets &mdash; needed by Nov 1"></textarea>
    </div>
    <button class="btn btn-call btn-lg" type="submit">Request a quote</button>
  </form>
</div>"""
    return page_shell(
        f"Appliances for Landlords & Property Managers | {PLACEHOLDER_NAME}",
        f"Liquidation-price appliances for landlords and property managers "
        f"in {PLACEHOLDER_AREA}: bundle discounts, flat-rate delivery, and "
        f"installation available. Get a same-day quote.",
        body, "landlords",
        og_image="og-share.png", page_url="landlords/", prefix="../")


def build_delivery_services(draft=True):
    cfg = json.load(open(os.path.join(HERE, "config.json")))
    email = cfg.get("email", "contact@cadesliquidation.com")
    draft_banner = ('<div class="service-draft">Draft preview &mdash; not live yet</div>'
                    if draft else "")
    form_action = "#" if draft else f"https://formsubmit.co/{esc(email)}"
    body = f"""<style>
.service-draft{{background:#fff3cd;color:#664d03;text-align:center;font-weight:800;padding:10px 16px}}
.service-hero{{background:linear-gradient(135deg,#0d4f96 0%,#082f5c 100%);color:#fff;padding:58px 0 48px}}
.service-hero h1{{font-size:2.7rem;line-height:1.08;margin:0 0 14px;max-width:820px}}
.service-hero p{{font-size:1.18rem;color:rgba(255,255,255,.9);max-width:760px}}
.service-price-line{{display:flex;gap:12px;flex-wrap:wrap;margin-top:24px}}
.service-price-line span{{background:rgba(255,255,255,.13);border:1px solid rgba(255,255,255,.28);border-radius:999px;padding:9px 14px;font-weight:750}}
.service-section{{padding:38px 20px 8px}}
.service-section h2{{font-size:1.65rem;margin:0 0 8px}}
.service-intro{{color:var(--muted);max-width:780px}}
.service-grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:16px;margin:22px 0}}
.service-card{{background:#fff;border:1px solid var(--line);border-radius:16px;padding:22px;box-shadow:var(--shadow)}}
.service-card.featured{{border:2px solid var(--accent)}}
.service-card h3{{margin:0 0 8px;font-size:1.08rem}}
.service-card p{{color:var(--muted);margin:0}}
.service-price{{font-size:2rem;font-weight:850;color:var(--brand-dark);margin:14px 0 4px}}
.service-price small{{font-size:.9rem;color:var(--muted);font-weight:700}}
.service-list{{display:grid;grid-template-columns:1fr 1fr;gap:14px 34px;margin:18px 0;padding-left:22px}}
.service-list li{{margin-bottom:4px}}
.service-note{{background:#eef4fb;border:1px solid #c9ddef;border-radius:14px;padding:18px 20px;margin:22px 0}}
.service-quote{{background:#fff;border:1px solid var(--line);border-radius:16px;padding:26px;margin:24px 0 54px;box-shadow:var(--shadow)}}
.service-quote .contact-form{{max-width:none}}
@media(max-width:820px){{.service-grid{{grid-template-columns:1fr}}.service-list{{grid-template-columns:1fr}}.service-hero h1{{font-size:2.05rem}}.service-hero{{padding:42px 0 36px}}}}
</style>
{draft_banner}
<section class="service-hero">
  <div class="wrap">
    <p class="eyebrow">Bloomington-Normal delivery &amp; installation</p>
    <h1>Bought it somewhere else? We&rsquo;ll pick it up, deliver it, and hook it up.</h1>
    <p>Flat local pricing for appliances and large furniture bought anywhere &mdash;
    Facebook Marketplace, another store, or moving from one home to another.
    Pickup, in-home placement, basic hookup, and old-unit haul-away in one trip.</p>
    <div class="service-price-line">
      <span>Pickup + delivery from $139</span>
      <span>Delivery + hookup from $159</span>
      <span>Install-only from $99</span>
    </div>
  </div>
</section>

<section class="wrap service-section">
  <h2>Flat local pricing</h2>
  <p class="service-intro">Prices cover Bloomington-Normal with ground-floor or
  easy access. Send photos first and we&rsquo;ll confirm the exact price before
  booking &mdash; no hourly meter running.</p>
  <div class="service-grid">
    <article class="service-card">
      <h3>Pickup + delivery</h3>
      <div class="service-price">$139</div>
      <p>One appliance or large furniture piece picked up, delivered, and placed
      inside the home.</p>
    </article>
    <article class="service-card featured">
      <h3>Delivery + basic hookup</h3>
      <div class="service-price">$159</div>
      <p>Pickup, delivery, placement, leveling, connection to existing hookups,
      and a basic operation test.</p>
    </article>
    <article class="service-card">
      <h3>Washer &amp; dryer pair</h3>
      <div class="service-price">$229</div>
      <p>Pair pickup, delivery, placement, and basic hookup to existing
      water, drain, electric, and vent connections.</p>
    </article>
    <article class="service-card">
      <h3>Install-only</h3>
      <div class="service-price">$99</div>
      <p>Washer, electric dryer, refrigerator, freezer, or electric range
      already in place and ready to connect.</p>
    </article>
    <article class="service-card">
      <h3>Dishwasher replacement</h3>
      <div class="service-price">$179</div>
      <p>Install-only replacement using existing plumbing, electrical, drain,
      and cabinet opening.</p>
    </article>
  </div>
</section>


<section class="wrap service-section">
  <h2>Add-ons</h2>
  <ul class="service-list">
    <li><strong>Old-unit haul-away:</strong> $45 when added to delivery or install</li>
    <li><strong>Standalone haul-away:</strong> $79 garage/curbside, $99 from inside</li>
    <li><strong>Additional piece:</strong> $49 at the same pickup and delivery stops</li>
    <li><strong>Stairs:</strong> $25 per flight after ground-floor access</li>
    <li><strong>Gas reconnection:</strong> +$49 to an existing line with accessible shutoff; new flex line extra</li>
    <li><strong>Door reversal:</strong> $39</li>
    <li><strong>Outside Bloomington-Normal:</strong> quoted by distance before booking</li>
    <li><strong>Return trip:</strong> $75 if the item, access, or hookups are not ready</li>
  </ul>

  <div class="service-note">
    <strong>Basic hookup means existing connections.</strong>
    We connect, level, and test using working water, drain, electric, and vent
    hookups already in place. New hoses, cords, vents, and flex lines are extra
    or can be supplied new by the customer. We do not run new plumbing,
    electrical circuits, gas lines, or vent ducting, and we do not modify
    cabinets or counters.
  </div>

  <h2>How booking works</h2>
  <div class="steps">
    <div class="step"><span class="step-n">1</span><div><strong>Send photos</strong><p>Text photos of the item, pickup access, delivery access, stairs, doorways, and existing hookups.</p></div></div>
    <div class="step"><span class="step-n">2</span><div><strong>Get one flat price</strong><p>We confirm the total before booking. A deposit may be required for standalone pickup jobs.</p></div></div>
    <div class="step"><span class="step-n">3</span><div><strong>We handle the heavy part</strong><p>Pickup, transport, in-home placement, basic hookup, testing, and optional haul-away.</p></div></div>
  </div>
</section>

<section class="wrap service-section">
  <div class="service-quote">
    <h2>Get a delivery or install quote</h2>
    <p>Tell us what needs moved or installed and where it is going. Prefer to
    text? Call or text <a data-config-href="phoneHref" hidden><span data-config="phone"></span></a>
    and send photos for the fastest quote.</p>
    <form class="contact-form" action="{form_action}" method="POST">
      <input type="hidden" name="_subject" value="Delivery / install quote request &mdash; Cade&apos;s Liquidation">
      <input type="hidden" name="_template" value="table">
      <input type="hidden" name="_captcha" value="false">
      <input type="hidden" name="_next" value="{SITE_URL}/thankyou/">
      <input type="text" name="_honey" class="hp" tabindex="-1" autocomplete="off" aria-hidden="true">
      <div class="form-row">
        <div class="form-field"><label for="svc-name">Name</label><input id="svc-name" name="name" required autocomplete="name"></div>
        <div class="form-field"><label for="svc-phone">Phone</label><input id="svc-phone" name="phone" type="tel" required autocomplete="tel"></div>
      </div>
      <div class="form-row">
        <div class="form-field"><label for="svc-service">Service needed</label>
          <select id="svc-service" name="service">
            <option>Pickup + delivery</option>
            <option>Delivery + basic hookup</option>
            <option>Install-only</option>
            <option>Large furniture moving</option>
            <option>Old-unit haul-away</option>
            <option>Landlord / property-manager job</option>
          </select>
        </div>
        <div class="form-field"><label for="svc-item">Item</label><input id="svc-item" name="item" required placeholder="e.g. French-door refrigerator"></div>
      </div>
      <div class="form-row">
        <div class="form-field"><label for="svc-pickup">Pickup location</label><input id="svc-pickup" name="pickup_location" placeholder="Town or store"></div>
        <div class="form-field"><label for="svc-delivery">Delivery location</label><input id="svc-delivery" name="delivery_location" required placeholder="Town"></div>
      </div>
      <div class="form-field"><label for="svc-details">Details</label>
        <textarea id="svc-details" name="details" rows="4" required placeholder="Stairs, tight doorways, hookup type, old unit to haul away, timing"></textarea>
      </div>
      <button class="btn btn-call btn-lg" type="submit">Request my quote</button>
    </form>
  </div>
</section>"""
    return page_shell(
        f"Appliance Delivery, Moving & Installation | {PLACEHOLDER_NAME}",
        "Flat-rate appliance and large-furniture pickup, delivery, placement, "
        "basic hookup, installation, and haul-away in Bloomington-Normal, IL.",
        body, "services", og_image="og-share.png",
        page_url="delivery-install/", prefix="../", noindex=draft)



def build_family():
    body = f"""<div class="wrap prose">
  <h1>Our family businesses</h1>
  <p>Running a small business runs in the family. Between the three of us, we
  cover a lot of the big moments in setting up a home &mdash; the car in the
  driveway, the appliances in the kitchen and laundry room, and the western
  wear and finishing touches that make it feel like yours. If you&rsquo;re a customer of one of
  us, we&rsquo;d love for you to meet the rest of the family.</p>
  <h2>Cade&rsquo;s Liquidation &mdash; appliances (that&rsquo;s us)</h2>
  <p>New and scratch-and-dent appliances at liquidation prices in
  Bloomington-Normal, IL. Every unit is inspected and backed by our 14-day
  money-back guarantee, and delivery is available for a charge. You&rsquo;ll
  also find Cade selling on Facebook Marketplace as &ldquo;Cade
  McClellan&rdquo; &mdash; rated 4.9 stars from 278+ ratings.</p>
  <div class="hero-cta">
    <a class="btn btn-call btn-lg" href="../">Browse the catalog</a>
    <a class="btn btn-lg" href="../contact/">Contact us</a>
  </div>
  <h2>Lace &amp; Hide Mercantile &mdash; Mom&rsquo;s boutique in McLean</h2>
  <img src="../images/family-lace-hide-logo.png?v={ASSET_VER}" alt="Lace &amp; Hide Mercantile logo" loading="lazy">
  <p>Cade&rsquo;s mom, Jana McClellan, runs Lace &amp; Hide Mercantile, a
  rustic and western boutique on historic Route 66 in McLean, IL &mdash;
  right across from the Dixie Travel Plaza. Her main thing is
  western-style clothing &mdash; apparel, hats, and jewelry, including
  pieces from other vendors she carries &mdash; plus gifts and some home
  decor, and she hosts events in town. Worth the short drive from
  Bloomington-Normal, especially if your closet could use a little more
  western.</p>
  <div class="hero-cta">
    <a class="btn btn-call btn-lg" href="https://lacehidemercantile.com" target="_blank" rel="noopener">Visit lacehidemercantile.com</a>
    <a class="btn btn-fb btn-lg" href="https://www.facebook.com/share/g/1GCpD7m4h7/?mibextid=wwXIfr" target="_blank" rel="noopener">Her Facebook group</a>
  </div>
  <p class="fine-print">Find her at 417 S Clinton St, McLean, IL 61754.</p>
  <h2>Car sales &mdash; Gus McClellan at Green Hyundai of Springfield</h2>
  <img src="../images/family-green-hyundai.jpg?v={ASSET_VER}" alt="Green Hyundai of Springfield dealership" loading="lazy">
  <p>Cade&rsquo;s dad, Gus McClellan, has been selling cars at Green Hyundai
  of Springfield for about 10 years, and most of his business comes from
  repeat customers and referrals &mdash; he takes care of people, and they
  send their friends and family his way. He even pays a cash bonus for
  referrals. If you&rsquo;re car shopping around Springfield, give Gus a
  call &mdash; he&rsquo;ll treat you right.</p>
  <div class="hero-cta">
    <a class="btn btn-call btn-lg" href="tel:+12176712520">Call or text Gus: (217) 671-2520</a>
    <a class="btn btn-lg" href="https://gusatgreen.com" target="_blank" rel="noopener">Visit gusatgreen.com</a>
    <a class="btn btn-fb btn-lg" href="https://www.facebook.com/share/1K6tKdTTzo/?mibextid=wwXIfr" target="_blank" rel="noopener">Gus on Facebook</a>
  </div>
  <p class="fine-print">Find him at Green Hyundai, 601 W Stanford Ave, Springfield, IL. Want to browse inventory first? See <a href="https://www.greenhyundai.com/" target="_blank" rel="noopener">Green Hyundai&rsquo;s own website</a> &mdash; and if you stop in, ask for Gus.</p>
  <h2>Family deals</h2>
  <p>Shop with one of us, save with the others:</p>
  <ul>
    <li>Bring your Cade&rsquo;s Liquidation receipt to Lace &amp; Hide Mercantile &mdash; <strong>15% off</strong>.</li>
    <li>Buy something at Lace &amp; Hide Mercantile &mdash; <strong>15% off</strong> at Cade&rsquo;s Liquidation.</li>
    <li>Buy a car from Gus at Green Hyundai &mdash; <strong>15% off</strong> at both Cade&rsquo;s Liquidation and Lace &amp; Hide Mercantile.</li>
  </ul>
  <p class="fine-print">Family deals can&rsquo;t be combined with other sales, discounts, or promotions.</p>
  <h2>One family, three front doors</h2>
  <p>New car, new home, new fridge &mdash; life tends to bring those all at
  once. However you found us, thanks for keeping it local and keeping it in
  the family.</p>
</div>"""
    return page_shell(
        f"Our Family Businesses | {PLACEHOLDER_NAME}",
        f"Three family-run businesses in central Illinois: {PLACEHOLDER_NAME} "
        f"(scratch-and-dent appliances, Bloomington-Normal), Lace & Hide "
        f"Mercantile (Route 66 boutique, McLean), and car sales at Green "
        f"Hyundai of Springfield.",
        body, "family",
        og_image="og-share.png", page_url="family/", prefix="../")


def build_thankyou():
    body = """<div class="wrap prose">
  <h1>Message sent</h1>
  <p>Thanks for reaching out &mdash; we&apos;ll get back to you shortly.
  If it&apos;s urgent, call or text us directly:</p>
  <div class="hero-cta">
    <a class="btn btn-call btn-lg" data-config-href="phoneHref" hidden>Call or text: <span data-config="phone"></span></a>
    <a class="btn btn-lg" href="../">Back to the catalog</a>
  </div>
</div>"""
    return page_shell(
        f"Message sent | {PLACEHOLDER_NAME}",
        "Thanks for contacting Cade's Liquidation. We'll be in touch shortly.",
        body, "",
        page_url="thankyou/", noindex=True, prefix="../")


def build_bundle(items, photo_of, descriptions):
    data = [{
        "id": it["listing_id"],
        "title": it["title"],
        "price": it["price"],
        "price_num": it.get("price_num", 0),
        "sale_price": it.get("sale_price"),
        "sale_price_num": sale_price_num(it) or None,
        "category": it["category"],
        "photo": f"{photo_of[it['listing_id']][0]}?v={ASSET_VER}",
        "retail": RETAIL_PRICES.get(it["listing_id"]),
        "fuel": it.get("fuel"),
        "pending": bool(it.get("pending")),
        "color": it.get("color"),
        "description": descriptions.get(it["listing_id"], ""),
        "condition": ("Scratch & Dent"
                      if DAMAGE_RE.search(descriptions.get(it["listing_id"], ""))
                      else it.get("condition", "New")),
    } for it in items]
    cats = sorted({it["category"] for it in items})
    chips = "\n".join(
        f'<button class="bfilter{" active" if c == "All" else ""}" data-filter="{c.lower()}">{c}</button>'
        for c in ["All"] + cats)
    body = f"""<div class="wrap">
  <h1>Bundle Builder</h1>
  <p class="bundle-intro eoy-sale-only bundle-eoy-note"><strong>End of Year Sale:</strong> prices below already include the extra 15% off all appliances (Dec 26&ndash;31) &mdash; bundle discounts stack on top.</p>
  <p class="bundle-intro">Tap the appliances you want and bundle them for an automatic discount. Popular combos: a kitchen set (fridge + range + dishwasher) or a laundry pair (washer + dryer).</p>
  <div class="bundle-tiers" id="bundle-tiers"></div>
  <div class="bundle-layout">
    <div class="bundle-main">
      <div class="bundle-toolbar">
        <input type="search" id="bundle-search" placeholder="Search appliances..." aria-label="Search appliances">
        <div class="bundle-filters">{chips}</div>
      </div>
      <div class="grid bundle-grid" id="bundle-grid"></div>
      <p class="grid-empty" id="bundle-empty" hidden>No items match your search.</p>
    </div>
    <aside class="bundle-aside" id="bundle-summary" aria-live="polite"></aside>
  </div>
</div>
<div class="bundle-bar" id="bundle-bar" hidden>
  <span id="bundle-bar-text"></span>
  <a href="#bundle-summary" class="btn btn-call">Review bundle</a>
</div>
<script>var BUNDLE_ITEMS = {json.dumps(data)};</script>
<script src="../bundle.js?v={ASSET_VER}"></script>"""
    return page_shell(
        f"Bundle Builder | {PLACEHOLDER_NAME}",
        f"Build your own appliance bundle at {PLACEHOLDER_NAME} and save: "
        f"bundle discounts on washers, dryers, refrigerators, ranges and more "
        f"in {PLACEHOLDER_AREA}.",
        body, "bundles",
        og_image="og-share.png", page_url="bundle/", prefix="../")


def build_more(items, photo_of, descriptions):
    """The 'More Deals' page: everything Cade sells that isn't an appliance —
    furniture, home decor, overstock finds. Cards link to the Facebook listings
    (where the real photos live); there are no on-site detail pages for these."""
    present = [c for c in ["Furniture", "Home Decor", "Overstock"]
               if any(it["category"] == c for it in items)]
    filters = "\n".join(
        f'<button class="filter-btn{" active" if f == "All" else ""}" data-filter="{f.lower()}">{f}</button>'
        for f in ["All"] + present
    )
    cards = "\n".join(
        more_card_html(it, photo_of[it["listing_id"]][0],
                       descriptions.get(it["listing_id"], ""),
                       prefix="../")
        for it in sorted(items, key=lambda it: it.get("price_num", 0))
    )
    empty = ("<p>Nothing here right now — new overstock and furniture land "
             "here whenever Cade posts them on Facebook.</p>" if not items else "")
    body = f"""<section class="wrap">
  <h1>More Deals</h1>
  <p class="section-sub">Beyond appliances: furniture, home decor, and overstock finds at the same kind of discounts. Quantities vary by item &mdash; tap one for details and text Cade with any questions.</p>
  <div class="catalog-toolbar">
    <input type="search" id="catalog-search" placeholder="Search more deals..." aria-label="Search more deals">
  </div>
  <div class="filters">{filters}</div>
  <div class="grid" id="catalog-grid">
{cards}
  </div>
  <p class="grid-empty" id="grid-empty" hidden>No items match your search.</p>
  {empty}
</section>"""
    return page_shell(
        f"More Deals: Furniture & Overstock | {PLACEHOLDER_NAME}",
        f"Furniture, home decor, overstock and more discounted finds from "
        f"{PLACEHOLDER_NAME} in {PLACEHOLDER_AREA}. One-of-a-kind Marketplace deals.",
        body, "more",
        og_image="og-share.png", page_url="more/", prefix="../",
        fine_print="Delivery available for a charge")


def write(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(content)


# --- OpenAI / ChatGPT product feed (products.csv) ---
# Hosted at https://cadesliquidation.com/products.csv and connected to the
# ChatGPT business profile via "Use a hosted URL", so ChatGPT re-reads the
# active inventory on its own cadence. Regenerated on every site build, so
# the weekly sync and manual syncs keep it current without extra steps.
#
# Spec: OpenAI "Products" file-upload spec
# (developers.openai.com/commerce/specs/file-upload/products).
# Nine fields are required on every row: item_id, title, description, url,
# brand, seller_name, image_url, availability, price.
#
# Accuracy rules (owner's "if you're ever unsure just don't put it"):
# - brand comes ONLY from a brand name stated in the listing title. Rows
#   with no brand in the title are OMITTED, never faked — OpenAI requires
#   brand, and the unbranded furniture/decor/overstock pieces can't
#   honestly carry one.
# - Sold listings stay in the feed for 30 days as out_of_stock with
#   is_eligible_search=false, so ChatGPT drops them on its next processing
#   cycle instead of retaining the last record for up to 14 days (per
#   OpenAI's file-upload guidance). Older sold listings are omitted.
# - The 14-day guarantee / returns fields apply to appliances only; More
#   Deals rows omit them (different fine print on the site).

FEED_BRANDS = [
    "Fisher & Paykel", "Speed Queen", "Sub-Zero", "KitchenAid",
    "Frigidaire", "Electrolux", "Whirlpool", "Thermador", "Samsung",
    "Kenmore", "JennAir", "Hotpoint", "Crosley", "Maytag", "Bosch",
    "Amana", "Ashley", "Viking", "Haier", "Midea", "Danby", "Roper",
    "Estate", "Dacor", "Insignia", "Vissani", "LG", "GE",
]

FEED_CATEGORIES = {
    "Washers": "Appliances > Washers",
    "Dryers": "Appliances > Dryers",
    "Refrigerators": "Appliances > Refrigerators",
    "Ranges": "Appliances > Ranges",
    "Freezers": "Appliances > Freezers",
    "Dishwashers": "Appliances > Dishwashers",
    "Ovens": "Appliances > Wall Ovens",
    "Furniture": "Furniture",
    "Home Decor": "Home Decor",
}

FEED_COLUMNS = ["item_id", "title", "description", "url", "brand",
                "seller_name", "seller_url", "image_url",
                "additional_image_urls", "availability", "price",
                "condition", "product_category", "color",
                "is_eligible_search", "accepts_returns",
                "return_deadline_in_days", "return_policy"]

FEED_SELLER = "Cade's Liquidation"
FEED_SOLD_WINDOW_DAYS = 30


def feed_brand(title):
    """Brand named in the listing title, or None. Whole-word match only,
    earliest brand in title order wins. Never guessed."""
    best, best_pos = None, None
    for name in FEED_BRANDS:
        m = re.search(r"(?<![A-Za-z])" + re.escape(name) + r"(?![A-Za-z])",
                      title or "", re.IGNORECASE)
        if m and (best_pos is None or m.start() < best_pos):
            best, best_pos = name, m.start()
    return best


def feed_condition(item):
    cond = (item.get("condition") or "").lower()
    if cond.startswith("new"):
        return "new"
    if "used" in cond:
        return "used"
    return ""


def feed_description(item, descriptions):
    """Real listing description (flattened), plus the grounded policy
    lines the listing page itself shows. Never invents damage claims."""
    text = re.sub(r"\s+", " ",
                  descriptions.get(item["listing_id"], "") or "").strip()
    if not text:
        text = item["title"]
    low = text.lower()
    if item.get("category") not in NON_APPLIANCE_CATS:
        if "14-day" not in low and "14 day" not in low:
            text += " 14-day money-back guarantee."
        if "delivery" not in low:
            text += " Delivery available for a charge in Bloomington-Normal, IL."
    else:
        if "delivery" not in low:
            text += " Delivery available for a charge in Bloomington-Normal, IL."
    return text[:5000]


def build_product_feed(items, descriptions, photo_of):
    """Write products.csv (OpenAI discovery feed) to OUT_DIR.

    Returns (n_rows, omitted) where omitted is a list of
    (listing_id, title, reason)."""
    today = date.today()
    rows, omitted = [], []
    for it in items:
        brand = feed_brand(it.get("title", ""))
        if not brand:
            omitted.append((it["listing_id"], it["title"],
                            "no brand named in title"))
            continue
        try:
            price_num = float(it["price_num"])
        except (KeyError, TypeError, ValueError):
            omitted.append((it["listing_id"], it["title"], "no price"))
            continue
        photos = photo_of.get(it["listing_id"]) or []
        if not photos:
            omitted.append((it["listing_id"], it["title"], "no photo"))
            continue
        if it.get("status") == "sold":
            try:
                sold_d = date.fromisoformat(it.get("sold_date") or "")
            except ValueError:
                sold_d = None
            if not sold_d or (today - sold_d).days > FEED_SOLD_WINDOW_DAYS:
                omitted.append((it["listing_id"], it["title"],
                                "sold over 30 days ago / no sold date"))
                continue
            availability, eligible = "out_of_stock", "false"
        else:
            availability, eligible = "in_stock", ""
        is_appliance = it.get("category") not in NON_APPLIANCE_CATS
        color = it.get("color") or ""
        rows.append({
            "item_id": it["listing_id"],
            "title": it["title"][:150],
            "description": feed_description(it, descriptions),
            "url": f"{SITE_URL}/listings/{it['listing_id']}/",
            "brand": brand,
            "seller_name": FEED_SELLER,
            "seller_url": SITE_URL,
            "image_url": f"{SITE_URL}/images/{photos[0]}",
            "additional_image_urls": ",".join(
                f"{SITE_URL}/images/{p}" for p in photos[1:]),
            "availability": availability,
            "price": f"{price_num:.2f} USD",
            "condition": feed_condition(it),
            "product_category": FEED_CATEGORIES.get(it.get("category"), ""),
            "color": color[:1].upper() + color[1:] if color else "",
            "is_eligible_search": eligible,
            "accepts_returns": "true" if is_appliance else "",
            "return_deadline_in_days": "14" if is_appliance else "",
            "return_policy": f"{SITE_URL}/faq/" if is_appliance else "",
        })
    path = os.path.join(OUT_DIR, "products.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FEED_COLUMNS,
                           lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return len(rows), omitted


# --- Google Merchant Center feed (google-feed.csv) ---
# Hosted at https://cadesliquidation.com/google-feed.csv. Cade connects it
# in Merchant Center (account 5911032608, goldbuyamz@gmail.com) as a
# scheduled fetch from that URL, so Google re-reads the active inventory
# on its own cadence. Regenerated on every site build, same row rules as
# products.csv.
#
# Spec: Google Merchant Center product data specification. Required on
# every row: id, title, description, link, image_link, price,
# availability, condition, brand, identifier_exists. google_product_category
# follows Google's product taxonomy where the category maps cleanly;
# unmapped rows leave it blank and Merchant Center auto-classifies.
# identifier_exists is "no" on every row: no GTIN/MPN is known for any
# listing, and identifiers are never faked (owner's accuracy rule).
# Shipping is NOT in the feed — it is set once in Merchant Center account
# settings (delivery available for a charge, Bloomington-Normal, IL).

GOOGLE_FEED_COLUMNS = ["id", "title", "description", "link", "image_link",
                       "additional_image_link", "price", "availability",
                       "condition", "brand", "google_product_category",
                       "identifier_exists", "color"]

GOOGLE_CATEGORIES = {
    "Washers": "Appliances > Washers & Dryers > Washers",
    "Dryers": "Appliances > Washers & Dryers > Dryers",
    "Washers & Dryers": "Appliances > Washers & Dryers",
    "Refrigerators": "Appliances > Refrigerators",
    "Ranges": "Appliances > Ranges & Ovens > Ranges",
    "Freezers": "Appliances > Freezers",
    "Dishwashers": "Appliances > Dishwashers",
    "Ovens": "Appliances > Ranges & Ovens > Wall Ovens",
    "Furniture": "Furniture",
    "Home Decor": "Home & Garden > Decor",
}


def build_google_feed(items, descriptions, photo_of):
    """Write google-feed.csv (Google Merchant Center feed) to OUT_DIR.

    Same row rules as build_product_feed: brand only from the title,
    price + photo required, sold listings stay 30 days as out_of_stock.
    Returns (n_rows, omitted)."""
    today = date.today()
    rows, omitted = [], []
    for it in items:
        brand = feed_brand(it.get("title", ""))
        if not brand:
            omitted.append((it["listing_id"], it["title"],
                            "no brand named in title"))
            continue
        try:
            price_num = float(it["price_num"])
        except (KeyError, TypeError, ValueError):
            omitted.append((it["listing_id"], it["title"], "no price"))
            continue
        photos = photo_of.get(it["listing_id"]) or []
        if not photos:
            omitted.append((it["listing_id"], it["title"], "no photo"))
            continue
        if it.get("status") == "sold":
            try:
                sold_d = date.fromisoformat(it.get("sold_date") or "")
            except ValueError:
                sold_d = None
            if not sold_d or (today - sold_d).days > FEED_SOLD_WINDOW_DAYS:
                omitted.append((it["listing_id"], it["title"],
                                "sold over 30 days ago / no sold date"))
                continue
            availability = "out_of_stock"
        else:
            availability = "in_stock"
        color = it.get("color") or ""
        rows.append({
            "id": it["listing_id"],
            "title": it["title"][:150],
            "description": feed_description(it, descriptions),
            "link": f"{SITE_URL}/listings/{it['listing_id']}/",
            "image_link": f"{SITE_URL}/images/{photos[0]}",
            "additional_image_link": ",".join(
                f"{SITE_URL}/images/{p}" for p in photos[1:]),
            "price": f"{price_num:.2f} USD",
            "availability": availability,
            "condition": feed_condition(it),
            "brand": brand,
            "google_product_category": GOOGLE_CATEGORIES.get(
                it.get("category"), ""),
            "identifier_exists": "no",
            "color": color[:1].upper() + color[1:] if color else "",
        })
    path = os.path.join(OUT_DIR, "google-feed.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=GOOGLE_FEED_COLUMNS,
                           lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return len(rows), omitted


def main():
    items, descriptions = load_data()
    active = [it for it in items if it.get("status") != "sold"]
    sold = [it for it in items if it.get("status") == "sold"]
    # Appliances go to the catalog / bundle builder / guides / detail pages;
    # everything else (furniture, decor, overstock) goes to the More Deals page.
    appliances = [it for it in active
                  if it.get("category") not in NON_APPLIANCE_CATS]
    more_items = [it for it in active
                  if it.get("category") in NON_APPLIANCE_CATS]
    sold_appliances = [it for it in sold
                       if it.get("category") not in NON_APPLIANCE_CATS]
    sold_more = [it for it in sold
                 if it.get("category") in NON_APPLIANCE_CATS]
    print(f"Loaded {len(items)} listings ({len(appliances)} active appliances, "
          f"{len(more_items)} more-deals, {len(sold)} sold), "
          f"{len(descriptions)} descriptions.")
    copy_photos(items)
    photo_of = {it["listing_id"]: [os.path.basename(p) for p in resolve_photos(it)]
                for it in items}

    os.makedirs(LISTINGS_DIR, exist_ok=True)
    write(os.path.join(OUT_DIR, "index.html"),
          build_index(appliances, photo_of, sold_appliances))
    # Directory-style clean URLs: about/index.html serves at /about/, etc.
    # redirect_stubs maps each legacy .html URL to its new directory URL so
    # old indexed/shared links keep working.
    redirect_stubs = {}
    for it in appliances + sold_appliances:
        new_url = f"listings/{it['listing_id']}/"
        write(os.path.join(LISTINGS_DIR, it["listing_id"], "index.html"),
              build_detail(it, descriptions, photo_of[it["listing_id"]],
                           appliances, photo_of))
        redirect_stubs[f"listings/{it['listing_id']}.html"] = new_url
    for it in more_items + sold_more:
        new_url = f"listings/{it['listing_id']}/"
        write(os.path.join(LISTINGS_DIR, it["listing_id"], "index.html"),
              build_more_detail(it, descriptions, photo_of[it["listing_id"]],
                                more_items, photo_of))
        redirect_stubs[f"listings/{it['listing_id']}.html"] = new_url
    for name in ["about", "faq", "contact", "thankyou", "more", "bundle",
                 "landlords", "delivery-install", "family", "returns", "privacy", "terms"]:
        redirect_stubs[f"{name}.html"] = f"{name}/"
    write(os.path.join(OUT_DIR, "about", "index.html"), build_about())
    write(os.path.join(OUT_DIR, "faq", "index.html"), build_faq())
    write(os.path.join(OUT_DIR, "returns", "index.html"), build_returns())
    write(os.path.join(OUT_DIR, "privacy", "index.html"), build_privacy())
    write(os.path.join(OUT_DIR, "terms", "index.html"), build_terms())
    write(os.path.join(OUT_DIR, "contact", "index.html"), build_contact())
    write(os.path.join(OUT_DIR, "landlords", "index.html"), build_landlords())
    write(os.path.join(OUT_DIR, "delivery-install", "index.html"),
          build_delivery_services(draft=False))
    write(os.path.join(OUT_DIR, "family", "index.html"), build_family())
    write(os.path.join(OUT_DIR, "thankyou", "index.html"), build_thankyou())
    write(os.path.join(OUT_DIR, "more", "index.html"),
          build_more(more_items, photo_of, descriptions))
    write(os.path.join(OUT_DIR, "bundle", "index.html"),
          build_bundle(appliances, photo_of, descriptions))
    guides_dir = os.path.join(OUT_DIR, "guides")
    for g in GUIDES:
        write(os.path.join(guides_dir, g["slug"], "index.html"),
              build_guide(g, appliances, photo_of))
        redirect_stubs[f"guides/{g['slug']}.html"] = f"guides/{g['slug']}/"
    for old, new in redirect_stubs.items():
        abs_new = f"{SITE_URL}/{new}"
        write(os.path.join(OUT_DIR, old),
              f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Redirecting...</title>
<link rel="canonical" href="{abs_new}">
<meta http-equiv="refresh" content="0; url={abs_new}">
<meta name="robots" content="noindex">
</head>
<body><p>Redirecting to <a href="{abs_new}">{abs_new}</a>...</p></body>
</html>
""")

    # sitemap.xml (active listings only) + robots.txt
    urls = (["", "about/", "faq/", "contact/", "bundle/", "more/",
             "landlords/", "delivery-install/", "family/", "returns/", "privacy/", "terms/"]
            + [f"guides/{g['slug']}/" for g in GUIDES]
            + [f"listings/{it['listing_id']}/" for it in appliances]
            + [f"listings/{it['listing_id']}/" for it in more_items])
    sitemap = ('<?xml version="1.0" encoding="utf-8"?>\n'
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
               + "\n".join(f"  <url><loc>{SITE_URL}/{u}</loc></url>" for u in urls)
               + "\n</urlset>\n")
    write(os.path.join(OUT_DIR, "sitemap.xml"), sitemap)
    write(os.path.join(OUT_DIR, "robots.txt"),
          f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}/sitemap.xml\n")
    write(os.path.join(OUT_DIR, "llms-full.txt"),
          build_llms_full(appliances, more_items))
    n_feed, feed_omitted = build_product_feed(items, descriptions, photo_of)
    print(f"Wrote products.csv ({n_feed} rows; omitted {len(feed_omitted)}: "
          + "; ".join(f"{t} [{r}]" for _, t, r in feed_omitted) + ").")
    n_google, google_omitted = build_google_feed(items, descriptions,
                                                 photo_of)
    print(f"Wrote google-feed.csv ({n_google} rows; omitted "
          f"{len(google_omitted)}: "
          + "; ".join(f"{t} [{r}]" for _, t, r in google_omitted) + ").")
    print(f"Wrote index.html, more.html, about.html, faq.html, sitemap.xml, "
          f"robots.txt, {len(appliances) + len(sold_appliances)} listing pages "
          f"({len(sold_appliances)} sold).")


if __name__ == "__main__":
    main()
