# Simpson Strong-Tie for PartCAD

`//pub/svc/commerce/simpson-strong-tie`: Simpson Strong-Tie's connectors,
fasteners and anchors as PartCAD parts, from its
[BIM and CAD library](https://www.strongtie.lv/en-LV/bim-and-cad-library) at
strongtie.lv - a part per product code, built from the product's own 3D model
(IFC) - and a store that buys them online at
[Ottensten](https://ottensten.lv), in Latvia or Lithuania.

## Usage

```shell
pc list packages //pub/svc/commerce/simpson-strong-tie/products
pc list parts //pub/svc/commerce/simpson-strong-tie/products/connectors
pc search parts -P //pub/svc/commerce/simpson-strong-tie/products -k AKR135
pc info //pub/svc/commerce/simpson-strong-tie/products:AKR135G
pc ide view //pub/svc/commerce/simpson-strong-tie/products:AKR135G
pc ide view "//pub/svc/commerce/simpson-strong-tie/products:AKR135G;source=preview"
pc supply quote //pub/svc/commerce/simpson-strong-tie/products:ABR9020#10 //pub/svc/commerce/simpson-strong-tie/products:CNA4.0X40#300
pc supply order -p //pub/svc/commerce/simpson-strong-tie:ottensten <the quote's cart ID>
```

## The catalogue

`//pub/svc/commerce/simpson-strong-tie/products` is Simpson Strong-Tie's
BIM and CAD library, as https://www.strongtie.lv/en-LV/bim-and-cad-library
publishes it: a part per product code (`AKR135G`), built from the
product's own 3D model. That is an IFC file, which PartCAD reads with its
built-in `ifc` part type: the exact geometry, in millimetres, with the
property sets Simpson Strong-Tie puts on it - its reference, its product
type, its material - which `pc info` shows.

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

A product is in every line it belongs to (`AKR135G` is a connector, and
is in `clt-connection` and `timber-frame-structure` too). Any product code
can be named in any of these packages, and in `products` itself, which
lists nothing - the library is seventeen thousand files - but names every
product: `//pub/svc/commerce/simpson-strong-tie/products:AKR135G` is the
name to give a product in an assembly, or as the source of an alias. Every
one of them searches the library, `products` all of it.

A part is drawn from the product's best file, as PartCAD's `plugin_models`
toolkit chooses it for every model site: an IFC file before a mesh, and
the model as drawn before its simplified one. A part's name may say
otherwise:

```
AKR135G                      its 3D model, as drawn (IFC)
AKR135G;source=preview       its simplified 3D model, without the fastener holes
AKR135G;format=stl           its 3D model as an STL (or 'sat')
AKR135G;file=<file name>     that file of it
```

and so may the plugin's own parameters, `formats` and `source`, for every
part at once (see below). A product line lists its products in the first
of `formats` the library has, as drawn unless `source` is `preview`; a
product with no such model is not listed, and can still be named.

Every part says how it is bought: `vendor: simpson-strong-tie` and the
product code as its `sku`, and `count_per_sku` where the code is a box of
several (`SDW22600-R50E`, fifty screws). Every product line lists the store
below as its supplier, so `pc supply quote` of a product, or of an
assembly made of them, finds it with nothing more to declare - and finds
any other store that sells the product as an alias of its part too.

## The store

Simpson Strong-Tie sells only through stores: strongtie.lv has no shop and
no prices. The provider `ottensten` buys its products at
[Ottensten](https://ottensten.lv), an online store that sells Simpson
Strong-Tie in Latvia and Lithuania - its storefront for the user's country
(`ottensten.lt` in Lithuania, `ottensten.lv` anywhere else), or the one
its `shop` parameter names. Its prices are public: each storefront is a
Shopify store, which answers its collection of Simpson Strong-Tie products
as JSON, and most of its variants are sold under Simpson Strong-Tie's own
product codes.

* `avail` says whether the store can sell a product code now: whether it
  sells a variant as that code, priced and in stock. A code is found as it
  is spelled, else written without its dots (`CNA40X40` is `CNA4.0X40`),
  and a variant's SKU may carry its pack after the code
  (`CSA5.0X35-SST-250PCS`).
* A quote is the store's price, in euros, of whole packs. How many pieces
  a variant is, the store says in its SKU, in an option of the package
  quantity (`Daudzums iepakojumā: 250`), or in the product's title
  (`250 gab.`, 250 pieces); else it is as many as the product code is (one
  bracket; fifty screws of `SDW22600-R50E`). Of the variants of a code in
  stock, the one that costs least for the pieces asked for is bought:
  1,500 screws as one box of 1,500 rather than six of 250. The prices are
  before the taxes and delivery that the store's checkout works out, as
  the store itself says, and they are kept for an hour.
* The quote's cart ID is a link that fills the store's cart with all of
  it and opens its checkout: `https://ottensten.lv/cart/<variant>:<packs>,...`.
  `pc supply order` orders nothing, since the checkout takes the address
  and the payment: it answers with that link instead.

```shell
$ pc supply quote --provider ottensten //pub/svc/commerce/simpson-strong-tie/products:ABR9020#10
...
INFO:  //pub/svc/commerce/simpson-strong-tie:ottensten: https://ottensten.lv/cart/...:10: 5.30 EUR
```

## Choosing the files, and the storefront

The plugins' parameters are the user's to set, in `~/.partcad/config.yaml`,
by the plugin's name:

```yaml
parameters:
  //pub/svc/commerce/simpson-strong-tie:strongtie_repo:
    source: preview      # the simplified models, without fastener holes
  //pub/svc/commerce/simpson-strong-tie:ottensten:
    shop: ottensten.lt   # Ottensten's prices in Lithuania
```

## What the models are like

They are Simpson Strong-Tie's, as its library has them, and three things
about them are worth knowing:

* **The SDW screws' IFC files are 25.4 times too large.** They say they
  are in metres, and every coordinate in them is 25.4 times the screw's
  size in metres (`SDW22338-R50E`, 3-3/8 in. long, is 2.2 m in its IFC
  file and 86.6 mm in its STL file). The catalogue draws those files at
  1/25.4 (`scale`), and says so in each part's description. It is the one
  such case found among the files sampled, in every product line; see
  `MISSCALED` in `strongtie.py`, which is where another goes.
* **A simplified model is not always placed where its model is.**
  `AKR135G;source=preview` stands its 135 mm along Z where `AKR135G` lays
  it along Y: Simpson Strong-Tie drew the two apart. Choose one for an
  assembly and keep to it.
* **A part is built as faces, not as a solid.** Most of the IFC files
  state a product as a faceted B-rep - a closed shell of flat faces - and
  some (the SSH, SDCF and SDW screws) as a surface model. PartCAD builds
  either as the faces IfcOpenShell hands it, and says that the part is not
  a solid. They draw, render and place as any part does; what needs a
  solid - a mass, a volume - does not have one yet.

## What strongtie.lv and Ottensten are asked

The catalogue asks the JSON endpoint the library's own search page uses
(`/en-LV/bim-and-cad-library/search.json`), says who it is in its
User-Agent, and keeps what it was answered for a day. A product line is a
page of the library for every thirty products - Connectors, the largest,
is twenty-one - read once a day at most; the files are fetched when a part
is built, and PartCAD keeps them.

The store asks one storefront's Simpson Strong-Tie collection
(`/collections/simpson-strong-tie/products.json`), one request for every
250 products - sixty-three at ottensten.lv - and keeps it for an hour. It
never asks for the cart: its link is for the user to open.

## Development

`strongtie.py` is both plugins. Its tests run it the way PartCAD does,
against a library made up in the shape strongtie.lv answers in and a
storefront made up in Shopify's, and ask neither site for anything. They
need PartCAD's `plugin_models`, which they find in an installed `partcad`, in `$PARTCAD_WRAPPERS`, or in a PartCAD
checkout beside this one:

```shell
$ pip install pytest
$ python -m pytest tests
$ STRONGTIE_LIVE=1 python -m pytest tests   # and against strongtie.lv and ottensten.lv
```

## License

Apache License 2.0; see [LICENSE](LICENSE). The models and the prices are Simpson
Strong-Tie's and Ottensten's: nothing of theirs is in this repository, and the
plugins fetch them when they are asked for.
