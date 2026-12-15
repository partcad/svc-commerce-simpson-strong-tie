#
# svc-commerce-simpson-strong-tie, 2026
#
# Licensed under Apache License, Version 2.0.
#
"""Simpson Strong-Tie for PartCAD: its products as parts, and a store to buy them from.

One script, two plugins. PartCAD runs it with 'runpy', once per call, with the
call as '__name__' and its input in the global 'request'; the answer is the
global 'output'.

* As the repository 'strongtie_repo' (``__name__ == "get"``) it serves
  Simpson Strong-Tie's BIM and CAD library, as https://www.strongtie.lv/en-LV/
  publishes it, as ``//pub/svc/commerce/simpson-strong-tie/products``: a part
  per product code, built from the product's own 3D model - an IFC file, which
  PartCAD reads with its built-in 'ifc' part type - and bought by that code
  (``vendor: simpson-strong-tie``, ``sku: AKR135G``). Its child packages are the
  product lines strongtie.lv lists (Connectors, Fasteners, ...), each listing
  the products of the line that have a 3D model; any product code can be named
  in any of them, the root included, and every one of them searches.

* As the store 'ottensten' (``avail``, ``quote``, ``order``) it buys those
  products at Ottensten, an online store that sells Simpson Strong-Tie in
  Latvia (https://ottensten.lv) and Lithuania (https://ottensten.lt).
  Simpson Strong-Tie sells only through such stores - strongtie.lv has no shop
  and no prices - and Ottensten's are public: a Shopify store's own JSON,
  whose variants are mostly sold under Simpson Strong-Tie's product codes. A
  quote is Ottensten's price of whole packs, and its cart ID the link that
  fills Ottensten's cart with them; ordering is done at Ottensten's checkout,
  which that link opens, and 'order' places nothing.

The library is asked through the JSON endpoint its own search page uses
(``/en-LV/bim-and-cad-library/search.json``). A product code there has a
document per file: its 2D drawings, and its 3D model in several formats, both
as drawn ("3D") and simplified, without its fastener holes ("3D simplified").
PartCAD reads three of those formats - IFC, STL and SAT - and IFC is the best
of them: the exact geometry, and the property sets Simpson Strong-Tie puts on
the model (its reference, its product type, its material).

What a part is drawn from is PartCAD's 'plugin_models' toolkit's to decide, as
for every model site: a product's best file - IFC before a mesh, the model as
drawn before its simplified one - unless the plugin's 'formats' and 'source'
parameters, or a part's own ('AKR135G;source=preview', 'AKR135G;format=stl'),
say otherwise. The toolkit also keeps what the site answered for a day, says
when the site turns a request away, and serves the files as ``files/<path>``.
"""

import concurrent.futures
import re
import urllib.parse
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

import plugin_models as pm

# When this plugin's answers stopped meaning what they meant before. PartCAD
# keys everything it keeps of this package's answers on it, so raise it with
# any change to what is answered.
#
# v1: the library's products by product line, as IFC parts by product code;
#     the store quoting no price.
# v2: the products' supplier is the store 'ottensten', which quotes them.
CACHE_VERSION = 2

SITE = "https://www.strongtie.lv"
LOCALE = "en-LV"
LIBRARY = "%s/%s/bim-and-cad-library" % (SITE, LOCALE)
SEARCH = LIBRARY + "/search.json"

PACKAGE = "//pub/svc/commerce/simpson-strong-tie"
STORE = "ottensten"
PROVIDER = "%s:%s" % (PACKAGE, STORE)
VENDOR = "simpson-strong-tie"
HOMEPAGE = "https://github.com/partcad/svc-commerce-simpson-strong-tie"

# Ottensten's storefronts, by the country of the user they are for. Each is a
# Shopify store of its own, with its own range and prices; its Simpson
# Strong-Tie products are one collection. (ottensten.ee sells next to none.)
SHOPS = {"LV": "ottensten.lv", "LT": "ottensten.lt"}
DEFAULT_SHOP = "ottensten.lv"
SHOP_DOMAIN = re.compile(r"^ottensten\.[a-z]{2,3}$")
SHOP_COLLECTION = "simpson-strong-tie"
# Shopify answers a collection 250 products a page at most.
SHOP_PAGE_SIZE = 250
SHOP_MAX_PAGES = 10
# How long a price is kept: an hour, as long as a quote is good for.
PRICE_TTL = 3600
CURRENCY = "EUR"

# The product lines strongtie.lv lists, as its library's 'productRange' filter
# names them: (the child package's name, the library's code, what it is
# called). 'Others' (G40_SST) is left out: the library has no 3D model of
# anything in it. The global lines (G...) are the ones every European site of
# Simpson Strong-Tie shares; the others are Latvia's own.
PRODUCT_LINES = (
    ("anchors-fixings", "G30_SST", "Anchors & fixings"),
    ("clt-connection", "A10_LV_SST", "CLT connection"),
    ("connectors", "G10_SST", "Connectors"),
    ("connectors-for-roof-trusses", "A30_LV_SST", "Connectors for roof trusses"),
    ("fasteners", "G20_SST", "Fasteners"),
    ("outdoor-architecture", "A40_LV_SST", "Outdoor architecture"),
    ("timber-frame-structure", "A20_LV_SST", "Timber frame structure"),
)

# The library's names for a 3D model as drawn, and simplified.
DRAWN, SIMPLIFIED = "DRAWING_3D", "DRAWING_3D_SIMPLIFIED"
# What the library calls the formats PartCAD reads, by PartCAD's name.
LIBRARY_FORMATS = {"ifc": "IFC", "stl": "STL", "sat": "SAT"}

# The library answers 30 documents a page, and says how many pages there are.
PAGE_SIZE = 30
# The most pages one listing is read from: Connectors, the largest line, is 21.
MAX_PAGES = 60
# And the most one product code is: a code has a document per file, a dozen or
# so, and a search for it can find a few codes that start the same way.
MODEL_PAGES = 4

# A product code that says how many come with it: '-R50E' is a box of fifty
# (SDW22600-R50E), as '-R50' is in Simpson Strong-Tie's own numbering.
PACK = re.compile(r"-R(\d+)E?$", re.IGNORECASE)

# Files of the library whose geometry is not in the unit they say it is in,
# and the scale that draws them at the product's size. The IFC models of the
# SDW screws, written by 'TrimBimToIFC ver 1.0' in June 2024, assign the metre
# as their length unit, and every coordinate in them is 25.4 times the screw's
# size in metres: SDW22338-R50E, a screw 3-3/8 in. long, is 2.2 m long in its
# IFC file and 86.6 mm in its STL file. The other files TrimBimToIFC wrote
# (the SSH and SDCF screws) are right, and so is every other file sampled.
# Found on 2026-12-15; take an entry out once the library's file is right.
MISSCALED = ((re.compile(r"^f-sdw\d+-r\d+e-3d-cad-mult-prod(-noholes)?\.ifc$", re.IGNORECASE), 25.4),)

NOW = datetime.now(timezone.utc)

if "request" not in globals():
    request = {"api": "caps"}


def library_url(code):
    """The library's page of a product code's files."""
    return "%s?%s" % (LIBRARY, urllib.parse.urlencode({"combine": code}))


def line_url(slug):
    return "%s/%s/product-lines/%s" % (SITE, LOCALE, slug)


def pack_of(code):
    """How many items one of 'code' is: what its code says, else one."""
    match = PACK.search(code or "")
    return int(match.group(1)) if match and int(match.group(1)) > 1 else 1


def too_large(file):
    """How many times too large a file draws its product (see MISSCALED); 1 for a file that is right."""
    for pattern, factor in MISSCALED:
        if pattern.match(file.name or ""):
            return factor
    return 1


def codes_of(document):
    return [str(code).strip() for code in document.get("productCodes") or [] if str(code).strip()]


def names(document, code):
    """Whether a document is one of 'code''s files."""
    return code.casefold() in {c.casefold() for c in codes_of(document)}


def file_of(document):
    """The pm.File a document is, if it is a 3D model in a format PartCAD reads; else None."""
    category = document.get("drawingCategory")
    if category not in (DRAWN, SIMPLIFIED):
        return None
    media = document.get("media") or {}
    name = document.get("mediaRealFileName") or media.get("altText")
    url = media.get("url") or document.get("mediaUrl")
    if not name or not url or pm.format_of(name) is None:
        return None
    # A file is known by its name, which is what it is called in a part's name
    # ('AKR135G;file=c-akr135g-3d-cad-mult-prod.ifc') and what the token in its
    # path is made of: the URL it is fetched from is signed, and may change.
    return pm.File(name, name, fallback=category == SIMPLIFIED, url=url, preview=document.get("drawingPreview"))


def lines_of(documents):
    """The product lines the documents of a product say it is in, as PRODUCT_LINES' entries, in their order."""
    said = set()
    for document in documents:
        said.update(document.get("rootProductCategories") or [])
    return [line for line in PRODUCT_LINES if line[1] in said]


class StrongTie(pm.Site):
    NAME = "strongtie"
    TITLE = "Simpson Strong-Tie"
    URL = LIBRARY
    VERSION = CACHE_VERSION
    HOMEPAGE = HOMEPAGE
    DESC = (
        "Simpson Strong-Tie's connectors, fasteners and anchors, from its BIM and CAD library at strongtie.lv: "
        "a part per product code, built from the product's own 3D model (IFC), and bought by that code."
    )
    # A product's simplified model is what 'source: preview' takes.
    PREVIEWS = True
    PREVIEW_DESCRIPTION = "%s's simplified model of it, without its fastener holes, where there is one"

    # -- asking the library --

    def page(self, params, number):
        """One page of the library's answer to 'params' ([(name, value)])."""
        query = list(params) + ([("page", str(number))] if number else [])
        url = "%s?%s" % (SEARCH, urllib.parse.urlencode(query))
        what = "the BIM and CAD library's %s" % ", ".join("%s=%s" % p for p in params)
        if number:
            what += " (page %d)" % (number + 1)
        answer = self.http.json(url, what, valid=lambda value: isinstance(value, dict) and "pagination" in value)
        if not isinstance(answer, dict) or not isinstance(answer.get("pagination"), dict):
            raise pm.SiteError("strongtie: %s did not answer the way the library answers" % what)
        return answer

    def documents(self, params, max_pages=MAX_PAGES):
        """Every document the library answers 'params' with, in its order, from at most 'max_pages' pages."""
        first = self.page(params, 0)
        documents = list(first.get("documents") or [])
        try:
            pages = int(first["pagination"].get("numberOfPages") or 0)
        except (TypeError, ValueError):
            pages = 1
        if pages > max_pages and max_pages == MAX_PAGES:
            pm.warn(
                "strongtie: the library answers %s with %d pages; read the first %d"
                % (", ".join("%s=%s" % p for p in params), pages, max_pages)
            )
        pages = min(pages, max_pages)
        if pages > 1:
            with concurrent.futures.ThreadPoolExecutor(max_workers=pm.WORKERS) as pool:
                for answer in pool.map(lambda number: self.page(params, number), range(1, pages)):
                    documents.extend(answer.get("documents") or [])
        return documents

    def product_documents(self, code):
        """(the code as the library spells it, its documents), or (None, []) when the library has no such code."""
        code = (code or "").strip()
        found = [d for d in self.documents([("combine", code)], max_pages=MODEL_PAGES) if names(d, code)]
        if not found:
            return None, []
        spelled = next(c for d in found for c in codes_of(d) if c.casefold() == code.casefold())
        return spelled, found

    # -- what a site implements --

    def valid_id(self, model_id):
        return (
            bool(model_id)
            and len(model_id) <= 80
            and not any(c.isspace() or c in pm.RESERVED_IN_NAMES for c in model_id)
        )

    def model_from(self, code, documents):
        files = []
        for document in documents:
            file = file_of(document)
            if file is not None and all(f.id != file.id for f in files):
                files.append(file)
        model = pm.Model(code, title="%s %s" % (self.TITLE, code), url=library_url(code), files=files)
        model.lines = lines_of(documents)
        return model

    def model(self, model_id):
        code, documents = self.product_documents(model_id)
        if code is None:
            raise pm.NotFound(
                "strongtie: Simpson Strong-Tie's BIM and CAD library has no product '%s' (%s)"
                % (model_id, library_url(model_id))
            )
        return self.model_from(code, documents)

    def download(self, model, file):
        url = urllib.parse.urljoin(SITE + "/", file.extra["url"])
        return self.http.download(url, "%s of %s" % (file.name, model.id))

    # -- what PartCAD is answered --

    def describe(self, model, file):
        kind = "simplified 3D model, without its fastener holes" if file.fallback else "3D model"
        text = "%s %s" % (self.TITLE, model.id)
        lines = getattr(model, "lines", None) or []
        if lines:
            text += " (%s)" % ", ".join(title for _, _, title in lines)
        text += ": its %s, %s" % (kind, file.name)
        factor = too_large(file)
        if factor != 1:
            text += ", drawn at 1/%g: the file is %g times the product's size" % (factor, factor)
        per = pack_of(model.id)
        if per > 1:
            text += "; sold %d to the product code" % per
        return text + "."

    def part_config(self, model, file):
        config = super().part_config(model, file)
        config["desc"] = self.describe(model, file)
        factor = too_large(file)
        if factor != 1:
            config["scale"] = 1.0 / factor
        # Bought by the product code, from Simpson Strong-Tie or any store that
        # sells it as an alias of this part.
        config["vendor"] = VENDOR
        config["sku"] = model.id
        per = pack_of(model.id)
        if per > 1:
            config["count_per_sku"] = per
        return config

    def listing_filter(self):
        """(the library's format, its drawing category): what a listing and a search ask for, by the preferences.

        The library is asked for one format and one kind of drawing, so that a
        page holds a document per product: the first format of the plugin's
        'formats' that the library has, and the model as drawn unless 'source'
        says 'preview'.
        """
        formats, source = self.preferences()
        fmt = next((f for f in formats if f in LIBRARY_FORMATS), None)
        if fmt is None:
            raise pm.SiteError(
                "strongtie: the library's 3D models are %s; 'formats' asks for none of them"
                % ", ".join(sorted(LIBRARY_FORMATS))
            )
        return LIBRARY_FORMATS[fmt], SIMPLIFIED if source == "preview" else DRAWN

    def parts(self, documents):
        """{product code: part config}, a part per product the documents are files of, in the library's order."""
        by_code = {}
        for document in documents:
            for code in codes_of(document):
                by_code.setdefault(code, []).append(document)
        parts = {}
        for code, found in by_code.items():
            if not self.valid_id(code):
                continue
            model = self.model_from(code, found)
            try:
                parts[code] = self.part_config(model, self.choose(model))
            except pm.SiteError:
                continue
        return parts

    def listing(self, line):
        """The parts of a product line: every product of it that has a 3D model."""
        fmt, category = self.listing_filter()
        return self.parts(
            self.documents([("fileFormat", fmt), ("drawingFormats", category), ("productRange", line[1])])
        )

    def find_in(self, text, limit=None, line=None):
        """A search answered: {product code: part config}, the codes the text spells out first."""
        text = (text or "").strip()
        if not text:
            return {}
        limit = min(limit or pm.DEFAULT_LIMIT, pm.MAX_LIMIT)
        fmt, category = self.listing_filter()
        params = [("combine", text), ("fileFormat", fmt), ("drawingFormats", category)]
        if line is not None:
            params.append(("productRange", line[1]))
        # A page holds a document per product, so this many pages hold the hits.
        found = self.parts(self.documents(params, max_pages=-(-limit // PAGE_SIZE)))
        # The library's own order is by product code, and its search is of
        # every word of a document: the code asked for, then the codes that
        # start with what was typed, then those that hold it, then the rest.
        wanted = text.casefold()

        def rank(item):
            code = item[1][0].casefold()
            return (code != wanted, not code.startswith(wanted), wanted not in code, item[0])

        ranked = sorted(enumerate(found.items()), key=rank)
        return {code: config for _, (code, config) in ranked[:limit]}

    def line_at(self, subfolder):
        """The product line a child package's subfolder names; None for the root."""
        if not subfolder:
            return None
        for line in PRODUCT_LINES:
            if line[0] == subfolder:
                return line
        raise pm.NotFound("strongtie: there is no product line '%s'" % subfolder)

    def meta_of(self, line):
        meta = {
            "manufacturable": False,
            "objectKinds": ["part"],
            "searchKinds": ["part"],
            # A search here answers for every package below: it is one search
            # of the library, which a product line only narrows.
            "searchScope": "tree",
            "instanceKinds": ["part"],
            # Every product is bought by its code at the package's store, or at
            # any store that sells it as an alias of the part.
            "suppliers": {PROVIDER: {}},
        }
        if line is None:
            meta["desc"] = "%s\nProduct lines: %s." % (self.DESC, ", ".join(slug for slug, _, _ in PRODUCT_LINES))
            meta["url"] = LIBRARY
        else:
            slug, code, title = line
            meta["desc"] = (
                "Simpson Strong-Tie's '%s' (%s): the products of the line that its BIM and CAD library has a 3D "
                "model of, by product code." % (title, code)
            )
            meta["url"] = line_url(slug)
        return meta

    def get(self, key):
        """One key of the repository protocol; None for a key there is no answer to."""
        query = self.request.get("query") if self.request.get("key") == key else None
        if isinstance(query, dict) and "what" in query:
            subfolder = str(query.get("subfolder") or "")
        else:
            # A PartCAD that sends the key alone: a child package's keys come
            # prefixed with its subfolder, which is a product line's name.
            head, _, rest = key.partition("/")
            subfolder, key = (head, rest) if head in {slug for slug, _, _ in PRODUCT_LINES} and rest else ("", key)
            query = pm.query_of(key)
        line = self.line_at(subfolder)
        what = query["what"]
        if what == "meta":
            return self.meta_of(line)
        if what == "deps":
            return [slug for slug, _, _ in PRODUCT_LINES] if line is None else []
        if what == "search":
            return self.find_in(query.get("text"), query.get("limit"), line) if query.get("kind") == "part" else {}
        if what == "objects":
            if query.get("kind") != "part" or line is None:
                # The root lists nothing - the whole library is seventeen
                # thousand files - but names any product code.
                return {}
            return self.listing(line)
        if what == "object":
            if query.get("kind") != "part":
                return None
            return self.resolve(str(query.get("name") or ""), dict(query.get("parameters") or {}))
        if what == "file":
            return self.file(query.get("path") or "")
        return None


# --- the store ---------------------------------------------------------------
#
# Ottensten sells Simpson Strong-Tie online in Latvia and Lithuania. Each of its
# storefronts is a Shopify store, and a Shopify store answers its collections as
# JSON (/collections/<handle>/products.json): every product with its variants,
# each variant with its SKU, its price and whether it can be bought. Most of
# Ottensten's SKUs are Simpson Strong-Tie's product codes as they are; some are
# written without the dot (CNA40X40 for CNA4.0X40), and some with the pack after
# them (CSA5.0X35-SST-250PCS). Where a variant is a pack of several, the store
# says so in its SKU, in an option of the package quantity ('Daudzums
# iepakojumā: 250'), or in the product's title ('250 gab.', 250 pieces).


class Offer:
    """One variant of one of the store's products: what it is sold as, for how much, and how many it is."""

    def __init__(self, domain, product, variant):
        self.sku = str(variant.get("sku") or "").strip()
        self.code, pack = split_sku(self.sku)
        # Else as many as the product code is: a box of fifty, sold as
        # SDW22600-R50E, is fifty.
        self.pack = pack or option_pack(product, variant) or title_pack(product) or pack_of(self.code)
        self.price = as_price(variant.get("price"))
        self.available = bool(variant.get("available"))
        self.id = variant.get("id")
        title = str(product.get("title") or "").strip()
        option = str(variant.get("title") or "").strip()
        self.title = title if option in ("", "Default Title") else "%s - %s" % (title, option)
        self.url = "https://%s/products/%s?variant=%s" % (domain, product.get("handle"), self.id)

    def names(self, code, loosely=False):
        """Whether this is sold as 'code': as it is spelled, or, 'loosely', written without its dots."""
        if loosely:
            return loose(self.code) == loose(code)
        return self.code.casefold() == code.casefold()

    def buyable(self):
        return self.available and self.price is not None and isinstance(self.id, int)

    def packs_for(self, pieces):
        return -(-pieces // self.pack)

    def cost_of(self, pieces):
        return self.price * self.packs_for(pieces)


def split_sku(sku):
    """(the product code a SKU is, how many pieces it says it is, or None).

    'CSA5.0X35-SST-250PCS' is (CSA5.0X35, 250); 'ABR9020' is (ABR9020, None).
    """
    text = sku.strip().rstrip(".")
    base, sst, rest = text.partition("-SST")
    if sst:
        # 'CSA5.0X40S-SST-A4-1500': the stainless grade, then the pack.
        count = re.search(r"-(\d+)(?:PCS)?$", rest, re.IGNORECASE)
        return base, int(count.group(1)) if count else None
    count = re.match(r"^(.+?)-(\d+)PCS$", text, re.IGNORECASE)
    if count:
        return count.group(1), int(count.group(2))
    return text, None


# What a store names the option of how many come in a package, in Latvian,
# Lithuanian, Estonian and English.
PACKAGE_OPTION = re.compile(r"daudzums|iepakojum|kiekis|pakuot|kogus|pakend|quantity|pack", re.IGNORECASE)


def option_pack(product, variant):
    """How many pieces a variant is, as an option of the package quantity says; None where none does."""
    for index, option in enumerate(product.get("options") or []):
        name = option.get("name") if isinstance(option, dict) else option
        if name and PACKAGE_OPTION.search(str(name)):
            value = re.match(r"\s*(\d+)", str(variant.get("option%d" % (index + 1)) or ""))
            if value and int(value.group(1)) > 0:
                return int(value.group(1))
    return None


def title_pack(product):
    """How many pieces each variant of a product is, as its title says ('250 gab.'); None where it does not."""
    found = re.search(r"(\d+)\s*(?:gab|vnt|tk|pcs)\b", str(product.get("title") or ""), re.IGNORECASE)
    return int(found.group(1)) if found and int(found.group(1)) > 1 else None


def loose(code):
    """A product code without what stores write it with or without: 'CNA4.0X40' and 'CNA40X40' are 'cna40x40'."""
    return re.sub(r"[^0-9a-z/]", "", code.casefold())


def as_price(value):
    """A price as a Decimal, or None where it is none: Shopify says 0.00 of a variant that is not sold."""
    try:
        price = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return price if price.is_finite() and price > 0 else None


class Shop:
    """One of Ottensten's storefronts, as the store asks it."""

    def __init__(self, request):
        self.request = request or {}
        self.domain = self.choose_domain()
        self.http = pm.Http(
            "ottensten", "Mozilla/5.0 (compatible; PartCAD-strongtie/%d; +%s)" % (CACHE_VERSION, HOMEPAGE)
        )
        self._offers = None

    def choose_domain(self):
        """The 'shop' parameter where it is set; else the storefront of the user's country; else ottensten.lv."""
        said = str((self.request.get("parameters") or {}).get("shop") or "").strip().lower()
        said = re.sub(r"^https?://", "", said).strip("/")
        if said:
            if not SHOP_DOMAIN.match(said):
                raise Exception(
                    "'shop' is one of Ottensten's storefronts (%s), not '%s'" % (", ".join(SHOPS.values()), said)
                )
            return said
        country = str((self.request.get("userInfo") or {}).get("country") or "").upper()
        return SHOPS.get(country, DEFAULT_SHOP)

    def products(self):
        """Every product of the store's Simpson Strong-Tie collection."""
        products = []
        for page in range(1, SHOP_MAX_PAGES + 1):
            url = "https://%s/collections/%s/products.json?%s" % (
                self.domain,
                SHOP_COLLECTION,
                urllib.parse.urlencode({"limit": SHOP_PAGE_SIZE, "page": page}),
            )
            what = "%s's Simpson Strong-Tie products%s" % (self.domain, " (page %d)" % page if page > 1 else "")
            try:
                answer = self.http.json(
                    url, what, ttl=PRICE_TTL, valid=lambda value: isinstance(value, dict) and "products" in value
                )
            except pm.SiteError as e:
                raise Exception(str(e)) from None
            found = answer.get("products") if isinstance(answer, dict) else None
            if not isinstance(found, list):
                raise Exception("%s did not answer the way a Shopify store answers" % what)
            products.extend(product for product in found if isinstance(product, dict))
            if len(found) < SHOP_PAGE_SIZE:
                break
        return products

    def offers(self):
        if self._offers is None:
            self._offers = [
                Offer(self.domain, product, variant)
                for product in self.products()
                for variant in product.get("variants") or []
                if isinstance(variant, dict) and str(variant.get("sku") or "").strip()
            ]
        return self._offers

    def offers_of(self, code):
        """The variants sold as 'code': spelled as it is, else without the dots."""
        code = (code or "").strip()
        if not code:
            return []
        return [o for o in self.offers() if o.names(code)] or [o for o in self.offers() if o.names(code, loosely=True)]

    def best_for(self, code, pieces):
        """The variant to buy 'pieces' of 'code' as: the cheapest in whole packs of those that can be bought."""
        offers = self.offers_of(code)
        if not offers:
            raise Exception("%s does not sell Simpson Strong-Tie's '%s'" % (self.domain, code))
        buyable = [o for o in offers if o.buyable()]
        if not buyable:
            raise Exception(
                "%s cannot sell Simpson Strong-Tie's '%s' now: it is out of stock (%s)"
                % (self.domain, code, offers[0].url)
            )
        return min(buyable, key=lambda o: (o.cost_of(pieces), o.pack))

    def cart_link(self, items):
        """The link that fills the store's cart with 'items' [(variant id, how many)] and opens its checkout."""
        return "https://%s/cart/%s" % (self.domain, ",".join("%d:%d" % item for item in items))


def order_lines(cart):
    """
    (vendor, SKU, how many of it to order), one per SKU.

    PartCAD works the number out itself and hands it over as 'skus'. A PartCAD
    that predates that sends the parts alone, and the same is worked out here:
    the parts that name a SKU add up, and are ordered in whole SKUs.
    """
    for name, part in (cart.get("parts") or {}).items():
        if not part.get("vendor") or not part.get("sku"):
            raise Exception("'%s' is not something a store sells: it has no vendor and SKU" % name)

    if "skus" in cart:
        return [(line["vendor"], str(line["sku"]), int(line["count"])) for line in cart["skus"]]

    needed = {}
    for part in (cart.get("parts") or {}).values():
        key = (part["vendor"], str(part["sku"]))
        per_sku = max(int(part.get("count_per_sku") or 1), 1)
        count, smallest = needed.get(key, (0, per_sku))
        needed[key] = (count + int(part["count"]), min(smallest, per_sku))
    return [(vendor, sku, -(-count // per_sku)) for (vendor, sku), (count, per_sku) in sorted(needed.items())]


def available(shop, vendor, sku):
    """Whether the store can sell 'sku' now: a variant sold as that product code, priced and in stock."""
    if vendor != VENDOR or not sku:
        return False
    return any(offer.buyable() for offer in shop.offers_of(str(sku)))


def quote(shop, cart):
    """What the store asks for the cart, in whole packs, and the link that fills its cart with them."""
    lines, items, total = [], {}, Decimal(0)
    for vendor, sku, count in order_lines(cart):
        if vendor != VENDOR:
            raise Exception("SKU '%s' is sold by '%s', not by Simpson Strong-Tie" % (sku, vendor))
        # A SKU of Simpson Strong-Tie's can itself be a box (SDW22600-R50E).
        pieces = count * pack_of(sku)
        offer = shop.best_for(sku, pieces)
        packs = offer.packs_for(pieces)
        price = offer.price * packs
        total += price
        items[offer.id] = items.get(offer.id, 0) + packs
        lines.append(
            {
                "sku": sku,
                "count": count,
                "pieces": pieces,
                "storeSku": offer.sku,
                "piecesPerPack": offer.pack,
                "packs": packs,
                "unitPrice": float(offer.price),
                "price": float(price),
                "title": offer.title,
                "url": offer.url,
            }
        )
    link = shop.cart_link(sorted(items.items()))
    return {
        "qos": cart.get("qos"),
        "price": float(total),
        "currency": CURRENCY,
        # The link that fills the store's cart: what 'order' opens.
        "cartId": link,
        "message": "%s's prices, before the taxes and delivery its checkout adds: %s. Check out at %s"
        % (shop.domain, what_was_quoted(lines), link),
        "expire": (NOW + timedelta(seconds=PRICE_TTL)).timestamp(),
        "lines": lines,
    }


def what_was_quoted(lines):
    """'10 x ABR9020 at 0.53, 2 packs of 250 CNA40X40 at 7.10'."""
    said = []
    for line in lines:
        if line["piecesPerPack"] > 1:
            said.append(
                "%d %s of %d %s at %.2f"
                % (
                    line["packs"],
                    "pack" if line["packs"] == 1 else "packs",
                    line["piecesPerPack"],
                    line["storeSku"],
                    line["unitPrice"],
                )
            )
        else:
            said.append("%d x %s at %.2f" % (line["packs"], line["storeSku"], line["unitPrice"]))
    return ", ".join(said)


def checkout_of(cart):
    """The checkout link a quote's cart ID is, checked to be one of Ottensten's."""
    parts = urllib.parse.urlsplit(str(cart or "").strip())
    if (
        parts.scheme != "https"
        or not SHOP_DOMAIN.match(parts.netloc)
        or not re.match(r"^/cart/\d+:\d+(,\d+:\d+)*$", parts.path)
    ):
        raise Exception("'%s' is not the cart of a quote from Ottensten" % cart)
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


if __name__ == "get":
    output = {"result": pm.serve(StrongTie(request), request["key"])}

elif __name__ == "caps":
    # PartCAD asks a store for nothing here.
    output = {}

elif __name__ == "avail":
    output = {"available": available(Shop(request), request.get("vendor"), request.get("sku"))}

elif __name__ == "quote":
    output = quote(Shop(request), request["cart"])

elif __name__ == "order":
    # Ottensten takes an order at its checkout, which takes the buyer's
    # address and payment there: nothing is ordered here, and the dry run
    # PartCAD asks first fails, with the link that opens the checkout instead.
    link = checkout_of(request.get("cartId"))
    raise Exception(
        "Ottensten takes orders at its own checkout, and nothing was ordered here. Open %s to check out the "
        "quote's cart there, with your address and payment, and the taxes and delivery added." % link
    )

elif __name__ != "__main__":
    raise Exception("Unknown API: {}".format(__name__))
