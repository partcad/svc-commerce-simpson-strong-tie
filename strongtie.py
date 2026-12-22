#
# svc-commerce-simpson-strong-tie, 2026
#
# Licensed under Apache License, Version 2.0.
#
"""Simpson Strong-Tie for PartCAD: its European range as parts, and a store to buy them from.

One script, two plugins. PartCAD runs it with 'runpy', once per call, with the
call as '__name__' and its input in the global 'request'; the answer is the
global 'output'.

* As the repository 'strongtie_europe' (``__name__ == "get"``) it serves
  Simpson Strong-Tie's European range as ``//pub/svc/commerce/simpson-strong-tie/europe``:
  a part per product code, built from the product's own 3D model - an IFC
  file, which PartCAD reads with its built-in 'ifc' part type - and bought by
  that code (``vendor: simpson-strong-tie``, ``sku: AKR135G``), from the BIM
  and CAD library of https://www.strongtie.lv/en-LV/ (the JSON its own search
  page uses). Simpson Strong-Tie's ranges differ from one side of the
  Atlantic to the other, so it is served to users in the European Union and
  the United Kingdom, by the country PartCAD tells every plugin
  (``request["userInfo"]["country"]``); to anybody else it lists, finds and
  names nothing, and says why. The American range is ``us``, which
  //pub/svc/commerce/sap's 'sap_commerce' serves from strongtie.com.

  Its child packages are the range's product lines, each listing the products
  of the line that have a 3D model; any product code can be named in any of
  them, the root included, and every one of them searches.

* As the store 'ottensten' (``avail``, ``quote``, ``order``) it buys those
  products at Ottensten, an online store that sells Simpson Strong-Tie in
  Latvia (https://ottensten.lv) and Lithuania (https://ottensten.lt).
  Simpson Strong-Tie sells only through such stores - strongtie.lv has no shop
  and no prices - and Ottensten's are public: a Shopify store's own JSON,
  whose variants are mostly sold under Simpson Strong-Tie's product codes. A
  quote is Ottensten's price of whole packs, and its cart ID the link that
  fills Ottensten's cart with them; ordering is done at Ottensten's checkout,
  which that link opens, and 'order' places nothing.

**A product whose model PartCAD would not take as a part is left out**: one
whose model is faces that bound no solid - whatever PartCAD's own judgement
of a part finds. **One whose model is several bodies is an assembly**, where
each body is one solid: its IFC file read as an 'ifc' assembly with ``bodies:
parts``, a part per body, bought as one product by its code. Which, and why,
is ``models.json`` beside this script: its ``refused`` (``{"<code>":
{"reason": ..., "checked": ..., "part": ...}}``), in no listing and no search
and refused with that reason when it is named, and its ``assemblies``
(``{"<code>": {"checked": ..., "part": ..., "components": <parts>}}``), listed,
found and named as assemblies. Both are added to by //pub/svc/commerce/sap's
``tools/check_parts.py``, which builds products with PartCAD and judges them;
take a product out once its model is right.

What a part is drawn from is PartCAD's 'plugin_models' toolkit's to decide, as
for every model site: a product's best file - IFC before a mesh, the model as
drawn before its simplified one - unless the plugin's 'formats' and 'source'
parameters, or a part's own ('AKR135G;source=preview', 'AKR135G;format=stl'),
say otherwise. The toolkit also keeps what the site answered for a day, says
when it turns a request away, and serves the files as ``files/<path>``.
"""

import concurrent.futures
import json
import os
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
# v3: served to users in the European Union and the United Kingdom only, and
#     nothing elsewhere; the product lines are the children of 'europe'; 58
#     files corrected for their 25.4.
# v4: the products refused.json names are left out; a code of several words, or
#     with a point in it, is found by naming it.
# v5: models.json, for refused.json: and the products it says are assemblies
#     are served as assemblies.
# v6: a 'step' assembly says nothing of 'bodies', which only an 'ifc' one reads.
CACHE_VERSION = 6

PACKAGE = "//pub/svc/commerce/simpson-strong-tie"
STORE = "ottensten"
PROVIDER = "%s:%s" % (PACKAGE, STORE)
VENDOR = "simpson-strong-tie"
HOMEPAGE = "https://github.com/partcad/svc-commerce-simpson-strong-tie"

# --- where the user is -------------------------------------------------------

# The countries the European range is served in, as PartCAD names a country:
# ISO 3166-1 alpha-2, the user's 'country' setting or the country of their
# address.
EU_COUNTRIES = frozenset(
    "AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE".split()
    # Greece as the European Union itself writes it.
    + ["EL"]
)
UK_COUNTRIES = frozenset({"GB", "UK"})

# --- the European range: strongtie.lv's BIM and CAD library -------------------

SITE = "https://www.strongtie.lv"
LOCALE = "en-LV"
LIBRARY = "%s/%s/bim-and-cad-library" % (SITE, LOCALE)
SEARCH = LIBRARY + "/search.json"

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

# The library's IFC files that are 25.4 times the product's size. They are the
# files Trimble's 'TrimBimToIFC ver 1.0' wrote from SketchUp models on
# 2024-06-14, and one it wrote on 2025-02-26: each assigns the metre as its
# length unit and writes every coordinate as the size in metres times 25.4 - an
# inch-to-millimetre factor applied to metres - so that SDW22338-R50E, a screw
# 3-3/8 in. long, is 2.2 m long in its IFC file and 86.6 mm in its STL file.
# Nothing in them says so: the files TrimBimToIFC wrote in 2025, which are
# right, carry the same units, word for word. They were found by measuring
# every IFC file TrimBimToIFC wrote, in every product line of the library, on
# 2026-12-16, against the product's STL file. These are drawn at 1/25.4, and
# a file of that export that is not here is said to be suspect when it is
# served (see Europe.download). Take a file out once the library's is right.
MISSCALED = frozenset("""
    f-ara423x50-3d-cad-mult-prod.ifc
    f-csa40x30-3d-cad-mult-prod.ifc f-csa50x25-3d-cad-mult-prod.ifc f-csa50x25s-3d-cad-mult-prod.ifc
    f-csa50x35s-3d-cad-mult-prod.ifc f-csa50x35z-3d-cad-mult-prod.ifc f-csa50x40s-3d-cad-mult-prod.ifc
    f-csa50x40z-3d-cad-mult-prod.ifc
    f-dsix442x35t-20-3d-cad-mult-prod.ifc f-dsix442x45ph2-3d-cad-mult-prod.ifc
    f-dsix442x45t-20-3d-cad-mult-prod.ifc f-dsix442x55ph2-3d-cad-mult-prod.ifc
    f-dsix442x55t-20-3d-cad-mult-prod.ifc f-dsix442x75ph2-3d-cad-mult-prod.ifc
    f-dsix442x75t-20-3d-cad-mult-prod.ifc
    f-dspix448x60-3d-cad-mult-prod.ifc f-dspix448x70-3d-cad-mult-prod.ifc f-dspix455x80-3d-cad-mult-prod.ifc
    f-dspix465x95-3d-cad-mult-prod.ifc
    f-sdw22258-r50e-3d-cad-mult-prod.ifc f-sdw22338-r50e-3d-cad-mult-prod.ifc f-sdw22458-r50e-3d-cad-mult-prod.ifc
    f-sdw22500-r50e-3d-cad-mult-prod.ifc f-sdw22600-r50e-3d-cad-mult-prod.ifc
    f-ssf100x40-3d-cad-mult-prod.ifc f-ssf100x60-3d-cad-mult-prod.ifc f-ssf100x80-3d-cad-mult-prod.ifc
    f-ssf80x40-3d-cad-mult-prod.ifc f-ssf80x60-3d-cad-mult-prod.ifc f-ssf80x80-3d-cad-mult-prod.ifc
    f-swd80x130-3d-cad-mult-prod.ifc f-swd80x160-3d-cad-mult-prod.ifc f-swd80x190-3d-cad-mult-prod.ifc
    f-swd80x220-3d-cad-mult-prod.ifc f-swd80x245-3d-cad-mult-prod.ifc f-swd80x275-3d-cad-mult-prod.ifc
    f-swd80x300-3d-cad-mult-prod.ifc f-swd80x330-3d-cad-mult-prod.ifc f-swd80x90-3d-cad-mult-prod.ifc
    f-ttf42x35ph2-3d-cad-mult-prod.ifc f-ttf42x35t-20-3d-cad-mult-prod.ifc f-ttf42x45ph2-3d-cad-mult-prod.ifc
    f-ttf42x45t-20-3d-cad-mult-prod.ifc f-ttf42x55ph2-3d-cad-mult-prod.ifc f-ttf42x55t-20-3d-cad-mult-prod.ifc
    f-ttf42x75t-20-3d-cad-mult-prod.ifc
    f-ttfa442x35t-20-3d-cad-mult-prod.ifc f-ttfa442x45ph2-3d-cad-mult-prod.ifc
    f-ttfa442x45t-20-3d-cad-mult-prod.ifc f-ttfa442x55t-20-3d-cad-mult-prod.ifc
    f-ttfa448x75ph2-3d-cad-mult-prod.ifc f-ttfa448x75t-20-3d-cad-mult-prod.ifc
    f-ttufs45x35ft-3d-cad-mult-prod.ifc f-ttufs45x40ft-3d-cad-mult-prod.ifc f-ttufs45x45pt-3d-cad-mult-prod.ifc
    f-ttufs45x50pt-3d-cad-mult-prod.ifc f-ttufs50x40ft-3d-cad-mult-prod.ifc f-ttufs50x50pt-3d-cad-mult-prod.ifc
    """.split())
MISSCALED_FACTOR = 25.4
# The export every one of them came from, as an IFC file's header names it.
SUSPECT_EXPORT = re.compile(rb"FILE_NAME\s*\([^;]*'2024-06-14T[^;]*'TrimBimToIFC")

# What was found of the products' models by building them: models.json, beside
# this script (see the module's docstring).
HERE = os.path.dirname(os.path.abspath(globals().get("__file__") or "."))
MODELS_FILE = "models.json"


def read_models(path=None):
    """(refused, assemblies) of models.json: {code: why its model is not a part}, {code: what it is as an assembly}.

    Both empty where the file cannot be read, which is said.
    """
    path = path or os.path.join(HERE, MODELS_FILE)
    try:
        with open(path, "r", encoding="utf-8") as f:
            models = json.load(f) or {}
        refused, assemblies = models.get("refused") or {}, models.get("assemblies") or {}
    except FileNotFoundError:
        return {}, {}
    except (OSError, ValueError, AttributeError) as e:
        pm.warn("strongtie: %s cannot be read, and nothing is left out: %s" % (path, e))
        return {}, {}
    refused = {
        str(code): str((entry.get("reason") if isinstance(entry, dict) else entry) or "PartCAD does not take it")
        for code, entry in refused.items()
    }
    assemblies = {
        str(code): entry if isinstance(entry, dict) else {} for code, entry in assemblies.items() if code not in refused
    }
    return refused, assemblies


# A product code that says how many come with it: '-R50E' is a box of fifty
# (SDW22600-R50E), as '-R50' is in Simpson Strong-Tie's own numbering.
PACK = re.compile(r"-R(\d+)E?$", re.IGNORECASE)

NOW = datetime.now(timezone.utc)

if "request" not in globals():
    request = {"api": "caps"}


def pack_of(code):
    """How many items one of 'code' is: what its code says, else one."""
    match = PACK.search(code or "")
    return int(match.group(1)) if match and int(match.group(1)) > 1 else 1


def country_of(request):
    """The user's country, as PartCAD tells every plugin: 'US', 'LV', ...; '' where it does not know it."""
    return str(((request or {}).get("userInfo") or {}).get("country") or "").strip().upper()


def catalogue_for(request):
    """The European range to a user in the European Union or the United Kingdom; nothing to anybody else."""
    country = country_of(request)
    if country in EU_COUNTRIES or country in UK_COUNTRIES:
        return Europe(request)
    return Nowhere(request)


# --- what both ranges are ----------------------------------------------------


class Catalogue(pm.Site):
    """A range of Simpson Strong-Tie's, as PartCAD is answered: product lines, a part per product code."""

    NAME = "strongtie"
    TITLE = "Simpson Strong-Tie"
    VERSION = CACHE_VERSION
    HOMEPAGE = HOMEPAGE
    # Which range: 'European'.
    RANGE = None
    # The product lines: (the child package's name, the site's own name for it, what it is called).
    LINES = ()
    # The providers every product is quoted at.
    SUPPLIERS = ()
    # The formats the range's 3D models come in that PartCAD reads, {PartCAD's name: the site's}.
    FORMATS = {}

    # -- what a range implements --

    def listing(self, line):
        """The parts of a product line: {product code: part config}."""
        raise NotImplementedError

    def find_in(self, text, limit=None, line=None):
        """A search answered: {product code: part config}."""
        raise NotImplementedError

    def describe(self, model, file):
        raise NotImplementedError

    def line_url(self, line):
        raise NotImplementedError

    def line_desc(self, line):
        raise NotImplementedError

    def scale_of(self, file):
        """How much a file is scaled by to be the product's size: 1 for a file that is right."""
        return 1

    # -- what both ranges answer --

    def valid_id(self, model_id):
        # A product code may hold a space ('TTF4.2X35 PH2'), but nothing else
        # that is blank, and nothing a part's name reserves.
        return (
            bool(model_id)
            and len(model_id) <= 80
            and model_id == model_id.strip()
            and "  " not in model_id
            and not any(c in "\t\r\n\v\f" or c in pm.RESERVED_IN_NAMES for c in model_id)
        )

    def part_config(self, model, file):
        config = super().part_config(model, file)
        config["desc"] = self.describe(model, file)
        scale = self.scale_of(file)
        if scale != 1:
            config["scale"] = scale
        # Bought by the product code, at the range's store or at any store that
        # sells it as an alias of this part.
        config["vendor"] = VENDOR
        config["sku"] = model.id
        per = pack_of(model.id)
        if per > 1:
            config["count_per_sku"] = per
        return config

    def listing_format(self):
        """(PartCAD's format, the 'source' asked for): what a listing and a search ask the site for.

        The first format of the plugin's 'formats' that the range has, so that
        a page holds a drawing per product.
        """
        formats, source = self.preferences()
        fmt = next((f for f in formats if f in self.FORMATS), None)
        if fmt is None:
            raise pm.SiteError(
                "strongtie: the %s range's 3D models are %s; 'formats' asks for none of them"
                % (self.RANGE, ", ".join(sorted(self.FORMATS)))
            )
        return fmt, source

    def refused(self):
        """{product code: why its model is not a part}: models.json's 'refused', read once."""
        if getattr(self, "_models", None) is None:
            self._models = read_models()
        return self._models[0]

    def assemblies(self):
        """{product code: what it is as an assembly}: models.json's 'assemblies', read once."""
        self.refused()
        return self._models[1]

    # The part types whose file the assembly type of the same name reads as an
    # assembly, a part per body; and what of a part's declaration an
    # assembly's has too.
    ASSEMBLY_TYPES = ("ifc", "step")
    ASSEMBLY_KEYS = ("type", "path", "url", "vendor", "sku", "count_per_sku")

    def assembly_config(self, model, file):
        """The declaration of the assembly a product is, from its model's 'file'; None where no assembly reads it."""
        config = self.part_config(model, file)
        # A file drawn at another scale is read by no assembly as it should be.
        if config.get("type") not in self.ASSEMBLY_TYPES or "scale" in config:
            return None
        assembly = {key: config[key] for key in self.ASSEMBLY_KEYS if key in config}
        # An 'ifc' assembly makes a part per element unless it says so; a
        # 'step' one makes a part per solid of a product of several solids.
        if config["type"] == "ifc":
            assembly["bodies"] = "parts"
        components = self.assemblies().get(model.id, {}).get("components")
        assembly["desc"] = "%s %s: its 3D model, %s, as an assembly%s." % (
            self.TITLE,
            model.id,
            file.name,
            " of %d parts" % components if components else "",
        )
        return assembly

    def refusal(self, code):
        """Why the product 'code' names is left out, or None for one that is not."""
        refused = self.refused()
        return refused.get(code) or next((why for c, why in refused.items() if c.casefold() == code.casefold()), None)

    def chosen(self, models):
        """{product code: config}, a part (or an assembly, as asked) per model with a file the preferences choose."""
        found = {}
        refused, assemblies = self.refused(), self.assemblies()
        assembling = getattr(self, "_kind", "part") == "assembly"
        for model in models:
            if not self.valid_id(model.id) or model.id in refused or (model.id in assemblies) != assembling:
                continue
            try:
                config = (self.assembly_config if assembling else self.part_config)(model, self.choose(model))
            except pm.SiteError:
                continue
            if config is not None:
                found[model.id] = config
        return found

    def resolve_assembly(self, name, parameters):
        """The declaration of the assembly 'name' is; NotFound for a product that is no assembly."""
        code = next((c for c in self.assemblies() if c.casefold() == (name or "").strip().casefold()), None)
        if parameters:
            raise pm.SiteError("strongtie: an assembly of the catalogue takes no parameters, not %s" % parameters)
        if code is None:
            raise pm.NotFound("strongtie: Simpson Strong-Tie %s is no assembly" % name)
        model = self.model(code)
        config = self.assembly_config(model, self.choose(model))
        if config is None:
            raise pm.NotFound("strongtie: no file of Simpson Strong-Tie %s is read as an assembly" % name)
        return config

    @staticmethod
    def ranked(found, text, limit):
        """The hits of a search, the code asked for first, then the codes that start with what was typed,
        then those that hold it, then the rest in the site's own order."""
        wanted = text.casefold()

        def rank(item):
            code = item[1][0].casefold()
            return (code != wanted, not code.startswith(wanted), wanted not in code, item[0])

        ordered = sorted(enumerate(found.items()), key=rank)
        return {code: config for _, (code, config) in ordered[:limit]}

    def line_at(self, subfolder):
        """The product line a child package's subfolder names; None for the root."""
        if not subfolder:
            return None
        for line in self.LINES:
            if line[0] == subfolder:
                return line
        raise pm.NotFound("strongtie: the %s range has no product line '%s'" % (self.RANGE, subfolder))

    def meta_of(self, line):
        kinds = ["part", "assembly"] if self.assemblies() else ["part"]
        meta = {
            "manufacturable": False,
            "objectKinds": kinds,
            "searchKinds": kinds,
            # A search here answers for every package below: it is one search
            # of the site, which a product line only narrows.
            "searchScope": "tree",
            "instanceKinds": ["part"],
            "suppliers": {name: {} for name in self.SUPPLIERS},
        }
        if line is None:
            meta["desc"] = "%s\nProduct lines: %s." % (self.DESC, ", ".join(slug for slug, _, _ in self.LINES))
            meta["url"] = self.URL
        else:
            meta["desc"] = self.line_desc(line)
            meta["url"] = self.line_url(line)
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
            subfolder, key = (head, rest) if head in {slug for slug, _, _ in self.LINES} and rest else ("", key)
            query = pm.query_of(key)
        line = self.line_at(subfolder)
        what = query["what"]
        kind = query.get("kind")
        # What a listing or a search answers: parts, or the products that are
        # assemblies (see 'chosen').
        self._kind = kind
        if what == "meta":
            return self.meta_of(line)
        if what == "deps":
            return [slug for slug, _, _ in self.LINES] if line is None else []
        if what == "search":
            if kind not in ("part", "assembly") or not (query.get("text") or "").strip():
                return {}
            return self.find_in(query["text"].strip(), min(query.get("limit") or pm.DEFAULT_LIMIT, pm.MAX_LIMIT), line)
        if what == "objects":
            if kind not in ("part", "assembly") or line is None:
                # The root lists nothing - a range is thousands of products -
                # but names any product code.
                return {}
            return self.listing(line)
        if what == "object":
            name, parameters = str(query.get("name") or ""), dict(query.get("parameters") or {})
            if kind == "assembly":
                return self.resolve_assembly(name, parameters)
            if kind != "part":
                return None
            if any(code.casefold() == name.strip().casefold() for code in self.assemblies()):
                raise pm.NotFound(
                    "strongtie: Simpson Strong-Tie %s is an assembly - its model is several bodies, each one solid:"
                    " name it as one" % name
                )
            return self.resolve(name, parameters)
        if what == "file":
            return self.file(query.get("path") or "")
        return None


# --- the European range ------------------------------------------------------


def library_url(code):
    """The library's page of a product code's files."""
    return "%s?%s" % (LIBRARY, urllib.parse.urlencode({"combine": code}))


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
    if not name or not url or pm.format_of(name) not in LIBRARY_FORMATS:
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


class Europe(Catalogue):
    """Simpson Strong-Tie's European range: strongtie.lv's BIM and CAD library."""

    URL = LIBRARY
    RANGE = "European"
    LINES = PRODUCT_LINES
    SUPPLIERS = (PROVIDER,)
    FORMATS = LIBRARY_FORMATS
    DESC = (
        "Simpson Strong-Tie's connectors, fasteners and anchors of its European range, from its BIM and CAD "
        "library at strongtie.lv: a part per product code, built from the product's own 3D model (IFC), and "
        "bought by that code."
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
        """(the code as the library spells it, its documents), or (None, []) when the library has no such code.

        A code the search does not find as it is is asked for as a phrase
        too: the library's search takes a code of several words ('CLR Plus SK
        5x40') or with a point in it ('TTSFS5.0X90') apart, and answers the
        pieces with the library at large, or with another product.
        """
        code = (code or "").strip()
        found = []
        for asked in [code] + (['"%s"' % code] if '"' not in code else []):
            for document in self.documents([("combine", asked)], max_pages=MODEL_PAGES):
                if names(document, code) and document not in found:
                    found.append(document)
            # Some of a product's documents can be among a plain search's
            # first pages and its 3D model not: the phrase finds all of them.
            if any(file_of(d) is not None for d in found):
                break
        if not found:
            return None, []
        spelled = next(c for d in found for c in codes_of(d) if c.casefold() == code.casefold())
        return spelled, found

    # -- what a site implements --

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
        why = self.refusal((model_id or "").strip())
        if why is not None:
            raise pm.NotFound(
                "strongtie: Simpson Strong-Tie %s is left out of the catalogue: %s (see %s in %s)"
                % (model_id, why, MODELS_FILE, HOMEPAGE)
            )
        code, documents = self.product_documents(model_id)
        if code is None:
            raise pm.NotFound(
                "strongtie: Simpson Strong-Tie's BIM and CAD library has no product '%s' (%s)"
                % (model_id, library_url(model_id))
            )
        return self.model_from(code, documents)

    def download(self, model, file):
        url = urllib.parse.urljoin(SITE + "/", file.extra["url"])
        content = self.http.download(url, "%s of %s" % (file.name, model.id))
        if file.name.lower() not in MISSCALED and SUSPECT_EXPORT.search(content[:4096]):
            pm.warn(
                "strongtie: %s of %s was written by TrimBimToIFC on 2024-06-14, and every file of that export "
                "measured is 25.4 times the product's size; this one is not among them, and is drawn as it is "
                "(see MISSCALED in strongtie.py)" % (file.name, model.id)
            )
        return content

    def scale_of(self, file):
        return 1.0 / MISSCALED_FACTOR if (file.name or "").lower() in MISSCALED else 1

    # -- what PartCAD is answered --

    def describe(self, model, file):
        kind = "simplified 3D model, without its fastener holes" if file.fallback else "3D model"
        text = "%s %s" % (self.TITLE, model.id)
        lines = getattr(model, "lines", None) or []
        if lines:
            text += " (%s)" % ", ".join(title for _, _, title in lines)
        text += ": its %s, %s" % (kind, file.name)
        if self.scale_of(file) != 1:
            text += ", drawn at 1/%g: the file is %g times the product's size" % (MISSCALED_FACTOR, MISSCALED_FACTOR)
        per = pack_of(model.id)
        if per > 1:
            text += "; sold %d to the product code" % per
        return text + "."

    def listing_filter(self):
        """(the library's format, its drawing category): one format, and the model as drawn unless 'source' says
        'preview', so that a page holds a document per product."""
        fmt, source = self.listing_format()
        return LIBRARY_FORMATS[fmt], SIMPLIFIED if source == "preview" else DRAWN

    def parts(self, documents):
        """{product code: part config}, a part per product the documents are files of, in the library's order."""
        by_code = {}
        for document in documents:
            for code in codes_of(document):
                by_code.setdefault(code, []).append(document)
        return self.chosen(self.model_from(code, found) for code, found in by_code.items())

    def listing(self, line):
        fmt, category = self.listing_filter()
        return self.parts(
            self.documents([("fileFormat", fmt), ("drawingFormats", category), ("productRange", line[1])])
        )

    def find_in(self, text, limit=None, line=None):
        limit = limit or pm.DEFAULT_LIMIT
        fmt, category = self.listing_filter()

        def search(asked):
            params = [("combine", asked), ("fileFormat", fmt), ("drawingFormats", category)]
            if line is not None:
                params.append(("productRange", line[1]))
            # A page holds a document per product, so this many pages hold the hits.
            return self.parts(self.documents(params, max_pages=-(-limit // PAGE_SIZE)))

        def holds(found):
            return any(text.casefold() in code.casefold() for code in found)

        # As it is, and then as a phrase when no code found holds it (see
        # 'product_documents'), whose hits are taken only if one does: words
        # that are no code are answered as the library answers them.
        found = search(text)
        if not holds(found) and '"' not in text:
            phrase = search('"%s"' % text)
            if holds(phrase):
                found = phrase
        return self.ranked(found, text, limit)

    def line_url(self, line):
        return "%s/%s/product-lines/%s" % (SITE, LOCALE, line[0])

    def line_desc(self, line):
        return (
            "Simpson Strong-Tie's '%s' (%s): the products of the line that its BIM and CAD library has a 3D "
            "model of, by product code." % (line[2], line[1])
        )


# --- anywhere else -----------------------------------------------------------


class Nowhere(Catalogue):
    """The European range to a user outside Europe: nothing, and why."""

    def why(self):
        country = country_of(self.request)
        where = (
            "PartCAD says you are in '%s'" % country
            if country
            else "PartCAD does not know which country you are in: set 'country' in ~/.partcad/config.yaml"
        )
        return (
            "Simpson Strong-Tie's European range is served to users in the European Union and the United "
            "Kingdom, and its American range (us) to users in the United States; %s." % where
        )

    def get(self, key):
        query = self.request.get("query") if self.request.get("key") == key else None
        if isinstance(query, dict) and "what" in query:
            what = query["what"]
        else:
            # A PartCAD that sends the key alone, prefixed with a subfolder.
            parts, what = key.split("/"), None
            for start in range(len(parts)):
                asked = pm.query_of("/".join(parts[start:]))["what"]
                if asked in ("meta", "deps", "objects", "object", "search", "file"):
                    what = asked
                    break
        if what == "meta":
            return {"desc": self.why(), "manufacturable": False, "objectKinds": []}
        if what == "deps":
            return []
        if what in ("objects", "search"):
            return {}
        if what in ("object", "file"):
            raise pm.NotFound("strongtie: %s" % self.why())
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
    # The catalogue of the user's country (see catalogue_for).
    output = {"result": pm.serve(catalogue_for(request), request["key"])}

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
