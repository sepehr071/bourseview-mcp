"""Read the public market map and join quote rows by ID."""

import math
from typing import Annotated, Literal

from pydantic import Field

from .http import SITE, ApiError, fetch
from .registry import tool

URL = SITE + "/public/v1/tickers"
Term = Annotated[str, Field(max_length=80)]
Limit = Annotated[int, Field(ge=1, le=30)]


def norm(s):
    return "".join(s.replace("ي", "ی").replace("ك", "ک").replace("\u200c", "").split()).casefold()


def catalog(data):
    sectors, industries, tickers = data["sectors"], data["industries"], data["tickers"]
    if len(industries) % 2 or len(tickers) % 4 or not tickers:
        raise ApiError("Incomplete BourseView symbol catalog.")
    records = {}
    for i in range(0, len(tickers), 4):
        symbol, key, sector, industry = tickers[i : i + 4]
        if (
            key in records
            or not 0 <= sector < len(sectors)
            or industry != int(industry)
            or not 0 <= industry < len(industries) // 2
            or industries[2 * int(industry) + 1] != sector
        ):
            raise ApiError("Unexpected BourseView industry mapping.")
        records[key] = {"symbol": symbol, "sector": sectors[sector], "industry": industries[2 * int(industry)]}
    return records


def quotes(data):
    if not isinstance(data, str) or not data.strip():
        raise ApiError("Quotes are unavailable.")
    cells = data.split(",")
    # The last record may lack the final delimiter for a missing percentage.
    if len(cells) % 4 == 3:
        cells.append("")
    if len(cells) % 4:
        raise ApiError("Incomplete BourseView quote row.")
    values = {}
    try:
        for i in range(0, len(cells), 4):
            key, price, value, change = cells[i : i + 4]
            if not key.isdecimal() or any(field and not field.isdecimal() for field in (price, value)):
                raise ValueError
            key = int(key)
            if key in values or (change and not math.isfinite(float(change))):
                raise ValueError
            values[key] = {
                "last_toman": int(price) / 10 if price else None,
                "traded_toman": int(value) / 10 if value else None,
                "change_pct": float(change) if change else None,
            }
    except (ValueError, OverflowError) as e:
        raise ApiError("Unexpected BourseView quote format.") from e
    return values


async def market():
    listings = catalog(await fetch(URL))
    current = quotes(await fetch(URL + "/quotes"))
    return [{**row, **current.get(key, {})} for key, row in listings.items()]


@tool("Find Iranian tickers and industries")
async def bv_search(
    query: Annotated[
        str, Field(min_length=1, max_length=80, description="Part of a symbol, industry or sector, e.g. بانک.")
    ],
    limit: Limit = 10,
    offset: Annotated[int, Field(ge=0, le=10000)] = 0,
):
    """Search the BourseView catalog, ranking exact ticker matches first."""
    key = norm(query)
    if not key:
        raise ApiError("Enter a symbol or industry name.")
    items = [x for x in catalog(await fetch(URL)).values() if any(key in norm(v) for v in x.values())]
    items.sort(key=lambda x: norm(x["symbol"]) != key)
    return {"total": len(items), "items": items[offset : offset + limit]}


@tool("Compare last prices and daily changes")
async def bv_compare(
    symbols: Annotated[
        list[Term], Field(min_length=1, max_length=15, description="Exact symbols, e.g. ['وبملت','فولاد'].")
    ],
):
    """Compare exact tickers in input order with prices and traded values in Toman."""
    if not all(norm(x) for x in symbols):
        raise ApiError("Enter non-empty symbols.")
    rows = {norm(row["symbol"]): row for row in await market()}
    items = []
    for symbol in symbols:
        row = rows.get(norm(symbol))
        if not row:
            items.append({"symbol": symbol, "status": "unknown_symbol"})
        elif row.get("last_toman") is None:
            items.append({**row, "status": "no_price"})
        else:
            items.append(row)
    return {"items": items}


@tool("Sector and industry breadth")
async def bv_sectors(
    group_by: Literal["sector", "industry"] = "sector",
    query: Term = "",
    limit: Limit = 20,
    offset: Annotated[int, Field(ge=0, le=500)] = 0,
):
    """Count rising, falling, unchanged and missing daily changes in each market group."""
    groups = {}
    for row in await market():
        label = row[group_by]
        if norm(query) not in norm(label):
            continue
        group = groups.setdefault(label, {"name": label, "listed": 0, "up": 0, "down": 0, "flat": 0, "missing": 0})
        group["listed"] += 1
        change = row.get("change_pct")
        field = "missing" if change is None else "up" if change > 0 else "down" if change < 0 else "flat"
        group[field] += 1
    items = sorted(groups.values(), key=lambda g: -g["listed"])
    return {"total": len(items), "groups": items[offset : offset + limit]}


@tool("Daily gainers, losers and traded value")
async def bv_movers(
    sort: Literal["gainers", "losers", "traded_value"] = "traded_value",
    sector: Annotated[str, Field(max_length=80, description="Part of the sector or industry name, e.g. آهن.")] = "",
    limit: Limit = 10,
):
    """Rank symbols with a reported last price by daily return or traded value, optionally within one industry."""
    items = []
    for row in await market():
        if row.get("last_toman") is None or not any(norm(sector) in norm(row[k]) for k in ("sector", "industry")):
            continue
        change = row.get("change_pct")
        if sort == "traded_value":
            if (row.get("traded_toman") or 0) > 0:
                items.append(row)
        elif change is not None and ((sort == "gainers" and change > 0) or (sort == "losers" and change < 0)):
            items.append(row)
    key = "traded_toman" if sort == "traded_value" else "change_pct"
    return {"items": sorted(items, key=lambda x: x[key], reverse=sort != "losers")[:limit]}
