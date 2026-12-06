"""v3 wallet audit hooks in the sweep: excluded wallets never vote, added wallets need the same floors."""
import json

from app import config, sweep


def lb(addr, equity=50_000, pnl=1_000, vlm=100_000):
    return {"ethAddress": addr, "accountValue": str(equity), "displayName": None,
            "windowPerformances": [["month", {"pnl": str(pnl), "roi": "0.1", "vlm": str(vlm)}]]}


def test_load_screen_and_added_rows(tmp_path, monkeypatch):
    p = tmp_path / "wallet_screen.json"
    p.write_text(json.dumps({"exclude": {"0xAA": "fill rate > 100/day"}, "include": [{"address": "0xBB"}, {"address": "0xCC"}, {"address": "0xAA"}]}))
    monkeypatch.setattr(config, "WALLET_SCREEN_JSON", p)
    exclude, include = sweep.load_screen()
    assert exclude == {"0xaa"} and include == ["0xbb", "0xcc", "0xaa"]
    rows = [lb("0xbb"), lb("0xcc", equity=5_000), lb("0xaa")]
    out = sweep.added_rows(rows, include, exclude)
    assert [r["address"] for r in out] == ["0xbb"]          # 0xcc under the equity floor, 0xaa excluded
    assert out[0]["added"] is True


def test_missing_screen_file_is_a_no_op(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "WALLET_SCREEN_JSON", tmp_path / "nope.json")
    assert sweep.load_screen() == (set(), [])
