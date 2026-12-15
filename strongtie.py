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

* As the store 'simpson-strong-tie' (``avail``, ``quote``, ``order``) it is
  Simpson Strong-Tie itself, which sells through its Polish branch in Latvia.
  strongtie.lv has no shop and publishes no prices, so a quote says what to
  ask for, and of whom, with no price; and an order is not placed online, but
  answered with the request to send.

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

import plugin_models as pm

# When this plugin's answers stopped meaning what they meant before. PartCAD
# keys everything it keeps of this package's answers on it, so raise it with
# any change to what is answered.
#
# v1: the library's products by product line, as IFC parts by product code;
#     the store quoting no price.
CACHE_VERSION = 1

SITE = "https://www.strongtie.lv"
LOCALE = "en-LV"
LIBRARY = "%s/%s/bim-and-cad-library" % (SITE, LOCALE)
SEARCH = LIBRARY + "/search.json"
CONTACT = "%s/%s/contact-us" % (SITE, LOCALE)

PACKAGE = "//pub/svc/commerce/simpson-strong-tie"
STORE = "simpson-strong-tie"
PROVIDER = "%s:%s" % (PACKAGE, STORE)
VENDOR = "simpson-strong-tie"

# Who sells in Latvia: strongtie.lv's own contact page says that the Polish
# branch serves Poland, Lithuania, Latvia and Estonia.
BRANCH = "Simpson Strong-Tie Poland"
BRANCH_EMAIL = "poland@strongtie.com"
BRANCH_PHONE = "+48 22 865 22 00"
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
    HOMEPAGE = "https://github.com/partcad/svc-commerce-simpson-strong-tie"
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
            # Every product is bought by its code from Simpson Strong-Tie, or
            # from a store that sells it as an alias of the part.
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


def what_to_ask(lines):
    """'4 x AKR135G, 2 x SDW22600-R50E (50 each)'."""
    said = []
    for line in lines:
        text = "%d x %s" % (line["count"], line["sku"])
        if line.get("countPerSku", 1) > 1:
            text += " (%d each)" % line["countPerSku"]
        said.append(text)
    return ", ".join(said)


def cart_id(lines):
    """What a quote was for, as the cart ID 'order' is handed back: 'AKR135G=4&SDW22600-R50E=2'."""
    return urllib.parse.urlencode([(line["sku"], line["count"]) for line in lines])


def lines_of_cart(cart):
    return [
        {"sku": sku, "count": int(count), "countPerSku": pack_of(sku)}
        for sku, count in urllib.parse.parse_qsl(cart or "", keep_blank_values=True)
    ]


def ask_for(lines):
    """'ask Simpson Strong-Tie Poland, which serves Latvia, for 4 x AKR135G - at <where>'."""
    return "ask %s, which serves Latvia, for %s - at %s, %s or %s" % (
        BRANCH,
        what_to_ask(lines),
        CONTACT,
        BRANCH_EMAIL,
        BRANCH_PHONE,
    )


def currency():
    value = str(((request.get("parameters") or {}).get("currency")) or CURRENCY).strip().upper()
    return value or CURRENCY


def available(site, vendor, sku):
    """Whether Simpson Strong-Tie sells 'sku': whether its library at strongtie.lv knows the product code."""
    if vendor != VENDOR or not sku or not site.valid_id(str(sku).strip()):
        return False
    code, _ = site.product_documents(str(sku))
    return code is not None


def quote(site, cart):
    lines = []
    for vendor, sku, count in order_lines(cart):
        if vendor != VENDOR:
            raise Exception("SKU '%s' is sold by '%s', not by Simpson Strong-Tie" % (sku, vendor))
        code, _ = site.product_documents(sku) if site.valid_id(sku.strip()) else (None, [])
        if code is None:
            raise Exception("Simpson Strong-Tie has no product '%s' at strongtie.lv (%s)" % (sku, library_url(sku)))
        lines.append({"sku": code, "count": count, "countPerSku": pack_of(code), "url": library_url(code)})
    return {
        "qos": cart.get("qos"),
        # strongtie.lv has no shop, and publishes no prices.
        "price": None,
        "currency": currency(),
        "cartId": cart_id(lines),
        "message": "Simpson Strong-Tie publishes no prices online: %s." % ask_for(lines),
        "expire": (NOW + timedelta(days=30)).timestamp(),
        "lines": lines,
    }


def order_request(cart):
    """The order to send, as a mailto: link with its text in it."""
    lines = lines_of_cart(cart)
    if not lines:
        raise Exception("The quote names nothing to order")
    body = (
        "Hello,\n\nPlease quote and confirm an order of the following Simpson Strong-Tie products, "
        "with delivery to Latvia:\n\n%s\n\nThank you."
        % "\n".join(
            "  %d x %s%s"
            % (line["count"], line["sku"], " (%d each)" % line["countPerSku"] if line["countPerSku"] > 1 else "")
            for line in lines
        )
    )
    link = "mailto:%s?%s" % (
        BRANCH_EMAIL,
        urllib.parse.urlencode({"subject": "Order request", "body": body}, quote_via=urllib.parse.quote),
    )
    return lines, link


if __name__ == "get":
    output = {"result": pm.serve(StrongTie(request), request["key"])}

elif __name__ == "caps":
    # PartCAD asks a store for nothing here.
    output = {}

elif __name__ == "avail":
    output = {"available": available(StrongTie(request), request.get("vendor"), request.get("sku"))}

elif __name__ == "quote":
    output = quote(StrongTie(request), request["cart"])

elif __name__ == "order":
    # Nothing is ordered online, so there is nothing to agree to: the dry run
    # PartCAD asks first fails, saying what to send instead.
    lines, link = order_request(request.get("cartId"))
    raise Exception(
        "Simpson Strong-Tie takes no orders online, and nothing was ordered: %s. This link opens the request "
        "in your e-mail: %s" % (ask_for(lines), link)
    )

elif __name__ != "__main__":
    raise Exception("Unknown API: {}".format(__name__))
