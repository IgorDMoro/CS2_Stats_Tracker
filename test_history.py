from history import list_matches, save_match, set_date


def test_reimport_does_not_duplicate(tmp_path):
    db = tmp_path / "h.db"
    player = {"steamid": "1", "name": "a", "profiles": {"all": {"summary": {"rounds": 20, "kills": 15}}}}
    save_match({"players": [player]}, "abc", "x.dem", 100.0, db)
    save_match({"players": [player]}, "abc", "x.dem", 999.0, db)
    matches = list_matches("1", db)
    assert len(matches) == 1
    assert matches[0]["played_at"] == 100.0 and matches[0]["rounds"] == 20
    assert set_date("abc", 500.0, db) and list_matches("1", db)[0]["played_at"] == 500.0
    assert not set_date("nada", 1.0, db)
    assert list_matches("2", db) == []
