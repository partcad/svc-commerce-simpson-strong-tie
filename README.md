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
through `sap_commerce.py` (below), which `strongtie_us` enriches with
strongtie.com's API and the shape of its drawing finder.

Its child packages are strongtie.com's own categories - `connectors`,
`anchoring-systems`, `fastening-systems`, `lateral-systems`,
`structural-steel`, and the categories below them, down to
`connectors/wood-construction-connectors/solid-sawn-lumber-connectors/face-mount-hangers-for-solid-sawn-lumber`
- with **each product in one of them only**: the category strongtie.com
files the product under, which is where its page is. The tree is kept in
the package, in `us.json`: 161 categories and 3,620 product codes, each with
its model's files and what it is called. Listing a category, and searching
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

The American range is sold at Home Depot and Lowe's, whose packages sell
Simpson Strong-Tie's products as aliases of these parts; every category
lists them as its suppliers.

## sap_commerce.py: a catalogue served by SAP Commerce

SAP Commerce (Hybris) is what many manufacturers' shops and catalogues are
built on, and its storefronts are all built from one REST API, OCC:
`https://<host>/occ/v2/<base site>/products/<code>`,
`products/search?query=<text>:relevance:<facet>:<value>` and
`catalogs/<catalog>/<version>`, the category tree. What OCC has no standard
for is the CAD file of a product, which each site serves from a search of
its own. So `sap_commerce.py` takes what differs from one site to the next
as parameters, and is declared once, as `sap_commerce`, with no site, to be
enriched (`type: enrich`) by each catalogue that is served this way. A value
in a `with:` cannot hold `,`, `;` or `=`, which spell a part's parameters in
its name, so a list is separated by blanks and a pair by a colon:

| Parameter       | What it is                                                                  | strongtie.com                                        |
|-----------------|-----------------------------------------------------------------------------|------------------------------------------------------|
| `api`           | the OCC API of the base site                                                | `https://api-ordering.strongtie.com/occ/v2/sstpim`  |
| `name`, `title` | the catalogue's short name (cache, User-Agent) and whose it is              | `strongtie-us`, `Simpson Strong-Tie`                 |
| `storefront`    | the site whose pages the products are on                                    | `https://www.strongtie.com`                          |
| `vendor`        | the vendor a part is bought from by its code                                | `simpson-strong-tie`                                 |
| `packPattern`   | how many come in one of a code                                              | `-R(\d+)E?$` (`SSTB16-R50`: fifty)                   |
| `countries`     | the users' countries it is for, separated by spaces                         | `US`                                                 |
| `suppliers`     | the providers its products are quoted at, separated by spaces               | Home Depot's and Lowe's                              |
| `catalog`       | the catalog the category tree is read from                                  | `sstb2bProductCatalog/Online`                        |
| `index`         | the file in the package that keeps the tree                                 | `us.json`                                            |
| `modelSearch`   | the URL of the site's search of its 3D models                               | `{api}/aggregatedSearch`                             |
| `modelQuery`    | what it is asked, `name:value` pairs with `{query}` and `{page}`            | `v:{query} format:json page:{page} tab:drawing type:drawing` |
| `modelResults`, `modelPages`, `modelPageSize` | where its answer's results and page count are, and how many to a page | `brResults.drawing.searchPageData.results`, ... |
| `modelName`, `modelCode` | the field naming a result, and how a product code is read from it  | `drawingName`, `^(.+?) Multi View \(3d\)$`           |
| `modelUrl`      | the field that is the file's URL                                            | `url`                                                |
| `modelFormat`, `modelFormats` | the facet that is a file's format, and its values             | `fileType`, `ifc:IFC stl:STL`                        |
| `modelFilter`   | facets that narrow the search to 3D models                                  | `drawingDimension:3D`                                |
| `modelScale`    | what a format's files are scaled by                                         | `stl:25.4`                                           |

A part is a product code that has a 3D model, as above. Without an `index`
the catalogue is flat: it lists nothing, and names and finds any product
code the model search knows. With one it is the tree: the index is written
by the script itself,

```shell
python3 sap_commerce.py index partcad.yaml strongtie_us
```

from the site's category tree and every 3D model its search has, placing
each product code in the category of its product's page - asked of
`products/<code>`, else found by the site's product search as the product
whose name has a model number that begins the code (`HDU` for
`HDU2-SDS2.5`). For strongtie.com that is a few thousand requests, made
once; run it again when the site's range changes, and read the diff.

It depends on nothing but PartCAD's `plugin_models`, so that it can move to
a package of its own when a second catalogue enriches it. Of the
manufacturers' sites looked at, strongtie.com is the one whose OCC answers
everything a catalogue needs without a login: SICK's (`www.sick.com/occ/v2`)
answers a product by its code but not a search, and SCHUNK's and WAGO's are
SAP Commerce with OCC closed to the public.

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
  //pub/svc/commerce/simpson-strong-tie:strongtie_repo:
    source: preview      # the European range's simplified models, without fastener holes
  //pub/svc/commerce/simpson-strong-tie:strongtie_us:
    formats: stl         # the American range's meshes
  //pub/svc/commerce/simpson-strong-tie:ottensten:
    shop: ottensten.lt   # Ottensten's prices in Lithuania
```

## What the models are like

They are Simpson Strong-Tie's, as its sites have them, and three things
about them are worth knowing:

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

`strongtie.py` is the European range and the store; `sap_commerce.py` is the
SAP Commerce catalogue, and `us.json` the American range's tree. The tests
run the scripts the way PartCAD does, against sites made up in the shape
strongtie.lv, strongtie.com and Shopify answer in, and ask none of them for
anything. They need PartCAD's `plugin_models`, which they find in an
installed `partcad`, in `$PARTCAD_WRAPPERS`, or in a PartCAD checkout beside
this one:

```shell
$ pip install pytest pyyaml
$ python -m pytest tests
$ STRONGTIE_LIVE=1 python -m pytest tests   # and against strongtie.lv and ottensten.lv
```

## License

Apache License 2.0; see [LICENSE](LICENSE). The models and the prices are Simpson
Strong-Tie's and Ottensten's: nothing of theirs is in this repository but the
names of strongtie.com's products and their files, in `us.json`, and the plugins
fetch the rest when they are asked for.
