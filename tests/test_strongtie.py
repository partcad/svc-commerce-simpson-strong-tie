#
# svc-commerce-simpson-strong-tie, 2026
#
# Licensed under Apache License, Version 2.0.
#
"""
Tests of 'strongtie.py', run the way PartCAD runs it: with 'runpy', the call
as '__name__' and its input in the global 'request'.

strongtie.lv is not asked for anything. PartCAD's 'plugin_models' is what asks
it, and a made-up library answers instead, in the shape strongtie.lv's
'search.json' answers in: thirty documents a page, a document per file of a
product, each naming its product codes, its format, whether it is the 3D
model as drawn or simplified, and the product lines it is in.

    python -m pytest tests
    STRONGTIE_LIVE=1 python -m pytest tests   # and against strongtie.lv itself
"""

import base64
import json
import os
import runpy
import urllib.parse
from pathlib import Path

import plugin_models as pm
import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "strongtie.py"
PROVIDER = "//pub/svc/commerce/simpson-strong-tie:simpson-strong-tie"

EXTENSIONS = {"IFC": "ifc", "STL": "stl", "SAT": "sat", "DWG": "dwg", "PDF": "pdf", "DRAWING_3D_REVIT": "rfa"}


def document(code, fmt, category="DRAWING_3D", lines=("G10_SST", "A10_LV_SST"), codes=None):
    """One document of the library: a file of a product, as search.json describes it."""
    # The library names a fastener's files 'f-...' and a connector's 'c-...'.
    slug = "%s-%s" % ("f" if "G20_SST" in lines else "c", code.lower().replace("/", "-"))
    if category == "DRAWING_2D":
        stem = "%s-2do-cad-mult-prod" % slug
    else:
        stem = "%s-3d-cad-mult-prod%s" % (slug, "-noholes" if category == "DRAWING_3D_SIMPLIFIED" else "")
    name = "%s.%s" % (stem, EXTENSIONS[fmt])
    context = base64.b64encode(("master|drawings|%s" % name).encode()).decode()
    return {
        "code": "drawing_%s_%s" % (stem, fmt.lower()),
        "name": None,
        "media": {"mime": "text/plain", "altText": name, "url": "/medias/%s?context=%s" % (name, context)},
        "isPrivate": False,
        "mediaRealFileName": name,
        "rootProductCategories": list(lines),
        "drawingFormat": fmt,
        "drawingCategory": category,
        "drawingPreview": "/medias/%s.png?context=%s" % (stem, context),
        "productCodes": list(codes or [code]),
    }


def product(code, lines=("G10_SST", "A10_LV_SST"), formats=("IFC", "STL", "SAT"), simplified=True):
    """Every file the library has of a product: its 2D drawings, and its 3D model in each format, both ways."""
    files = [document(code, "DWG", "DRAWING_2D", lines), document(code, "PDF", "DRAWING_2D", lines)]
    for fmt in formats:
        files.append(document(code, fmt, "DRAWING_3D", lines))
        if simplified:
            files.append(document(code, fmt, "DRAWING_3D_SIMPLIFIED", lines))
    files.append(document(code, "DRAWING_3D_REVIT", "DRAWING_3D", lines))
    return files


class FakeLibrary:
    """strongtie.lv as plugin_models' HTTP client sees it: search.json, and the files under /medias/."""

    def __init__(self, documents):
        self.documents = documents
        self.requested = []
        self.agents = set()

    @staticmethod
    def matches(doc, query):
        text = query.get("combine", "").casefold()
        if text and not any(text in code.casefold() for code in doc["productCodes"]):
            return False
        if "fileFormat" in query and doc["drawingFormat"] != query["fileFormat"]:
            return False
        if "drawingFormats" in query and doc["drawingCategory"] != query["drawingFormats"]:
            return False
        if "productRange" in query and query["productRange"] not in doc["rootProductCategories"]:
            return False
        return True

    def answer(self, url):
        parts = urllib.parse.urlsplit(url)
        if parts.netloc != "www.strongtie.lv":
            return 404, b"Not found"
        if parts.path == "/en-LV/bim-and-cad-library/search.json":
            query = dict(urllib.parse.parse_qsl(parts.query))
            found = sorted((d for d in self.documents if self.matches(d, query)), key=lambda d: d["productCodes"][0])
            page = int(query.get("page", 0))
            body = {
                "pagination": {
                    "pageSize": 30,
                    "currentPage": page,
                    "sort": "bimProductCodeSort",
                    "numberOfPages": -(-len(found) // 30),
                    "totalNumberOfResults": len(found),
                },
                # The library answers no documents with null, not with a list.
                "documents": found[page * 30 : (page + 1) * 30] or None,
                "facets": {},
            }
            return 200, json.dumps(body).encode()
        if parts.path.startswith("/medias/") and "context=" in parts.query:
            return 200, ("ISO-10303-21;\n/* %s */\n" % parts.path[len("/medias/") :]).encode()
        return 404, b"<html>Not found</html>"

    def request(self, http, url, headers=None, data=None, method=None, timeout=60):
        self.requested.append(url)
        self.agents.add(http.user_agent)
        status, body = self.answer(url)
        return pm.Response(status, {}, body, url)


CATALOGUE = (
    product("AKR135G", lines=("G10_SST", "A10_LV_SST", "A20_LV_SST", "A40_GB_SST"))
    + product("AKR135LG")
    + product("AKR95G", lines=("G10_SST",), simplified=False)
    + product("CNA4.0X40", lines=("G20_SST", "A20_LV_SST"), formats=("IFC",))
    + product("CNA4.0X40S", lines=("G20_SST",), formats=("IFC",))
    + product("SDW22600-R50E", lines=("G20_SST", "A20_LV_SST"))
    + product("BSNN100/140", lines=("G10_SST",))
    # A product with no IFC model, and one with no 3D model at all.
    + product("ABR9015", lines=("G10_SST",), formats=("SAT",))
    + [document("ETA", "PDF", "DRAWING_2D", lines=("G30_SST",))]
)


@pytest.fixture
def library(monkeypatch, tmp_path):
    fake = FakeLibrary(list(CATALOGUE))
    monkeypatch.setenv("PARTCAD_STRONGTIE_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(pm.Http, "request", lambda http, url, **kwargs: fake.request(http, url, **kwargs))
    return fake


def run(api, request=None):
    request = dict(request or {}, api=api)
    request.setdefault("partcad_version", "0.10.98")
    return runpy.run_path(str(SCRIPT), init_globals={"request": request}, run_name=api)


def ask(key, subfolder="", parameters=None):
    """A key, asked the way PartCAD asks it: scoped to the package's subfolder, and taken apart."""
    query = pm.query_of(key)
    query["subfolder"] = subfolder
    scoped = "%s/%s" % (subfolder, key) if subfolder else key
    return run("get", {"key": scoped, "query": query, "parameters": parameters or {}})["output"]["result"]


@pytest.fixture
def strongtie():
    """The script's functions, without calling any API."""
    return run("__main__")


# --- the catalogue: what it is ----------------------------------------------


def test_meta_of_the_root(library):
    meta = ask("meta")
    assert meta["suppliers"] == {PROVIDER: {}}
    assert meta["objectKinds"] == meta["searchKinds"] == meta["instanceKinds"] == ["part"]
    assert meta["searchScope"] == "tree"
    assert meta["manufacturable"] is False
    assert "connectors" in meta["desc"] and "fasteners" in meta["desc"]
    assert library.requested == []  # nothing to ask strongtie.lv for


def test_meta_of_a_product_line(library):
    meta = ask("meta", "fasteners")
    assert meta["url"] == "https://www.strongtie.lv/en-LV/product-lines/fasteners"
    assert "'Fasteners' (G20_SST)" in meta["desc"]
    assert meta["suppliers"] == {PROVIDER: {}}


def test_deps(library):
    assert ask("deps") == [
        "anchors-fixings",
        "clt-connection",
        "connectors",
        "connectors-for-roof-trusses",
        "fasteners",
        "outdoor-architecture",
        "timber-frame-structure",
    ]
    assert ask("deps", "connectors") == []


def test_no_such_product_line(library):
    assert ask("meta", "others") is None
    assert pm.refusal()["kind"] == "NotFound"


def test_the_root_lists_nothing(library):
    assert ask("objects/part") == {}
    assert ask("objects/sketch", "connectors") == {}
    assert library.requested == []


# --- the catalogue: listing a product line -----------------------------------


def test_a_product_line_lists_its_products_with_an_ifc_model(library):
    parts = ask("objects/part", "connectors")
    # ABR9015 has no IFC model, and ETA no 3D model at all; the fasteners are
    # another line.
    assert list(parts) == ["AKR135G", "AKR135LG", "AKR95G", "BSNN100/140"]
    akr = parts["AKR135G"]
    assert akr["type"] == "ifc"
    assert akr["vendor"] == "simpson-strong-tie"
    assert akr["sku"] == "AKR135G"
    assert "count_per_sku" not in akr
    assert akr["path"].startswith("AKR135G/") and akr["path"].endswith("/c-akr135g-3d-cad-mult-prod.ifc")
    assert akr["parameters"]["file"]["default"] == "c-akr135g-3d-cad-mult-prod.ifc"
    assert akr["parameters"]["source"]["default"] == "original"
    assert akr["url"] == "https://www.strongtie.lv/en-LV/bim-and-cad-library?combine=AKR135G"
    assert akr["desc"] == (
        "Simpson Strong-Tie AKR135G (CLT connection, Connectors, Timber frame structure): "
        "its 3D model, c-akr135g-3d-cad-mult-prod.ifc."
    )
    # A code with a '/' in it is named as it is, and its path holds it quoted.
    assert parts["BSNN100/140"]["path"].startswith("BSNN100%2F140/")


def test_a_product_in_several_lines_is_in_each(library):
    assert "AKR135G" in ask("objects/part", "timber-frame-structure")
    assert "AKR135G" in ask("objects/part", "clt-connection")
    assert ask("objects/part", "anchors-fixings") == {}


def test_a_box_says_how_many_are_in_it(library):
    parts = ask("objects/part", "fasteners")
    assert list(parts) == ["CNA4.0X40", "CNA4.0X40S", "SDW22600-R50E"]
    screw = parts["SDW22600-R50E"]
    assert screw["count_per_sku"] == 50
    assert screw["desc"].endswith("; sold 50 to the product code.")


def test_a_file_that_is_too_large_is_drawn_at_the_product_s_size(library):
    screw = ask("objects/part", "fasteners")["SDW22600-R50E"]
    assert screw["scale"] == pytest.approx(1 / 25.4)
    assert "drawn at 1/25.4: the file is 25.4 times the product's size" in screw["desc"]
    # Its STL file is right, and so is every file of every other product.
    assert "scale" not in ask("objects/part/SDW22600-R50E;format=stl")
    assert not any("scale" in part for part in ask("objects/part", "connectors").values())


def test_a_long_product_line_is_read_page_by_page(library):
    library.documents += [doc for n in range(65) for doc in product("TEST%03d" % n, lines=("A30_LV_SST",))]
    parts = ask("objects/part", "connectors-for-roof-trusses")
    assert list(parts) == ["TEST%03d" % n for n in range(65)]
    pages = [url for url in library.requested if "productRange=A30_LV_SST" in url]
    assert len(pages) == 3


def test_what_was_asked_is_kept_for_a_day(library):
    ask("objects/part", "connectors")
    asked = len(library.requested)
    assert asked == 1
    ask("objects/part", "connectors")
    assert len(library.requested) == asked


def test_the_plugin_says_who_it_is(library):
    ask("objects/part", "connectors")
    (agent,) = library.agents
    assert "PartCAD-strongtie/" in agent
    assert "github.com/partcad/svc-commerce-simpson-strong-tie" in agent


def test_listing_in_the_formats_the_user_prefers(library):
    parts = ask("objects/part", "connectors", parameters={"formats": "stl ifc"})
    assert parts["AKR135G"]["type"] == "stl"
    assert parts["AKR135G"]["path"].endswith("/c-akr135g-3d-cad-mult-prod.stl")
    simplified = ask("objects/part", "connectors", parameters={"source": "preview"})
    # AKR95G has no simplified model.
    assert list(simplified) == ["AKR135G", "AKR135LG", "BSNN100/140"]
    assert simplified["AKR135G"]["path"].endswith("/c-akr135g-3d-cad-mult-prod-noholes.ifc")
    assert "simplified 3D model, without its fastener holes" in simplified["AKR135G"]["desc"]


def test_formats_the_library_does_not_have(library):
    assert ask("objects/part", "connectors", parameters={"formats": "step"}) is None
    assert "'formats' asks for none of them" in pm.refusal()["message"]


# --- the catalogue: naming a product ------------------------------------------


def test_naming_a_product(library):
    akr = ask("objects/part/AKR135G")
    assert akr["type"] == "ifc"
    assert akr["sku"] == "AKR135G"
    assert akr["path"].endswith("/c-akr135g-3d-cad-mult-prod.ifc")
    # The same anywhere in the tree.
    assert ask("objects/part/AKR135G", "fasteners") == akr


def test_naming_a_product_spelled_another_way(library):
    assert ask("objects/part/akr135g")["sku"] == "AKR135G"


def test_naming_one_of_its_files(library):
    assert ask("objects/part/AKR135G;source=preview")["path"].endswith("/c-akr135g-3d-cad-mult-prod-noholes.ifc")
    assert ask("objects/part/AKR135G;format=stl")["type"] == "stl"
    assert ask("objects/part/AKR135G;format=sat")["path"].endswith("/c-akr135g-3d-cad-mult-prod.sat")
    named = ask("objects/part/AKR135G;file=c-akr135g-3d-cad-mult-prod-noholes.stl")
    assert named["type"] == "stl" and named["parameters"]["source"]["default"] == "preview"


def test_a_product_with_no_ifc_model_is_drawn_from_what_it_has(library):
    assert ask("objects/part/ABR9015")["type"] == "sat"


def test_a_product_with_no_3d_model(library):
    assert ask("objects/part/ETA") is None
    assert pm.refusal()["kind"] == "NotFound"
    assert "no file PartCAD reads" in pm.refusal()["message"]


def test_no_such_product(library):
    assert ask("objects/part/NOPE123") is None
    assert "has no product 'NOPE123'" in pm.refusal()["message"]


def test_a_name_that_is_no_product_code_costs_no_request(library):
    assert ask("objects/part/two%20words") is None
    assert library.requested == []


# --- the catalogue: its files ---------------------------------------------------


def test_a_part_s_file(library):
    path = ask("objects/part", "connectors")["AKR135G"]["path"]
    content = base64.b64decode(ask("files/" + path, "connectors"))
    assert content.startswith(b"ISO-10303-21;")
    assert b"c-akr135g-3d-cad-mult-prod.ifc" in content


def test_a_file_that_is_gone(library):
    assert ask("files/AKR135G/000000000000/gone.ifc") is None
    assert pm.refusal()["kind"] == "NotFound"


# --- the catalogue: searching ---------------------------------------------------


def test_search(library):
    found = ask("search/part?q=AKR&limit=10")
    assert list(found) == ["AKR135G", "AKR135LG", "AKR95G"]
    assert found["AKR95G"]["vendor"] == "simpson-strong-tie"


def test_the_code_asked_for_comes_first(library):
    assert list(ask("search/part?q=CNA4.0X40S")) == ["CNA4.0X40S"]
    assert list(ask("search/part?q=cna4.0x40")) == ["CNA4.0X40", "CNA4.0X40S"]
    assert list(ask("search/part?q=40S&limit=5")) == ["CNA4.0X40S"]


def test_search_in_a_product_line(library):
    assert list(ask("search/part?q=AKR135", "timber-frame-structure")) == ["AKR135G"]


def test_search_limit_and_nothing(library):
    assert len(ask("search/part?q=AKR&limit=2")) == 2
    assert ask("search/part?q=") == {}
    assert ask("search/sketch?q=AKR") == {}


def test_a_partcad_that_sends_the_key_alone(library):
    """Before 'request["query"]', a child package's keys came prefixed with its subfolder, and nothing else."""

    def old(key):
        return run("get", {"key": key, "parameters": {}})["output"]["result"]

    assert list(old("fasteners/objects/part")) == ["CNA4.0X40", "CNA4.0X40S", "SDW22600-R50E"]
    assert old("connectors/meta")["url"].endswith("/product-lines/connectors")
    assert old("objects/part/AKR135G")["sku"] == "AKR135G"
    assert list(old("search/part?q=AKR&limit=1")) == ["AKR135G"]


# --- the store ------------------------------------------------------------------


def test_pack_of(strongtie):
    pack_of = strongtie["pack_of"]
    assert pack_of("SDW22600-R50E") == 50
    assert pack_of("SDW22600-R50") == 50
    assert pack_of("AKR135G") == 1
    assert pack_of("N3.75X30G/1KG") == 1


def test_avail(library):
    def avail(vendor, sku):
        return run("avail", {"vendor": vendor, "sku": sku, "count": 1, "count_per_sku": 1})["output"]["available"]

    assert avail("simpson-strong-tie", "AKR135G") is True
    # Sold, whether or not the library has a 3D model of it.
    assert avail("simpson-strong-tie", "ETA") is True
    assert avail("simpson-strong-tie", "NOPE123") is False
    assert avail("simpson-strong-tie", None) is False
    assert avail("homedepot", "AKR135G") is False


def test_a_quote_says_what_to_ask_for_and_of_whom(library):
    cart = {
        "qos": "normal",
        "parts": {
            "a": {"vendor": "simpson-strong-tie", "sku": "AKR135G", "count": 4, "count_per_sku": 1},
            "b": {"vendor": "simpson-strong-tie", "sku": "SDW22600-R50E", "count": 60, "count_per_sku": 50},
        },
        "skus": [
            {"vendor": "simpson-strong-tie", "sku": "AKR135G", "count": 4, "parts": ["a"]},
            {"vendor": "simpson-strong-tie", "sku": "SDW22600-R50E", "count": 2, "parts": ["b"]},
        ],
    }
    output = run("quote", {"cart": cart, "parameters": {"currency": "EUR"}})["output"]
    assert output["price"] is None
    assert output["currency"] == "EUR"
    assert output["qos"] == "normal"
    assert output["cartId"] == "AKR135G=4&SDW22600-R50E=2"
    assert [(line["sku"], line["count"]) for line in output["lines"]] == [("AKR135G", 4), ("SDW22600-R50E", 2)]
    message = output["message"]
    assert message.startswith("Simpson Strong-Tie publishes no prices online: ask Simpson Strong-Tie Poland")
    assert "for 4 x AKR135G, 2 x SDW22600-R50E (50 each) - at " in message
    assert "poland@strongtie.com" in message and "https://www.strongtie.lv/en-LV/contact-us" in message


def test_a_quote_for_a_partcad_that_sends_the_parts_alone(library):
    cart = {
        "parts": {
            "a": {"vendor": "simpson-strong-tie", "sku": "SDW22600-R50E", "count": 60, "count_per_sku": 50},
            "b": {"vendor": "simpson-strong-tie", "sku": "akr135g", "count": 3, "count_per_sku": 1},
        }
    }
    output = run("quote", {"cart": cart})["output"]
    # Whole boxes, and each code as the library spells it.
    assert [(line["sku"], line["count"]) for line in output["lines"]] == [("SDW22600-R50E", 2), ("AKR135G", 3)]
    assert output["currency"] == "EUR"


def test_a_quote_for_what_simpson_strong_tie_does_not_sell(library):
    other = {"skus": [{"vendor": "homedepot", "sku": "321563353", "count": 1}], "parts": {}}
    with pytest.raises(Exception, match="sold by 'homedepot'"):
        run("quote", {"cart": other})
    unknown = {"skus": [{"vendor": "simpson-strong-tie", "sku": "NOPE123", "count": 1}], "parts": {}}
    with pytest.raises(Exception, match="no product 'NOPE123'"):
        run("quote", {"cart": unknown})
    nothing = {"parts": {"a": {"count": 1}}}
    with pytest.raises(Exception, match="has no vendor and SKU"):
        run("quote", {"cart": nothing})


def test_an_order_is_not_placed_online(library):
    with pytest.raises(Exception) as raised:
        run("order", {"cartId": "AKR135G=4&SDW22600-R50E=2", "dryRun": True})
    message = str(raised.value)
    assert "nothing was ordered" in message
    assert "4 x AKR135G, 2 x SDW22600-R50E (50 each)" in message
    link = message[message.index("mailto:") :]
    assert link.startswith("mailto:poland@strongtie.com?subject=Order%20request&body=")
    body = urllib.parse.unquote(link.partition("&body=")[2])
    assert "  4 x AKR135G\n  2 x SDW22600-R50E (50 each)" in body
    assert library.requested == []


def test_an_order_of_nothing(library):
    with pytest.raises(Exception, match="names nothing to order"):
        run("order", {"cartId": "", "dryRun": True})


def test_caps_and_unknown_apis(library):
    assert run("caps")["output"] == {}
    with pytest.raises(Exception, match="Unknown API"):
        run("frobnicate")


# --- strongtie.lv itself ----------------------------------------------------------


live = pytest.mark.skipif(not os.environ.get("STRONGTIE_LIVE"), reason="asks strongtie.lv: set STRONGTIE_LIVE=1")


@live
def test_live_a_product_and_its_ifc_model(monkeypatch, tmp_path):
    monkeypatch.setenv("PARTCAD_STRONGTIE_CACHE", str(tmp_path / "cache"))
    akr = ask("objects/part/AKR135G")
    assert akr is not None, pm.refusal()
    assert akr["type"] == "ifc" and akr["sku"] == "AKR135G"
    content = base64.b64decode(ask("files/" + akr["path"]))
    assert content.startswith(b"ISO-10303-21;")
    assert b"IFCBUILDINGELEMENTPROXY" in content and b"AKR135G" in content


@live
def test_live_search_and_a_product_line(monkeypatch, tmp_path):
    monkeypatch.setenv("PARTCAD_STRONGTIE_CACHE", str(tmp_path / "cache"))
    assert "AKR135G" in ask("search/part?q=AKR135&limit=10")
    fasteners = ask("objects/part", "fasteners")
    assert fasteners, pm.refusal()
    assert fasteners["SDW22600-R50E"]["count_per_sku"] == 50
    # Until the library's file is right (see MISSCALED in strongtie.py).
    assert fasteners["SDW22600-R50E"]["scale"] == pytest.approx(1 / 25.4)
    assert run("avail", {"vendor": "simpson-strong-tie", "sku": "AKR135G"})["output"]["available"] is True
