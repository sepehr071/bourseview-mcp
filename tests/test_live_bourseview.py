import pytest

pytestmark = [pytest.mark.live, pytest.mark.anyio]


async def test_public_map(client):
    async def get(tool, **kwargs):
        r = await client.call_tool("bv_" + tool, kwargs)
        assert not r.is_error, r.content
        return r.structured_content

    row = (await get("search", query="وبملت"))["items"][0]
    assert row["symbol"] == "وبملت" and "بانک" in row["industry"]
    comparison = await get("compare", symbols=["وبملت", "فولاد"])
    assert all(x.get("last_toman", 0) > 0 for x in comparison["items"])
    groups = (await get("sectors"))["groups"]
    assert len(groups) > 1 and all(g["up"] + g["down"] + g["flat"] + g["missing"] == g["listed"] for g in groups)
    top = (await get("movers", limit=3))["items"]
    assert len(top) == 3 and top[0]["traded_toman"] >= top[1]["traded_toman"]
