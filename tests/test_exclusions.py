import hashlib, json

from app import sweep


def test_exclusions_match_plain_and_hashed_addresses(tmp_path, monkeypatch):
    hidden = "0x" + "ab" * 20
    f = tmp_path / "ws.json"
    f.write_text(json.dumps({"exclude": {"0x" + "11" * 20: "fill rate"}, "exclude_sha256": [hashlib.sha256(hidden.encode()).hexdigest()],
                             "include": [{"address": "0x" + "22" * 20}]}))
    monkeypatch.setattr(sweep.config, "WALLET_SCREEN_JSON", f)
    ex, inc = sweep.load_screen()
    assert "0x" + "11" * 20 in ex and hidden in ex and hidden.upper().replace("0X", "0x") in ex
    assert "0x" + "33" * 20 not in ex
    assert len(ex) == 2 and inc == ["0x" + "22" * 20]
