from bingebook.ledger import GENESIS, Ledger


def test_chain_verifies_and_links():
    led = Ledger()
    a = led.append("trade", {"shares": 3})
    b = led.append("settle", {"outcome": "YES"})
    assert a.prev_hash == GENESIS and b.prev_hash == a.hash
    assert led.verify() == (True, None)


def test_edit_is_detected_at_the_edited_entry():
    led = Ledger()
    for i in range(5):
        led.append("trade", {"i": i})
    led.entries[2].payload["i"] = 99
    assert led.verify() == (False, 2)


def test_deletion_is_detected():
    led = Ledger()
    for i in range(4):
        led.append("trade", {"i": i})
    del led.entries[1]
    ok, bad = led.verify()
    assert not ok and bad == 1
