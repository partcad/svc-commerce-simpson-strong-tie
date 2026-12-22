# Simpson Strong-Tie for PartCAD

`//pub/svc/commerce/simpson-strong-tie`: Simpson Strong-Tie's connectors,
fasteners and anchors as PartCAD parts - a part per product code, built from
the product's own 3D model (IFC) - and a store that buys them.

Simpson Strong-Tie's products differ from one side of the Atlantic to the
other, so there are two catalogues, and each is served to the users of its
countries, by the country PartCAD knows the user to be in (the `country` of
`~/.partcad/config.yaml`, `PC_COUNTRY`, or the user's address):

| Package  | Range                                                      | For users in                               | Bought at                         |
|----------|------------------------------------------------------------|--------------------------------------------|-----------------------------------|
| `europe` | the [BIM and CAD library](https://www.strongtie.lv/en-LV/bim-and-cad-library) of strongtie.lv | the European Union and the United Kingdom | [Ottensten](https://ottensten.lv) |
| `us`     | the 3D models of [strongtie.com](https://www.strongtie.com) | the United States                          | Home Depot, Lowe's                |

To anybody else a catalogue lists, finds and names nothing, and says why.

## Usage

```shell
pc list packages //pub/svc/commerce/simpson-strong-tie/europe
pc list parts //pub/svc/commerce/simpson-strong-tie/europe/connectors
pc search parts -P //pub/svc/commerce/simpson-strong-tie/europe -k AKR135
pc info //pub/svc/commerce/simpson-strong-tie/europe:AKR135G
pc ide view "//pub/svc/commerce/simpson-strong-tie/europe:AKR135G;source=preview"
pc supply quote //pub/svc/commerce/simpson-strong-tie/europe:ABR9020#10 //pub/svc/commerce/simpson-strong-tie/europe:CNA4.0X40#300
pc supply order -p //pub/svc/commerce/simpson-strong-tie:ottensten <the quote's cart ID>

pc list packages //pub/svc/commerce/simpson-strong-tie/us
pc list parts //pub/svc/commerce/simpson-strong-tie/us/connectors/wood-construction-connectors/holdowns-and-tension-ties/tension-ties
pc search parts -P //pub/svc/commerce/simpson-strong-tie/us -k "joist hanger 2x6"
pc info //pub/svc/commerce/simpson-strong-tie/us:LUS26
```

## The European range

`europe` is Simpson Strong-Tie's BIM and CAD library, as
https://www.strongtie.lv/en-LV/bim-and-cad-library publishes it: a part per
product code (`AKR135G`), built from the product's own 3D model. That is an
IFC file, which PartCAD reads with its built-in `ifc` part type: the exact
geometry, in millimetres, with the property sets Simpson Strong-Tie puts on
it - its reference, its product type, its material - which `pc info` shows.

Its child packages are the product lines strongtie.lv lists, each listing
the products of the line that have a 3D model:

| Package                       | Product line                | The library's code |
|-------------------------------|-----------------------------|--------------------|
| `anchors-fixings`             | Anchors & fixings           | G30_SST            |
| `clt-connection`              | CLT connection              | A10_LV_SST         |
| `connectors`                  | Connectors                  | G10_SST            |
| `connectors-for-roof-trusses` | Connectors for roof trusses | A30_LV_SST         |
| `fasteners`                   | Fasteners                   | G20_SST            |
| `outdoor-architecture`        | Outdoor architecture        | A40_LV_SST         |
| `timber-frame-structure`      | Timber frame structure      | A20_LV_SST         |

A product is in every line it belongs to (`AKR135G` is a connector, and is
in `clt-connection` and `timber-frame-structure` too). Any product code can
be named in any of these packages, and in `europe` itself, which lists
nothing - the library is seventeen thousand files - but names every
product: `//pub/svc/commerce/simpson-strong-tie/europe:AKR135G` is the name
to give a product in an assembly, or as the source of an alias. Every one of
them searches the library, `europe` all of it.

A part is drawn from the product's best file, as PartCAD's `plugin_models`
toolkit chooses it for every model site: an IFC file before a mesh, and the
model as drawn before its simplified one. A part's name may say otherwise:

```
AKR135G                      its 3D model, as drawn (IFC)
AKR135G;source=preview       its simplified 3D model, without the fastener holes
AKR135G;format=stl           its 3D model as an STL (or 'sat')
AKR135G;file=<file name>     that file of it
```

and so may the plugin's own parameters, `formats` and `source`, for every
part at once (see below). A product line lists its products in the first of
`formats` the library has, as drawn unless `source` is `preview`; a product
with no such model is not listed, and can still be named.

Every part says how it is bought: `vendor: simpson-strong-tie` and the
product code as its `sku`, and `count_per_sku` where the code is a box of
several (`SDW22600-R50E`, fifty screws). Every product line lists the store
below as its supplier, so `pc supply quote` of a product, or of an assembly
made of them, finds it with nothing more to declare - and finds any other
store that sells the product as an alias of its part too.

## The American range

`us` is strongtie.com's 3D models: a part per product code that has one
(`LUS26`, `HDU2-SDS2.5`, `SDWS22600DB`), built from its IFC file, and bought
by that code. strongtie.com is built on SAP Commerce, and its pages ask
SAP Commerce's API, OCC, for everything they show; so does this catalogue,
through [`//pub/svc/commerce/sap`](https://github.com/partcad/svc-commerce-sap)'s
`sap_commerce` - a catalogue of any site built on SAP Commerce, with every
site-specific thing a parameter - which `strongtie_us` enriches with
strongtie.com's API and the shape of its drawing finder.

Its child packages are strongtie.com's own categories - `connectors`,
`anchoring-systems`, `fastening-systems`, `lateral-systems`,
`structural-steel`, and the categories below them, down to
`connectors/wood-construction-connectors/solid-sawn-lumber-connectors/face-mount-hangers-for-solid-sawn-lumber`
- with **each product in one of them only**: the category strongtie.com
files the product under, which is where its page is. The tree is kept in
this package, as `catalogs/us.json`: 161 categories and 3,620 product codes,
each with its model's files and what it is called. The plugin runs in
//pub/svc/commerce/sap, where a file of this package is not there to read, so
`strongtie_us` names the tree by the URL GitHub serves it at - at the commit
that holds it, so that a new tree is a new declaration, which is what has
PartCAD answer the catalogue afresh rather than from what it kept - and the
plugin fetches it and keeps it for a day. Listing a category, and searching
(by code, or by the words of what a product is called), therefore asks
strongtie.com for nothing; naming a product asks its drawing finder for the
product's files, so that they are always strongtie.com's own. A product
whose page is under no category, or which strongtie.com sells under a name
with no model number in it (Wedge-All, Strong-Bolt 2, Yield-Link), is in
`other`.

A part is drawn from its IFC file, which strongtie.com writes in feet,
inches or millimetres and says which, or, where there is none, from its STL
file, which is in inches - an STL file cannot say so, and the part is drawn
at 25.4 times its numbers (`scale`). Its SAT files are left out: they say in
their header that they are in inches, which PartCAD has not been seen to
take into account. `LUS26;format=stl` names the STL file of a product that
has both.

The American range is sold at Home Depot and Lowe's, whose packages serve
their Simpson Strong-Tie products, in their own categories, as aliases of
these parts; every category lists them as its suppliers.

## The store

Simpson Strong-Tie sells only through stores: strongtie.lv has no shop and
no prices. The provider `ottensten` buys the European range at
[Ottensten](https://ottensten.lv), an online store that sells Simpson
Strong-Tie in Latvia and Lithuania - its storefront for the user's country
(`ottensten.lt` in Lithuania, `ottensten.lv` anywhere else), or the one its
`shop` parameter names. Its prices are public: each storefront is a Shopify
store, which answers its collection of Simpson Strong-Tie products as JSON,
and most of its variants are sold under Simpson Strong-Tie's own product
codes.

* `avail` says whether the store can sell a product code now: whether it
  sells a variant as that code, priced and in stock. A code is found as it
  is spelled, else written without its dots (`CNA40X40` is `CNA4.0X40`),
  and a variant's SKU may carry its pack after the code
  (`CSA5.0X35-SST-250PCS`).
* A quote is the store's price, in euros, of whole packs. How many pieces a
  variant is, the store says in its SKU, in an option of the package
  quantity (`Daudzums iepakojumā: 250`), or in the product's title
  (`250 gab.`, 250 pieces); else it is as many as the product code is (one
  bracket; fifty screws of `SDW22600-R50E`). Of the variants of a code in
  stock, the one that costs least for the pieces asked for is bought: 1,500
  screws as one box of 1,500 rather than six of 250. The prices are before
  the taxes and delivery that the store's checkout works out, as the store
  itself says, and they are kept for an hour.
* The quote's cart ID is a link that fills the store's cart with all of it
  and opens its checkout: `https://ottensten.lv/cart/<variant>:<packs>,...`.
  `pc supply order` orders nothing, since the checkout takes the address
  and the payment: it answers with that link instead.

```shell
$ pc supply quote --provider ottensten //pub/svc/commerce/simpson-strong-tie/europe:ABR9020#10
...
INFO:  //pub/svc/commerce/simpson-strong-tie:ottensten: https://ottensten.lv/cart/...:10: 5.30 EUR
```

## Choosing the files, and the storefront

The plugins' parameters are the user's to set, in `~/.partcad/config.yaml`,
by the plugin's name:

```yaml
parameters:
  //pub/svc/commerce/simpson-strong-tie:strongtie_europe:
    source: preview      # the European range's simplified models, without fastener holes
  //pub/svc/commerce/simpson-strong-tie:strongtie_us:
    formats: stl         # the American range's meshes
  //pub/svc/commerce/simpson-strong-tie:ottensten:
    shop: ottensten.lt   # Ottensten's prices in Lithuania
```

## What the models are like

They are Simpson Strong-Tie's, as its sites have them, and four things
about them are worth knowing:

* **Some are not a part, and are left out; some are assemblies.** A model
  whose faces close around no solid is not what PartCAD takes as a part, so
  the product is in no listing and no search, and naming it is refused with
  the reason. A model of several bodies - a hanger and the bolts through it -
  is an **assembly** where each body is one solid: its file read as an `ifc`
  assembly with `bodies: parts` (or a `step` one, which needs no saying), a part per body, bought as one
  product by its code; it is listed, found and named as an assembly. Which,
  and why, is `models.json` for the European range and the `refused` and
  `assemblies` objects of `catalogs/us.json` for the American one, each entry
  with the day it was found and the part that was built. They are found by
  building the products with PartCAD, by //pub/svc/commerce/sap's
  `tools/check_parts.py`, never guessed; a product in either list is not
  served as a part, so to check one again take it out of its list first.
  Reading a model's bodies as parts needs a PartCAD that knows an `ifc`
  assembly's `bodies` and makes a STEP product of several solids a part per
  solid (partcad/partcad#1070).
* **Fifty-eight of the European library's IFC files are 25.4 times too
  large.** They are the files Trimble's `TrimBimToIFC` wrote on 2024-06-14
  (the SDW, SWD, CSA, TTF, TTFA, TTUFS, DSIX, DSPIX and SSF screws), and one
  it wrote on 2025-02-26: each says it is in metres, and writes every coordinate as the size
  in metres times 25.4 (`SDW22338-R50E`, 3-3/8 in. long, is 2.2 m in its
  IFC file and 86.6 mm in its STL file). Nothing in them says so - the
  files the same program wrote in 2025, which are right, carry the same
  units word for word - so they were found by measuring every IFC file it
  wrote against the product's STL file, and are listed in `MISSCALED` in
  `strongtie.py`. The catalogue draws them at 1/25.4 (`scale`), says so in
  each part's description, and warns of a file of that export it does not
  list.
* **A simplified model is not always placed where its model is.**
  `AKR135G;source=preview` stands its 135 mm along Z where `AKR135G` lays
  it along Y: Simpson Strong-Tie drew the two apart. Choose one for an
  assembly and keep to it.
* **Most models state a product as faces.** An IFC file states it as a
  faceted B-rep - flat faces that close around it - or as a surface model.
  PartCAD after 0.10.98 sews faces that close into a solid, as
  `partcad-ldraw` does with a brick, and splits faces laid over each other
  (HTT4, LUS26) into the solid they enclose; so `pc info` has a volume, and
  a mass with a material. An older PartCAD builds the faces as they come,
  which draw, render and place as any part does.

## What the sites are asked

The European range asks the JSON endpoint the library's own search page
uses (`/en-LV/bim-and-cad-library/search.json`), says who it is in its
User-Agent, and keeps what it was answered for a day. A product line is a
page of the library for every thirty products - Connectors, the largest, is
twenty-one - read once a day at most; the files are fetched when a part is
built, and PartCAD keeps them.

The American range asks strongtie.com's OCC API nothing to list or search,
and its drawing finder once a day for a product that is named; the files
come from strongtie.com's asset library (`ssttoolbox.widen.net`) when a
part is built.

The store asks one storefront's Simpson Strong-Tie collection
(`/collections/simpson-strong-tie/products.json`), one request for every
250 products - sixty-three at ottensten.lv - and keeps it for an hour. It
never asks for the cart: its link is for the user to open.

## Development

`strongtie.py` is the European range and the store; the American range is
`strongtie_us`, an enrich of //pub/svc/commerce/sap's `sap_commerce.py`, and
its tree is `catalogs/us.json`. The tests run the scripts the way PartCAD
does, against a library made up in the shape strongtie.lv answers in, a site
made up in the shape strongtie.com's OCC API answers in and a storefront made
up in Shopify's, and ask none of them for anything. They need PartCAD's
`plugin_models`, which they find in an installed `partcad`, in
`$PARTCAD_WRAPPERS`, or in a PartCAD checkout beside this one; and the
American range's need `sap_commerce.py`, which they find at `$SAP_COMMERCE` or
in a checkout of `svc-commerce-sap` beside this one:

```shell
$ pip install pytest pyyaml
$ python -m pytest tests
$ STRONGTIE_LIVE=1 python -m pytest tests   # and against strongtie.lv, strongtie.com and ottensten.lv
```

The American range's tree is written again, when strongtie.com's range
changes, by the plugin itself, from strongtie.com's category tree and every 3D
model its drawing finder has - a few thousand requests, once:

```shell
$ python3 ../svc-commerce-sap/sap_commerce.py index partcad.yaml strongtie_us catalogs/us.json
```

Commit what it writes, push it, and then point `index` in `partcad.yaml` at
that commit (a test holds the two together).

## License

Apache License 2.0; see [LICENSE](LICENSE). The models and the prices are Simpson
Strong-Tie's and Ottensten's: nothing of theirs is in this repository but the
names of strongtie.com's products and their files, in `catalogs/us.json`, and
the plugins fetch the rest when they are asked for.
