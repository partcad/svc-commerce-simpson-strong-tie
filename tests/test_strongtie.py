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
model as drawn or simplified, and the product lines it is in. And a made-up
Ottensten answers for the store, in the shape a Shopify store answers its
collections in: products, their options, and their variants' SKUs, prices and
stock.

    python -m pytest tests
    STRONGTIE_LIVE=1 python -m pytest tests   # and against strongtie.lv itself
"""

import base64
import json
import os
import re
import runpy
import shutil
import sys
import urllib.parse
from pathlib import Path

import plugin_models as pm
import pytest

PACKAGE = Path(__file__).resolve().parent.parent
SCRIPT = PACKAGE / "strongtie.py"
PROVIDER = "//pub/svc/commerce/simpson-strong-tie:ottensten"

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

    def __init__(self, documents, shops=None):
        self.documents = documents
        self.shops = shops or {}
        self.requested = []
        self.agents = set()

    @staticmethod
    def matches(doc, query):
        text = query.get("combine", "")
        if len(text) > 1 and text[0] == text[-1] == '"':
            text = text[1:-1]
        elif " " in text.strip():
            # strongtie.lv answers words it does not find as one code with the
            # library at large.
            text = ""
        elif "." in text and "0X" in text.upper():
            # And a code with a point in it with another product.
            text = "AKR"
        text = text.casefold()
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
        if parts.netloc in self.shops:
            return self.shop(parts)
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

    def shop(self, parts):
        """A Shopify storefront: its collection of Simpson Strong-Tie products, page by page."""
        if parts.path != "/collections/simpson-strong-tie/products.json":
            return 404, b"<html>Not found</html>"
        query = dict(urllib.parse.parse_qsl(parts.query))
        limit, page = int(query.get("limit", 30)), int(query.get("page", 1))
        products = self.shops[parts.netloc][(page - 1) * limit : page * limit]
        return 200, json.dumps({"products": products}).encode()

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
    # A code of several words, which the library finds only as a phrase.
    + product("CLR Plus SK 5x40", lines=("A40_LV_SST",), formats=("IFC",), simplified=False)
    # A product with no IFC model, and one with no 3D model at all.
    + product("ABR9015", lines=("G10_SST",), formats=("SAT",))
    + [document("ETA", "PDF", "DRAWING_2D", lines=("G30_SST",))]
)


VARIANT_IDS = iter(range(56510412980001, 56510412999999))


def shopify_product(handle, title, options, variants):
    """A product as a Shopify store's JSON has it: variants of (SKU, price, in stock, option values)."""
    return {
        "id": next(VARIANT_IDS),
        "title": title,
        "handle": handle,
        "vendor": "Simpson Strong-Tie",
        "options": [{"name": name, "position": n + 1, "values": []} for n, name in enumerate(options)],
        "variants": [
            dict(
                {"id": next(VARIANT_IDS), "title": " / ".join(values), "sku": sku, "price": price, "available": stock},
                **{"option%d" % (n + 1): value for n, value in enumerate(values)},
            )
            for sku, price, stock, values in variants
        ],
    }


OTTENSTEN_LV = [
    shopify_product(
        "simpson-strong-tie-ce-sertificeti-stura-lenki-abr",
        "Simpson Strong-Tie Pastiprināts leņķis koka un tērauda konstrukcijām",
        ["Izmērs"],
        [("ABR7015", "0.66", True, ["ABR7015"]), ("ABR9020", "0.53", True, ["ABR9020"])],
    ),
    # Sold in 250s, as the title says, under codes written without their dots.
    shopify_product(
        "simpson-strong-tie-cna-enkurnaglas-40mm-garuma",
        "Enkurnaglas CE sertificētas (35 - 100 mm; 250 gab.) Simpson-Strong-Tie",
        ["Diametrs", "Garums"],
        [("CNA31X35", "0.00", False, ["3.1 mm", "35 mm"]), ("CNA40X40", "7.10", True, ["4 mm", "40 mm"])],
    ),
    # Sold in 250s and 1500s, as the SKUs and an option of the package say.
    shopify_product(
        "enkurskruve-csa-5x50mm",
        "Simpson Strong-Tie enkurskrūves koka konstrukcijām 5 mm x 35-80 mm",
        ["Garums", "Daudzums iepakojumā"],
        [
            ("CSA5.0X40-SST-250PCS", "27.59", True, ["40 mm", "250"]),
            ("CSA5.0X40-SST-1500", "140.00", True, ["40 mm", "1500"]),
            (None, "0.00", False, ["35 mm", "1500"]),
        ],
    ),
    shopify_product(
        "akr-pastiprinats-lenkis",
        "Simpson Strong-Tie AKR pastiprinātais leņķis",
        ["Izmērs"],
        [("AKR135G", "9.32", True, ["AKR135G"]), ("AKR135LG", "9.80", False, ["AKR135LG"])],
    ),
    # The same code twice: the cheaper one is bought.
    shopify_product("akr135g-2", "AKR135G", ["Title"], [("AKR135G", "9.95", True, ["Default Title"])]),
    # A code that is itself a box of fifty, sold under it.
    shopify_product("sdw-ewp-ply", "SDW skrūves", ["Title"], [("SDW22600-R50E", "30.00", True, ["Default Title"])]),
    shopify_product("pelu-barjera", "Grauzēju fasādes barjera", ["Platums"], [("GAR25/42/25", "113.55", True, ["67"])]),
]

OTTENSTEN_LT = [
    shopify_product("akr", "Simpson Strong-Tie AKR kampas", ["Dydis"], [("AKR135G", "10.10", True, ["AKR135G"])])
]


@pytest.fixture(autouse=True)
def script_dir(monkeypatch, tmp_path):
    """The script, run from a directory of its own: with a models.json the test writes, not the package's."""
    folder = tmp_path / "package"
    folder.mkdir()
    shutil.copy(PACKAGE / "strongtie.py", folder / "strongtie.py")
    (folder / "models.json").write_text(json.dumps({"refused": {}, "assemblies": {}}), encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "SCRIPT", folder / "strongtie.py")
    return folder


@pytest.fixture
def library(monkeypatch, tmp_path):
    fake = FakeLibrary(list(CATALOGUE), {"ottensten.lv": OTTENSTEN_LV, "ottensten.lt": OTTENSTEN_LT})
    monkeypatch.setenv("PARTCAD_STRONGTIE_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("PARTCAD_OTTENSTEN_CACHE", str(tmp_path / "shop"))
    monkeypatch.setattr(pm.Http, "request", lambda http, url, **kwargs: fake.request(http, url, **kwargs))
    return fake


def run(api, request=None):
    request = dict(request or {}, api=api)
    request.setdefault("partcad_version", "0.10.98")
    # A user in Latvia, whom the European range is for, unless a test says otherwise.
    request.setdefault("userInfo", {"country": "LV", "currency": "EUR"})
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


def test_naming_a_product_whose_code_is_several_words(library):
    clr = ask("objects/part/CLR Plus SK 5x40")
    assert clr["sku"] == "CLR Plus SK 5x40" and clr["type"] == "ifc"
    assert list(ask("objects/part", "outdoor-architecture")) == ["CLR Plus SK 5x40"]


def test_naming_a_product_whose_code_has_a_point_in_it(library):
    assert ask("objects/part/CNA4.0X40")["sku"] == "CNA4.0X40"
    assert any("combine=%22CNA4.0X40%22" in url for url in library.requested)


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


def refuse(script_dir, refused, assemblies=None):
    models = {"refused": refused, "assemblies": assemblies or {}}
    (script_dir / "models.json").write_text(json.dumps(models), encoding="utf-8")


def test_a_product_whose_model_is_no_part_is_left_out_and_said_why(library, script_dir):
    refuse(
        script_dir,
        {
            "AKR95G": {"reason": "its model is 2 solids, and a part is one", "checked": "2026-12-16"},
            "AKR135LG": "it has faces that belong to no solid",
        },
    )
    assert list(ask("objects/part", "connectors")) == ["AKR135G", "BSNN100/140"]
    assert list(ask("search/part?q=AKR&limit=10")) == ["AKR135G"]
    asked = len(library.requested)
    assert ask("objects/part/akr95g") is None
    assert "Simpson Strong-Tie akr95g is left out of the catalogue: its model is 2 solids, and a part is one" in (
        pm.refusal()["message"]
    )
    assert ask("objects/part/AKR135LG") is None
    assert "it has faces that belong to no solid (see models.json in" in pm.refusal()["message"]
    # Refused from the list alone: the library is not asked.
    assert len(library.requested) == asked


def test_a_list_that_cannot_be_read_leaves_nothing_out_and_says_so(library, script_dir, capsys):
    (script_dir / "models.json").write_text("{", encoding="utf-8")
    assert "AKR95G" in ask("objects/part", "connectors")
    assert "models.json cannot be read, and nothing is left out" in capsys.readouterr().err
    (script_dir / "models.json").unlink()
    assert "AKR95G" in ask("objects/part", "connectors")


def test_the_package_s_lists_say_what_was_found_of_each_product():
    listed = json.loads((PACKAGE / "models.json").read_text(encoding="utf-8"))
    assert "tools/check_parts.py" in listed["about"]
    for code, entry in listed["refused"].items():
        assert entry["reason"] and re.fullmatch(r"\d{4}-\d\d-\d\d", entry["checked"])
        assert entry["part"] == "//pub/svc/commerce/simpson-strong-tie/europe:" + code
    for code, entry in (listed.get("assemblies") or {}).items():
        assert code not in listed["refused"] and entry["components"] > 1
        assert re.fullmatch(r"\d{4}-\d\d-\d\d", entry["checked"])
        assert entry["part"] == "//pub/svc/commerce/simpson-strong-tie/europe:" + code


def test_a_product_whose_model_is_several_bodies_is_an_assembly(library, script_dir):
    entry = {"checked": "2026-12-16", "components": 3, "part": "//pub/svc/commerce/simpson-strong-tie/europe:AKR95G"}
    refuse(script_dir, {}, {"AKR95G": entry})
    assert ask("meta")["objectKinds"] == ["part", "assembly"]
    assert list(ask("objects/part", "connectors")) == ["AKR135G", "AKR135LG", "BSNN100/140"]
    (akr,) = ask("objects/assembly", "connectors").values()
    assert akr["type"] == "ifc" and akr["bodies"] == "parts" and "parameters" not in akr
    assert akr["vendor"] == "simpson-strong-tie" and akr["sku"] == "AKR95G"
    assert akr["path"].startswith("AKR95G/") and akr["path"].endswith(".ifc")
    assert (
        akr["desc"]
        == "Simpson Strong-Tie AKR95G: its 3D model, c-akr95g-3d-cad-mult-prod.ifc, as an assembly of 3 parts."
    )
    assert list(ask("search/assembly?q=AKR&limit=10")) == ["AKR95G"]
    assert list(ask("search/part?q=AKR&limit=10")) == ["AKR135G", "AKR135LG"]


def test_an_assembly_is_named_as_one(library, script_dir):
    refuse(script_dir, {}, {"AKR95G": {"checked": "2026-12-16", "components": 3}})
    named = ask("objects/assembly/akr95g")
    assert named["type"] == "ifc" and named["bodies"] == "parts" and named["sku"] == "AKR95G"
    assert base64.b64decode(ask("files/" + named["path"])).startswith(b"ISO-10303-21;")
    assert ask("objects/part/AKR95G") is None
    assert "Simpson Strong-Tie AKR95G is an assembly - its model is several bodies" in pm.refusal()["message"]
    assert ask("objects/assembly/AKR135G") is None
    assert "Simpson Strong-Tie AKR135G is no assembly" in pm.refusal()["message"]
    # A catalogue with no assemblies says it holds parts.
    refuse(script_dir, {})
    assert ask("meta")["objectKinds"] == ["part"]


def test_the_code_asked_for_comes_first(library):
    assert list(ask("search/part?q=CNA4.0X40S")) == ["CNA4.0X40S"]
    assert list(ask("search/part?q=cna4.0x40")) == ["CNA4.0X40", "CNA4.0X40S"]
    assert list(ask("search/part?q=40S&limit=5")) == ["CNA4.0X40S"]


def test_words_that_are_no_code_are_answered_as_the_library_answers_them(library):
    # Asked again as a phrase, which finds nothing: what the words found stands.
    assert len(ask("search/part?q=angle bracket&limit=50")) > 0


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


# --- whom the European range is for --------------------------------------------


@pytest.mark.parametrize("country", ["LV", "DE", "EL", "GB", "UK", "lt"])
def test_the_european_range_is_for_the_european_union_and_the_united_kingdom(library, country):
    found = run("get", {"key": "objects/part/AKR135G", "userInfo": {"country": country}})["output"]["result"]
    assert found["sku"] == "AKR135G"


@pytest.mark.parametrize("country", ["US", "JP", "NO", "CH", ""])
def test_anybody_else_is_served_nothing_and_told_why(library, country):
    def get(key, subfolder=""):
        query = pm.query_of(key)
        query["subfolder"] = subfolder
        scoped = "%s/%s" % (subfolder, key) if subfolder else key
        return run("get", {"key": scoped, "query": query, "userInfo": {"country": country}})

    meta = get("meta")["output"]["result"]
    assert meta["objectKinds"] == [] and meta["manufacturable"] is False
    assert "European Union and the United Kingdom" in meta["desc"]
    assert ("'%s'" % country if country else "set 'country' in ~/.partcad/config.yaml") in meta["desc"]
    assert get("deps")["output"]["result"] == []
    assert get("objects/part", "connectors")["output"]["result"] == {}
    assert get("search/part?q=AKR")["output"]["result"] == {}
    assert get("objects/part/AKR135G")["output"]["result"] is None
    assert "European Union" in pm.refusal()["message"]
    # Nothing was asked of strongtie.lv.
    assert not [url for url in library.requested if "strongtie" in url]


# --- the store ------------------------------------------------------------------


def test_pack_of(strongtie):
    pack_of = strongtie["pack_of"]
    assert pack_of("SDW22600-R50E") == 50
    assert pack_of("SDW22600-R50") == 50
    assert pack_of("AKR135G") == 1
    assert pack_of("N3.75X30G/1KG") == 1


def test_what_a_store_sku_is(strongtie):
    split = strongtie["split_sku"]
    assert split("ABR9020") == ("ABR9020", None)
    assert split("CSA5.0X35-SST-250PCS") == ("CSA5.0X35", 250)
    assert split("CSA5.0X40S-SST-A4-1500") == ("CSA5.0X40S", 1500)
    # 'A4' is a grade of stainless steel, not four of anything.
    assert split("CSA5.0X40S-SST-A4") == ("CSA5.0X40S", None)
    assert split("CNA4.0X40-250PCS") == ("CNA4.0X40", 250)
    assert split("SDW22600-R50E") == ("SDW22600-R50E", None)
    assert split("SPF170L.") == ("SPF170L", None)
    loose = strongtie["loose"]
    assert loose("CNA4.0X40") == loose("CNA40X40") == "cna40x40"
    assert loose("BSNN100/140") == "bsnn100/140"


def avail(sku, vendor="simpson-strong-tie", **request):
    request.update({"vendor": vendor, "sku": sku, "count": 1, "count_per_sku": 1})
    return run("avail", request)["output"]["available"]


def test_avail(library):
    assert avail("ABR9020") is True
    # Written without its dots, and in packs, at the store.
    assert avail("CNA4.0X40") is True
    assert avail("CSA5.0X40") is True
    # Out of stock, not sold for anything, or not sold at all.
    assert avail("AKR135LG") is False
    assert avail("CNA3.1X35") is False
    assert avail("NOPE123") is False
    assert avail(None) is False
    assert avail("ABR9020", vendor="homedepot") is False


def skus(*lines):
    return {"skus": [{"vendor": "simpson-strong-tie", "sku": sku, "count": count} for sku, count in lines]}


def store_id(sku, products=OTTENSTEN_LV, price=None):
    return next(
        v["id"] for p in products for v in p["variants"] if v["sku"] == sku and (price is None or v["price"] == price)
    )


def test_a_quote_is_the_store_s_price_of_whole_packs(library):
    cart = dict(skus(("ABR9020", 10), ("CNA4.0X40", 300), ("AKR135G", 4)), qos="normal", parts={})
    output = run("quote", {"cart": cart})["output"]
    # 10 brackets, 2 packs of 250 nails, 4 brackets of the cheaper of two.
    assert output["price"] == pytest.approx(10 * 0.53 + 2 * 7.10 + 4 * 9.32)
    assert output["currency"] == "EUR"
    assert output["qos"] == "normal"
    nails = output["lines"][1]
    assert (nails["storeSku"], nails["pieces"], nails["piecesPerPack"], nails["packs"]) == ("CNA40X40", 300, 250, 2)
    assert nails["url"].startswith(
        "https://ottensten.lv/products/simpson-strong-tie-cna-enkurnaglas-40mm-garuma?variant="
    )
    items = sorted([(store_id("ABR9020"), 10), (store_id("CNA40X40"), 2), (store_id("AKR135G", price="9.32"), 4)])
    link = "https://ottensten.lv/cart/" + ",".join("%d:%d" % item for item in items)
    assert output["cartId"] == link
    message = output["message"]
    assert message.startswith("ottensten.lv's prices, before the taxes and delivery its checkout adds: ")
    assert "10 x ABR9020 at 0.53, 2 packs of 250 CNA40X40 at 7.10, 4 x AKR135G at 9.32" in message
    assert message.endswith("Check out at " + link)


def test_the_pack_that_costs_least(library):
    def bought(pieces):
        (line,) = run("quote", {"cart": skus(("CSA5.0X40", pieces))})["output"]["lines"]
        return line["storeSku"], line["packs"], line["price"]

    assert bought(1200) == ("CSA5.0X40-SST-250PCS", 5, pytest.approx(5 * 27.59))
    assert bought(1500) == ("CSA5.0X40-SST-1500", 1, pytest.approx(140.00))


def test_a_code_that_is_a_box(library):
    # Two of SDW22600-R50E are a hundred screws: two boxes of fifty.
    (line,) = run("quote", {"cart": skus(("SDW22600-R50E", 2))})["output"]["lines"]
    assert (line["pieces"], line["piecesPerPack"], line["packs"], line["price"]) == (100, 50, 2, 60.0)


def test_a_quote_for_a_partcad_that_sends_the_parts_alone(library):
    cart = {
        "parts": {
            "a": {"vendor": "simpson-strong-tie", "sku": "CNA4.0X40", "count": 600, "count_per_sku": 1},
            "b": {"vendor": "simpson-strong-tie", "sku": "ABR9020", "count": 3, "count_per_sku": 1},
        }
    }
    output = run("quote", {"cart": cart})["output"]
    assert [(line["sku"], line["packs"]) for line in output["lines"]] == [("ABR9020", 3), ("CNA4.0X40", 3)]


def test_a_quote_for_what_the_store_does_not_sell(library):
    with pytest.raises(Exception, match="sold by 'homedepot'"):
        run("quote", {"cart": {"skus": [{"vendor": "homedepot", "sku": "321563353", "count": 1}], "parts": {}}})
    with pytest.raises(Exception, match="ottensten.lv does not sell Simpson Strong-Tie's 'NOPE123'"):
        run("quote", {"cart": skus(("NOPE123", 1))})
    with pytest.raises(Exception, match="cannot sell Simpson Strong-Tie's 'AKR135LG' now: it is out of stock"):
        run("quote", {"cart": skus(("AKR135LG", 1))})
    with pytest.raises(Exception, match="has no vendor and SKU"):
        run("quote", {"cart": {"parts": {"a": {"count": 1}}}})


def test_the_storefront_of_the_user_s_country(library):
    def akr(**request):
        (line,) = run("quote", dict(request, cart=skus(("AKR135G", 1))))["output"]["lines"]
        return line["unitPrice"], line["url"].split("/")[2]

    assert akr() == (9.32, "ottensten.lv")
    assert akr(userInfo={"country": "LV"}) == (9.32, "ottensten.lv")
    assert akr(userInfo={"country": "LT"}) == (10.10, "ottensten.lt")
    assert akr(userInfo={"country": "EE"}) == (9.32, "ottensten.lv")
    # Or the one the user says.
    assert akr(userInfo={"country": "LV"}, parameters={"shop": "https://ottensten.lt/"}) == (10.10, "ottensten.lt")
    with pytest.raises(Exception, match="'shop' is one of Ottensten's storefronts"):
        akr(parameters={"shop": "shop.example.com"})


def test_prices_are_kept_an_hour(library):
    run("quote", {"cart": skus(("ABR9020", 1))})
    asked = len(library.requested)
    assert asked == 1
    run("avail", {"vendor": "simpson-strong-tie", "sku": "AKR135G"})
    assert len(library.requested) == asked


def test_an_order_is_placed_at_the_store_s_checkout(library):
    link = run("quote", {"cart": skus(("ABR9020", 2))})["output"]["cartId"]
    asked = len(library.requested)
    with pytest.raises(Exception) as raised:
        run("order", {"cartId": link, "dryRun": True})
    message = str(raised.value)
    assert "nothing was ordered here" in message
    assert "Open %s to check out" % link in message
    assert len(library.requested) == asked


def test_an_order_of_a_cart_that_is_not_ottensten_s(library):
    for cart in ("", "AKR135G=4", "https://shop.example.com/cart/1:2", "http://ottensten.lv/cart/1:2"):
        with pytest.raises(Exception, match="is not the cart of a quote from Ottensten"):
            run("order", {"cartId": cart, "dryRun": True})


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


@live
def test_live_ottensten_quotes_a_product_of_the_library(monkeypatch, tmp_path):
    monkeypatch.setenv("PARTCAD_OTTENSTEN_CACHE", str(tmp_path / "shop"))
    store = run("__main__")
    shop = store["Shop"]({})
    offers = [offer for offer in shop.offers() if offer.buyable()]
    assert offers, "ottensten.lv sells nothing of Simpson Strong-Tie's now"
    # One the library knows, in stock: ABR9020 and the like.
    code = next(offer.code for offer in offers if offer.code.upper().startswith(("ABR", "AB", "AKR", "CNA")))
    assert run("avail", {"vendor": "simpson-strong-tie", "sku": code})["output"]["available"] is True
    output = run("quote", {"cart": skus((code, 1))})["output"]
    assert output["price"] > 0 and output["currency"] == "EUR"
    assert output["cartId"].startswith("https://ottensten.lv/cart/")
