"""The price or the stock a shop states about a product in its own page, as machine data.

Three places are asked, and the first that states the field answers: JSON-LD (schema.org
``Product`` / ``ProductGroup``), the same words as microdata, and the shop's price meta tags. No script
runs: a JSON-LD block is text, parsed as JSON.

The page is somebody else's text and may be cut at the size limit, so only what is COMPLETE in it is
used: a closed JSON-LD block, a closed microdata product, a whole tag. What leaves this module is one
number or one :class:`~agent_runtime.lens.sources.transport.ReadReason`, never a word of the page.

Nothing is chosen for the person: offers that disagree are ``ambiguous_product``, a price without the
expected currency is ``currency_mismatch``, and a price that can be read two ways is ``not_a_number``.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from html.parser import HTMLParser
from typing import Any, Iterator

from ..feed import PageField
from .http_json import number_of
from .transport import ReadReason

__layer__ = "lanes"

Answer = tuple[float | None, ReadReason]

_PRODUCT_TYPES = frozenset({"product", "productgroup", "individualproduct"})
_IDENTIFIERS = ("sku", "mpn", "gtin", "gtin8", "gtin12", "gtin13", "gtin14", "productID", "productGroupID")
#: What a page says of availability, as a shop's own link or word: 1 for in stock, 0 for not.
_IN_STOCK = {
    **dict.fromkeys(("instock", "limitedavailability", "onlineonly", "instoreonly"), 1.0),
    **dict.fromkeys(("outofstock", "oos", "soldout", "discontinued", "backorder", "preorder", "presale", "reserved",
                     "madetoorder", "availablefororder", "pending"), 0.0),
}
#: ``19.99``, ``19,99``, ``1299``, ``19.9900``; ``1,299.00`` and ``1.299,00``. ``1.299`` reads two ways: refused.
_PLAIN_PRICE = re.compile(r"[0-9]{1,12}(?:[.,][0-9]{1,2}|\.[0-9]{4,6})?")
_GROUPED_PRICE = re.compile(r"[0-9]{1,3}(?:(?:,[0-9]{3})+\.[0-9]{2}|(?:\.[0-9]{3})+,[0-9]{2})")

_VOID_TAGS = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track",
                        "wbr"})


class _Page(HTMLParser):
    """Collects the page's closed JSON-LD blocks, closed top microdata items and meta tags."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[str] = []
        self.items: list[dict[str, Any]] = []
        self.meta: dict[str, str] = {}
        self._block: list[str] | None = None
        #: The open elements: tag, the microdata item it holds, and whether it is a property's text.
        self._open: list[tuple[str, dict[str, Any] | None, bool]] = []
        self._tags: Counter[str] = Counter()
        self._holders: list[tuple[dict[str, Any], bool]] = []
        self._texts: list[tuple[list[str], list[str]]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {name: value or "" for name, value in reversed(attrs)}  # the first of two equal names counts
        if tag == "script":
            if a.get("type", "").partition(";")[0].strip().lower() == "application/ld+json":
                self._block = []
            return
        if tag == "meta" and (a.get("property") or a.get("name")):
            self.meta.setdefault((a.get("property") or a["name"]).strip().lower(), a.get("content", ""))
        names = a.get("itemprop", "").split()
        item: dict[str, Any] | None = None
        text = False
        if "itemscope" in a and tag not in _VOID_TAGS:
            item = {"@type": a.get("itemtype", "").split()}
            self._state(names, item)
            self._holders.append((item, not names))
        elif names:
            value = a.get("content", a.get("value", a.get("href") if tag in ("a", "link") else None))
            if value is not None:
                self._state(names, value)
            elif tag not in _VOID_TAGS:
                text = True
                self._texts.append((names, []))
        if tag not in _VOID_TAGS:
            self._open.append((tag, item, text))
            self._tags[tag] += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            if self._block is not None:
                self.blocks.append("".join(self._block))
            self._block = None
            return
        while self._tags[tag]:
            closed, item, text = self._open.pop()
            self._tags[closed] -= 1
            if text:
                names, parts = self._texts.pop()
                self._state(names, "".join(parts))
            if item is not None and self._holders.pop()[1]:
                self.items.append(item)
            if closed == tag:
                break

    def handle_data(self, data: str) -> None:
        if self._block is not None:
            self._block.append(data)
        elif self._texts:
            self._texts[-1][1].append(data)

    def _state(self, names: list[str], value: Any) -> None:
        if self._holders:
            for name in names:
                self._holders[-1][0].setdefault(name, []).append(value)


def product_answer(page: str, *, field: PageField, item: str | None, currency: str | None) -> Answer:
    """``field`` of the page's product, or of the offer whose article number is ``item``."""

    parsed = _Page()
    parsed.feed(page)  # never close(): what is still open at the end is not complete
    product_seen = False
    for roots in (_json_blocks(parsed.blocks), parsed.items, [_meta_product(parsed.meta)]):
        products, by_id = _products(roots)
        product_seen = product_seen or bool(products)
        offers = [offer for product in products for names, offer in _offers(product, by_id)
                  if item is None or item.strip().casefold() in names]
        value, reason = _price(offers, currency) if field is PageField.PRICE else _stock(offers)
        if reason is not ReadReason.SELECTOR_MISSING:
            return value, reason
    return None, ReadReason.SELECTOR_MISSING if product_seen else ReadReason.NO_PRODUCT_DATA


def _json_blocks(blocks: list[str]) -> list[Any]:
    out = []
    for block in blocks:
        try:
            out.append(json.loads(block, strict=False))
        except (ValueError, RecursionError):
            continue  # one broken block does not silence the page's others
    return out


def _meta_product(meta: dict[str, str]) -> dict[str, Any] | None:
    def stated(name: str) -> str | None:
        return meta.get(f"product:{name}") or meta.get(f"og:{name}")

    offer = {"price": stated("price:amount"), "priceCurrency": stated("price:currency"),
             "availability": stated("availability")}
    if not any(offer.values()):
        return None
    return {"@type": "Product", "sku": meta.get("product:retailer_item_id"), "offers": offer}


# --- reading the schema.org words ---------------------------------------------------


def _all(node: dict[str, Any], key: str) -> list[Any]:
    value = node.get(key)
    return [one for one in (value if isinstance(value, list) else [value]) if one is not None and one != ""]


def _word(value: Any) -> str:
    """A schema.org name without its address: ``http://schema.org/InStock`` and ``in stock`` are ``instock``."""

    return re.sub(r"[^a-z]", "", str(value).strip().rpartition("/")[2].lower()) if isinstance(value, str) else ""


def _products(roots: list[Any]) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """The products the page is about, and the nodes that others may name by ``@id``. Lists of
    related products are not looked into: they are not what the page sells."""

    products, by_id, seen, waiting = [], {}, set(), list(reversed(roots))
    while waiting:
        node = waiting.pop()
        if isinstance(node, list):
            waiting.extend(reversed(node))
        elif isinstance(node, dict) and id(node) not in seen:
            seen.add(id(node))
            if isinstance(node.get("@id"), str) and len(node) > 1:
                by_id[node["@id"]] = node
            if any(_word(kind) in _PRODUCT_TYPES for kind in _all(node, "@type")):
                products.append(node)
            waiting.extend((node.get("mainEntity"), node.get("@graph")))
    return products, by_id


def _offers(product: dict[str, Any], by_id: dict[str, dict[str, Any]]) -> Iterator[tuple[set[str], dict[str, Any]]]:
    """Each offer of the product and of its variants, with the article numbers it goes by."""

    def nodes(owner: dict[str, Any], key: str) -> list[dict[str, Any]]:
        found = [by_id.get(n["@id"], n) if isinstance(n, dict) and isinstance(n.get("@id"), str) else n
                 for n in _all(owner, key)]
        return [n for n in found if isinstance(n, dict)]

    def names(owner: dict[str, Any]) -> set[str]:
        return {str(value).strip().casefold() for key in _IDENTIFIERS for value in _all(owner, key)
                if isinstance(value, (str, int))}

    for owner in (product, *nodes(product, "hasVariant")):
        for offer in nodes(owner, "offers"):
            for one in nodes(offer, "offers") or [offer]:  # an AggregateOffer that lists its offers
                yield names(product) | names(owner) | names(one), one


def _stated_prices(offer: dict[str, Any]) -> Iterator[tuple[Any, str]]:
    """The offer's prices, each with its currency. A crossed-out, members' or per-unit price is not
    the price, and a lone "from" price is not one either."""

    def currency(node: dict[str, Any]) -> str:
        codes = _all(node, "priceCurrency") or _all(offer, "priceCurrency")
        return str(codes[0]).strip().upper() if codes else ""

    prices = [(price, currency(offer)) for price in _all(offer, "price")]
    if not prices:
        prices = [(price, currency(spec)) for spec in _all(offer, "priceSpecification") if isinstance(spec, dict)
                  and not any(spec.get(key) for key in ("priceType", "validForMemberTier", "referenceQuantity"))
                  for price in _all(spec, "price")]
    if not prices and _all(offer, "lowPrice") and _all(offer, "highPrice"):
        prices = [(price, currency(offer)) for key in ("lowPrice", "highPrice") for price in _all(offer, key)]
    yield from prices


def _one_value(values: set[float | None]) -> Answer:
    if len(values) > 1:
        return None, ReadReason.AMBIGUOUS_PRODUCT
    [value] = values
    return (None, ReadReason.NOT_A_NUMBER) if value is None else (value, ReadReason.OK)


def _price(offers: list[dict[str, Any]], expected: str | None) -> Answer:
    stated = [price for offer in offers for price in _stated_prices(offer)]
    if not stated:
        return None, ReadReason.SELECTOR_MISSING
    ours = {_price_number(price) for price, currency in stated if currency == expected}
    if not ours:
        return None, ReadReason.CURRENCY_MISMATCH
    if ours == {0.0}:  # what shops write when there is no price
        return None, ReadReason.IMPLAUSIBLE
    return _one_value(ours)


def _price_number(value: Any) -> float | None:
    if isinstance(value, str):
        text = value.strip()
        if _GROUPED_PRICE.fullmatch(text):
            whole, cents = text[:-3], text[-2:]
            return float(f"{re.sub(r'[.,]', '', whole)}.{cents}")
        return float(text.replace(",", ".")) if _PLAIN_PRICE.fullmatch(text) else None
    number = number_of(value)
    return None if number is None or number < 0 else number


def _stock(offers: list[dict[str, Any]]) -> Answer:
    stated = [_all(offer, "availability") for offer in offers]
    if not any(stated):
        return None, ReadReason.SELECTOR_MISSING
    # An offer that does not say counts as unknown, so it never hides behind one that does.
    return _one_value({_IN_STOCK.get(_word(word)) for words in stated for word in words or [None]})
