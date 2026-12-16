#
# svc-commerce-simpson-strong-tie, 2026
#
# Licensed under Apache License, Version 2.0.
#
"""Tests of the American range: //pub/svc/commerce/sap's sap_commerce.py, as 'strongtie_us' enriches it.

The site is a fake that answers the way strongtie.com's OCC API does - its
drawing finder, its products, its search and its category tree - so nothing is
asked of strongtie.com. The parameters are the ones partcad.yaml gives
'strongtie_us', read from it, so the declaration is what is tested; the tree is
one built from the fake site, served at the URL partcad.yaml names.
"""

import base64
import json
import os
import pathlib
import re
import runpy
import subprocess
import urllib.parse

import plugin_models as pm
import pytest
import yaml

PACKAGE = pathlib.Path(__file__).resolve().parent.parent
# The URL partcad.yaml names the tree by.
INDEX_URL = yaml.safe_load((PACKAGE / "partcad.yaml").read_text(encoding="utf-8"))["repositories"]["strongtie_us"][
    "with"
]["index"]
API = "https://api-ordering.strongtie.com/occ/v2/sstpim"
FILES = "https://ssttoolbox.widen.net/content"


def drawing(code, fmt, dimension="3D", name=None):
    stem = "C_%s_3D_CAD_MULT_Prod" % code.replace(" ", "_")
    ext = fmt.lower()
    return {
        "id": "%s_%s" % (stem, ext),
        "drawingName": name or "%s Multi View (3d)" % code,
        "drawingDimension": dimension,
        "fileType": fmt,
        "url": "%s/%s/original/%s.%s?u=cjmyin&download=true" % (FILES, code.lower()[:10], stem, ext),
    }


# The drawing finder: two formats of most products, a 2D drawing to be left
# out, and a 3D model with a name of another kind.
DRAWINGS = [
    drawing("LUS26", "IFC"),
    drawing("LUS26", "STL"),
    drawing("LUS28", "IFC"),
    drawing("HDU2-SDS2.5", "IFC"),
    drawing("HDU4-SDS2.5", "IFC"),
    drawing("H2.5A", "IFC"),
    drawing("H2.5A", "STL"),
    drawing("SDWS22600DB", "IFC"),
    drawing("SSTB16-R50", "IFC"),
    drawing("ZZTOP9", "STL"),
    drawing("LUS26", "DWG", dimension="2D", name="LUS26 Plan View"),
    drawing("NOTAPRODUCT", "IFC", name="A rendering of everything"),
]

# What products/<code> answers: a variant, filed by its base product's page.
PRODUCTS = {
    "LUS26": {
        "code": "LUS26",
        "name": "LUS26",
        "baseProduct": "LUS_Hanger",
        "url": "/facemounthangersssl_solidsawnlumberconnector/lus_hanger/p/lus#lus26",
        "descriptionShorts": "LUS Galvanized Face-Mount Joist Hanger for 2x6",
    },
    "LUS28": {
        "code": "LUS28",
        "name": "LUS28",
        "baseProduct": "LUS_Hanger",
        "url": "/facemounthangersssl_solidsawnlumberconnector/lus_hanger/p/lus#lus28",
        "descriptionShorts": "LUS Galvanized Face-Mount Joist Hanger for 2x8",
    },
    "SDWS22600DB": {
        "code": "SDWS22600DB",
        "name": "SDWS22600DB",
        "baseProduct": "SDWS-DB_Screw",
        "url": "/strongdrive_exteriorwoodscrews/sdws-db_screw/p/sdws#sdws22600db",
        "descriptionShorts": "Strong-Drive SDWS TIMBER Screw - 0.220 in. x 6 in.",
    },
    "SSTB16-R50": {
        "code": "SSTB16-R50",
        "name": "SSTB16",
        "baseProduct": "SSTB_Bolt",
        "url": "/anchorbolts_concreteconnectorsandanchors/sstb_bolt/p/sstb#sstb16",
        "descriptionShorts": "SSTB Anchor Bolt, box of 50",
    },
}

# What the product search finds: base products, by their names.
SEARCHABLE = [
    {"code": "H25A_HTie", "name": "H2.5A", "url": "/hurricaneties_strapsandties/h25a_htie/p/h25a", "summary": "Tie"},
    {"code": "HDU_Holdown", "name": "HDU", "url": "/sdsscrewholdowns_holdowns/hdu_holdown/p/hdu"},
    {"code": "HDUE_Holdown", "name": "HDUE™", "url": "/sdsscrewholdowns_holdowns/hdue_holdown/p/hdue"},
]


def category(id, name, *children):
    return {
        "id": id,
        "name": name,
        "url": "/sstpim/catalogs/x/Online/categories/" + id,
        "subcategories": list(children),
    }


TREE = {
    "id": "Online",
    "categories": [
        category(
            "AllConnectors",
            "Connectors",
            category(
                "WoodConnectors",
                "Wood Construction Connectors",
                category(
                    "SolidSawn_WoodConnectors",
                    "Solid Sawn Lumber Connectors",
                    category(
                        "FaceMountHangersSSL_SolidSawnLumberConnector", "Face-Mount Hangers for Solid Sawn Lumber"
                    ),
                    category("TopFlange_SolidSawn", "Top-Flange Hangers"),
                ),
                category(
                    "Holdowns_HoldownsandTensionTies",
                    "Holdowns",
                    category("SDSScrewHoldowns_Holdowns", "SDS Screw Holdowns"),
                ),
                category("HurricaneTies_StrapsandTies", "Seismic & Hurricane Ties®"),
            ),
            category("ColdFormed", "Cold-Formed Steel Connectors"),
        ),
        category(
            "AllFasteners",
            "Fasteners",
            category("StrongDrive_ExteriorWoodScrews", "Strong-Drive Exterior Wood Screws"),
        ),
    ],
}


class FakeOcc:
    """strongtie.com's OCC API, as far as the plugin asks it."""

    def __init__(self):
        self.drawings = list(DRAWINGS)
        self.requested = []
        self.user_agents = set()
        # Files published on GitHub, by URL.
        self.files = {}

    @staticmethod
    def answer(status, value):
        return pm.Response(status, {"Content-Type": "application/json"}, json.dumps(value).encode("utf-8"), "")

    def search(self, query):
        text, _, facets = query.partition(":relevance")
        facets = facets.strip(":").split(":") if facets.strip(":") else []
        pairs = list(zip(facets[0::2], facets[1::2]))
        return [
            d
            for d in self.drawings
            if text.casefold() in d["drawingName"].casefold() and all(d.get(f) == v for f, v in pairs)
        ]

    def request(self, http, url, headers=None, data=None, method=None, timeout=60):
        self.requested.append(url)
        self.user_agents.add(http.user_agent)
        parts = urllib.parse.urlsplit(url)
        params = dict(urllib.parse.parse_qsl(parts.query))
        if url in self.files:
            return pm.Response(200, {"Content-Type": "application/json"}, self.files[url], url)
        if url.startswith(FILES):
            return pm.Response(200, {}, b"ISO-10303-21; " + parts.path.encode(), url)
        path = parts.path[len(urllib.parse.urlsplit(API).path) :]
        if path == "/aggregatedSearch":
            found = self.search(params["v"])
            page = int(params.get("page", "0"))
            pages = max(1, -(-len(found) // 10))
            data = {
                "results": found[page * 10 : page * 10 + 10],
                "pagination": {"numberOfPages": pages, "currentPage": page},
            }
            return self.answer(200, {"brResults": {"drawing": {"searchPageData": data}}})
        if path == "/products/search":
            text = params["query"].partition(":")[0].casefold()
            found = [p for p in SEARCHABLE if p["name"].casefold().rstrip("™") in text or text in p["name"].casefold()]
            return self.answer(200, {"products": found, "pagination": {"totalResults": len(found)}})
        if path.startswith("/products/"):
            code = urllib.parse.unquote(path[len("/products/") :])
            if code in PRODUCTS:
                return self.answer(200, PRODUCTS[code])
            return self.answer(
                400,
                {"errors": [{"type": "UnknownIdentifierError", "message": "Product with code '%s' not found!" % code}]},
            )
        if path == "/catalogs/sstb2bProductCatalog/Online":
            return self.answer(200, TREE)
        return self.answer(404, {"errors": [{"type": "UnknownResourceError"}]})


@pytest.fixture
def site(monkeypatch, tmp_path):
    fake = FakeOcc()
    monkeypatch.setenv("PARTCAD_STRONGTIE-US_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("PARTCAD_SAP-COMMERCE_CACHE", str(tmp_path / "cache-unconfigured"))
    monkeypatch.setattr(pm.Http, "request", lambda http, url, **kwargs: fake.request(http, url, **kwargs))
    return fake


@pytest.fixture
def sap(sap_commerce):
    """The plugin's functions, without calling any API."""
    return runpy.run_path(str(sap_commerce), run_name="sap_commerce")


@pytest.fixture
def parameters(sap):
    """What partcad.yaml gives 'strongtie_us', with the defaults //pub/svc/commerce/sap declares."""
    return sap["parameters_from"](str(PACKAGE / "partcad.yaml"), "strongtie_us")


@pytest.fixture
def index(site, sap, parameters):
    """A tree built from the fake site, as 'python3 sap_commerce.py index' builds catalogs/us.json."""
    built = sap["Catalogue"]({}, sap["Settings"](parameters)).build_index(log=lambda line: None)
    site.files[INDEX_URL] = json.dumps(built).encode("utf-8")
    site.requested.clear()
    return built


def run(script, api, request=None):
    request = dict(request or {}, api=api)
    request.setdefault("userInfo", {"country": "US"})
    return runpy.run_path(str(script), init_globals={"request": request}, run_name=api)


def asker(script, parameters, country="US"):
    def ask(key, subfolder="", **more):
        query = pm.query_of(key)
        query["subfolder"] = subfolder
        scoped = "%s/%s" % (subfolder, key) if subfolder else key
        request = {
            "key": scoped,
            "query": query,
            "parameters": dict(parameters, **more),
            "userInfo": {"country": country},
        }
        return run(script, "get", request)["output"]["result"]

    return ask


@pytest.fixture
def ask(index, parameters, sap_commerce):
    return asker(sap_commerce, parameters)


# --- the declaration --------------------------------------------------------


def test_the_enrich_gives_the_site_and_the_base_its_defaults(parameters):
    assert parameters["api"] == API
    # The tree this package keeps, at the URL GitHub serves it at, by the commit that holds it.
    assert re.match(
        r"^https://raw[.]githubusercontent[.]com/partcad/svc-commerce-simpson-strong-tie/"
        r"[0-9a-f]{40}/catalogs/us[.]json$",
        parameters["index"],
    )
    assert parameters["countries"] == "US"
    assert parameters["modelCode"] == r"^(.+?) Multi View \(3d\)$"
    assert parameters["packPattern"] == r"-R(\d+)E?$"
    # From the base's declaration, which the enrich does not set.
    assert parameters["source"] == "auto" and parameters["formats"] == ""


def test_every_parameter_the_enrich_gives_is_one_the_plugin_takes(sap):
    import yaml

    config = yaml.safe_load((PACKAGE / "partcad.yaml").read_text(encoding="utf-8"))
    given = config["repositories"]["strongtie_us"]["with"]
    assert set(given) <= set(sap["PARAMETERS"])


# --- whom it is for ----------------------------------------------------------


@pytest.mark.parametrize("country", ["LV", "GB", "CA", ""])
def test_anybody_outside_its_countries_is_served_nothing_and_told_why(index, parameters, site, country, sap_commerce):
    ask = asker(sap_commerce, parameters, country=country)
    meta = ask("meta")
    assert meta["objectKinds"] == []
    assert "Simpson Strong-Tie's catalogue is for users in US" in meta["desc"]
    assert ("'%s'" % country if country else "set 'country'") in meta["desc"]
    assert ask("deps") == [] and ask("objects/part", "connectors") == {} and ask("search/part?q=LUS") == {}
    assert ask("objects/part/LUS26") is None
    # strongtie.com is asked nothing: only the tree, once.
    assert [url for url in site.requested if url != INDEX_URL] == []


def test_a_catalogue_for_everybody(index, parameters, sap_commerce):
    ask = asker(sap_commerce, dict(parameters, countries=""), country="JP")
    assert ask("deps") == ["connectors", "fasteners", "other"]


# --- the index -----------------------------------------------------------------


def test_the_index_is_the_tree_s_categories_that_have_parts(index):
    packages = index["packages"]
    assert packages[""]["children"] == ["connectors", "fasteners", "other"]
    assert packages["connectors"]["children"] == ["wood-construction-connectors"]
    wood = "connectors/wood-construction-connectors"
    assert packages[wood]["children"] == ["solid-sawn-lumber-connectors", "holdowns", "seismic-hurricane-ties"]
    # Categories with no products with 3D models are left out: Top-Flange
    # Hangers, Cold-Formed Steel Connectors.
    assert packages[wood + "/solid-sawn-lumber-connectors"]["children"] == ["face-mount-hangers-for-solid-sawn-lumber"]
    assert "connectors/cold-formed-steel-connectors" not in packages


def test_each_product_is_in_one_category_the_one_the_site_files_it_under(index):
    where = {code: path for path, entry in index["packages"].items() for code in entry["parts"]}
    hangers = (
        "connectors/wood-construction-connectors/solid-sawn-lumber-connectors/face-mount-hangers-for-solid-sawn-lumber"
    )
    assert where == {
        "LUS26": hangers,
        "LUS28": hangers,
        # Found by the product search: the product named so...
        "H2.5A": "connectors/wood-construction-connectors/seismic-hurricane-ties",
        # ...and the product whose name begins the code - HDU, not HDUE.
        "HDU2-SDS2.5": "connectors/wood-construction-connectors/holdowns/sds-screw-holdowns",
        "HDU4-SDS2.5": "connectors/wood-construction-connectors/holdowns/sds-screw-holdowns",
        "SDWS22600DB": "fasteners/strong-drive-exterior-wood-screws",
        # In a category the tree does not have, or in none at all.
        "SSTB16-R50": "other",
        "ZZTOP9": "other",
    }
    listed = [code for entry in index["packages"].values() for code in entry["parts"]]
    assert sorted(listed) == sorted(where) == sorted(index["parts"])
    assert index["parts"]["HDU2-SDS2.5"]["product"] == "HDU_Holdown"
    assert index["products"]["LUS_Hanger"]["url"].startswith("/facemounthangersssl_solidsawnlumberconnector/")


def test_the_index_has_each_code_s_files_best_first_and_what_it_is_called(index):
    lus = index["parts"]["LUS26"]
    assert lus["files"] == ["C_LUS26_3D_CAD_MULT_Prod.ifc", "C_LUS26_3D_CAD_MULT_Prod.stl"]
    assert lus["title"] == "LUS Galvanized Face-Mount Joist Hanger for 2x6"
    assert index["parts"]["H2.5A"]["title"] == "Tie"
    assert "title" not in index["parts"]["ZZTOP9"]
    assert index["format"] == 1 and index["api"] == API


# --- what PartCAD is answered ------------------------------------------------------


def test_meta_and_deps(ask):
    meta = ask("meta")
    assert meta["searchScope"] == "tree" and meta["objectKinds"] == ["part"]
    assert meta["suppliers"] == {"//pub/svc/commerce/homedepot:homedepot": {}, "//pub/svc/commerce/lowes:lowes": {}}
    assert "Categories: connectors, fasteners, other." in meta["desc"]
    assert meta["url"] == "https://www.strongtie.com"
    holdowns = ask("meta", "connectors/wood-construction-connectors/holdowns")
    assert holdowns["desc"] == "Simpson Strong-Tie's 'Holdowns': 0 products with 3D models, in 1 categories below."
    assert holdowns["url"] == "https://www.strongtie.com/holdowns_holdownsandtensionties/category"
    assert ask("deps", "connectors/wood-construction-connectors/holdowns") == ["sds-screw-holdowns"]


def test_no_such_category(ask):
    assert ask("deps", "connectors/nothing") is None
    assert "no category 'connectors/nothing'" in pm.refusal()["message"]


def test_a_category_lists_its_parts_and_asks_nothing(ask, site):
    hangers = (
        "connectors/wood-construction-connectors/solid-sawn-lumber-connectors/face-mount-hangers-for-solid-sawn-lumber"
    )
    parts = ask("objects/part", hangers)
    assert list(parts) == ["LUS26", "LUS28"]
    lus = parts["LUS26"]
    assert lus["type"] == "ifc" and lus["vendor"] == "simpson-strong-tie" and lus["sku"] == "LUS26"
    assert lus["desc"] == (
        "Simpson Strong-Tie LUS26 - LUS Galvanized Face-Mount Joist Hanger for 2x6: "
        "its 3D model, C_LUS26_3D_CAD_MULT_Prod.ifc."
    )
    # The product's page, for every size of it.
    assert lus["url"] == "https://www.strongtie.com/facemounthangersssl_solidsawnlumberconnector/lus_hanger/p/lus"
    assert parts["LUS28"]["url"] == lus["url"]
    assert ask("objects/part") == {}
    # strongtie.com is asked nothing: only the tree, once.
    assert [url for url in site.requested if url != INDEX_URL] == []


def test_a_box_and_an_stl_file_in_inches(ask):
    assert ask("objects/part", "other")["SSTB16-R50"]["count_per_sku"] == 50
    zz = ask("objects/part", "other")["ZZTOP9"]
    assert zz["type"] == "stl" and zz["scale"] == 25.4
    assert zz["desc"].endswith("C_ZZTOP9_3D_CAD_MULT_Prod.stl, drawn at 25.4 times its numbers.")
    assert "scale" not in ask("objects/part", "fasteners/strong-drive-exterior-wood-screws")["SDWS22600DB"]


def test_listing_in_the_formats_the_user_prefers(ask):
    hangers = (
        "connectors/wood-construction-connectors/solid-sawn-lumber-connectors/face-mount-hangers-for-solid-sawn-lumber"
    )
    parts = ask("objects/part", hangers, formats="stl")
    # LUS28 has no STL file, and meshes only were asked for.
    assert list(parts) == ["LUS26"] and parts["LUS26"]["type"] == "stl"


def test_search_is_answered_from_the_index(ask, site):
    assert list(ask("search/part?q=lus26")) == ["LUS26"]
    assert list(ask("search/part?q=HDU")) == ["HDU2-SDS2.5", "HDU4-SDS2.5"]
    # By what a product is called, too.
    assert list(ask("search/part?q=joist hanger 2x8")) == ["LUS28"]
    assert list(ask("search/part?q=LUS&limit=1")) == ["LUS26"]
    # Within the category it is asked in.
    assert list(ask("search/part?q=S", "fasteners")) == ["SDWS22600DB"]
    # strongtie.com is asked nothing: only the tree, once.
    assert [url for url in site.requested if url != INDEX_URL] == []


def test_naming_a_product_asks_the_site_for_its_files(ask, site):
    lus = ask("objects/part/LUS26")
    assert lus["type"] == "ifc" and lus["sku"] == "LUS26"
    assert lus["desc"].startswith("Simpson Strong-Tie LUS26 - LUS Galvanized Face-Mount Joist Hanger for 2x6:")
    asked = [urllib.parse.urlsplit(url).path for url in site.requested if url != INDEX_URL]
    assert asked == ["/occ/v2/sstpim/aggregatedSearch"]
    assert ask("objects/part/LUS26;format=stl")["scale"] == 25.4
    assert ask("objects/part/lus26")["sku"] == "LUS26"


def test_naming_a_product_the_index_does_not_have(ask, site):
    site.drawings.append(drawing("SDWS22800DB", "IFC"))
    PRODUCTS["SDWS22800DB"] = dict(PRODUCTS["SDWS22600DB"], code="SDWS22800DB", descriptionShorts="8 in.")
    try:
        screw = ask("objects/part/SDWS22800DB")
    finally:
        del PRODUCTS["SDWS22800DB"]
    assert screw["desc"].startswith("Simpson Strong-Tie SDWS22800DB - 8 in.:")


def test_no_such_product(ask):
    assert ask("objects/part/NOSUCH") is None
    assert "has no 3D model of 'NOSUCH'" in pm.refusal()["message"]


def test_a_part_s_file(ask):
    lus = ask("objects/part/LUS26")
    content = base64.b64decode(ask("files/" + lus["path"]))
    assert content.startswith(b"ISO-10303-21;") and b"C_LUS26_3D_CAD_MULT_Prod.ifc" in content


def test_the_plugin_says_who_it_is(ask, site, sap):
    ask("objects/part/LUS26")
    assert site.user_agents == {
        "Mozilla/5.0 (compatible; PartCAD-strongtie-us/%d; +https://github.com/partcad/svc-commerce-sap)"
        % sap["CACHE_VERSION"]
    }


def test_without_an_index_the_catalogue_is_flat(index, parameters, site, sap_commerce):
    del site.files[INDEX_URL]
    ask = asker(sap_commerce, parameters)
    assert ask("deps") == [] and ask("objects/part") == {}
    assert ask("objects/part/LUS26")["sku"] == "LUS26"
    # A search asks the site's model search.
    assert list(ask("search/part?q=LUS2")) == [
        "LUS26;file=C_LUS26_3D_CAD_MULT_Prod.ifc",
        "LUS28;file=C_LUS28_3D_CAD_MULT_Prod.ifc",
    ]


def test_an_index_of_another_format(index, parameters, site, sap_commerce):
    site.files[INDEX_URL] = json.dumps({"format": 99}).encode("utf-8")
    ask = asker(sap_commerce, parameters)
    assert ask("deps") is None
    assert "not an index of format 1" in pm.refusal()["message"]


# --- the tree that is kept in the package -------------------------------------------


def test_the_tree_kept_in_the_package_is_whole():
    index = json.loads((PACKAGE / "catalogs" / "us.json").read_text(encoding="utf-8"))
    assert index["format"] == 1 and index["api"] == API
    packages, parts = index["packages"], index["parts"]
    listed = [code for entry in packages.values() for code in entry["parts"]]
    # Each product once.
    assert len(listed) == len(set(listed)) == len(parts)
    assert set(listed) == set(parts)
    for path, entry in packages.items():
        for child in entry["children"]:
            assert (path + "/" + child if path else child) in packages
        assert entry["parts"] or entry["children"], path
    assert all(part["files"] for part in parts.values())


def test_the_declaration_names_the_tree_this_checkout_keeps(parameters):
    """A tree written again and committed is named by its commit, or PartCAD goes on serving the one before."""
    commit = parameters["index"].split("/")[5]
    try:
        named = subprocess.run(
            ["git", "show", "%s:catalogs/us.json" % commit], cwd=PACKAGE, capture_output=True, check=True
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("this checkout does not have commit %s" % commit)
    assert named == (PACKAGE / "catalogs" / "us.json").read_bytes(), "point 'index' at the commit of the new tree"


# --- strongtie.com itself ------------------------------------------------------------

live = pytest.mark.skipif(not os.environ.get("STRONGTIE_LIVE"), reason="asks strongtie.com: set STRONGTIE_LIVE=1")


@live
def test_live_a_product_of_the_index_and_its_ifc_model(monkeypatch, tmp_path, parameters, sap, sap_commerce):
    monkeypatch.setenv("PARTCAD_STRONGTIE-US_CACHE", str(tmp_path / "cache"))
    # strongtie.com itself, with the tree this checkout keeps rather than the
    # one published on main.
    real = pm.Http.request
    tree = (PACKAGE / "catalogs" / "us.json").read_bytes()

    def request(http, url, **kwargs):
        if url == INDEX_URL:
            return pm.Response(200, {"Content-Type": "application/json"}, tree, url)
        return real(http, url, **kwargs)

    monkeypatch.setattr(pm.Http, "request", request)
    ask = asker(sap_commerce, parameters)
    lus = ask("objects/part/LUS26")
    assert lus is not None, pm.refusal()
    assert lus["type"] == "ifc" and lus["sku"] == "LUS26"
    content = base64.b64decode(ask("files/" + lus["path"]))
    assert content.startswith(b"ISO-10303-21;") and b"LUS26" in content
    # Every category of the tree is still one of strongtie.com's.
    ids, stack = set(), sap["Catalogue"]({}, sap["Settings"](parameters)).tree()
    while stack:
        node = stack.pop()
        ids.add(node["id"])
        stack.extend(node["children"])
    index = json.loads(tree)
    kept = {entry["id"] for entry in index["packages"].values() if "id" in entry}
    assert kept <= ids, sorted(kept - ids)
