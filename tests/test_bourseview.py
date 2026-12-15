import pytest
from conftest import fixture

from bourseview_mcp.bourseview import catalog, quotes
from bourseview_mcp.http import ApiError

base = "/public/v1/tickers"


@pytest.mark.anyio
async def test_market(client, api):
    api[base] = fixture("tickers")
    api[base + "/quotes"] = fixture("quotes")

    async def get(tool, **kwargs):
        return (await client.call_tool("bv_" + tool, kwargs)).structured_content

    found = await get("search", query="بانك")
    assert found["total"] == 2
    assert len(api.calls) == 1
    bank, unknown = (await get("compare", symbols=["وبملت", "xxx"]))["items"]
    assert bank["last_toman"] == 191.9 and bank["change_pct"] == 0.05 and bank["traded_toman"] == 2826842115030
    assert unknown["status"] == "unknown_symbol"
    assert (await get("movers", sort="gainers"))["items"] == [bank]
    assert (await get("movers", sort="losers"))["items"][0]["symbol"] == "نوری"
    assert (await get("movers", sector="بانک"))["items"][0] == bank
    groups = (await get("sectors"))["groups"]
    assert groups[0]["up"] == 1 and groups[0]["down"] == 1
    assert len(api.calls) == 2


@pytest.mark.anyio
async def test_missing(client, api):
    api[base] = fixture("tickers")
    api[base + "/quotes"] = "344,,0,,378,1150,30,0,526,123,4"
    items = (await client.call_tool("bv_compare", {"symbols": ["وبملت", "نوری"]})).structured_content["items"]
    assert all(x["status"] == "no_price" for x in items)
    groups = (await client.call_tool("bv_sectors", {})).structured_content["groups"]
    assert groups[0]["flat"] == 1 and sum(g["missing"] for g in groups) == 3
    assert (await client.call_tool("bv_compare", {"symbols": []})).is_error


def test_invalid_shapes():
    for value in ["1,2", "", "1,2,3,nan", "1,0,0,,1,0,0,"]:
        with pytest.raises(ApiError):
            quotes(value)
    data = fixture("tickers")
    data["tickers"][3] = -1
    with pytest.raises(ApiError):
        catalog(data)


@pytest.mark.parametrize("row", ["344,-1,50,0", "344,10,-10,-0.5", "344,5_0,10,0"])
def test_amounts_are_unsigned_integer_rials(row):
    with pytest.raises(ApiError, match="quote format"):
        quotes(row)
    assert quotes("344,10,0,-0.5")[344] == {"last_toman": 1, "traded_toman": 0, "change_pct": -0.5}
