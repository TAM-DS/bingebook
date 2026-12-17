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


def test_tail_truncation_cannot_be_hidden_by_appending_again():
    import pytest

    ledger = Ledger()
    ledger.append("trade", {"shares": 3})
    ledger.append("settle", {"paid_out": 3})
    ledger.entries.pop()
    assert ledger.verify() == (False, 1)
    with pytest.raises(ValueError, match="length or head"):
        ledger.append("settle", {"paid_out": 2})
    ledger.entries.clear()
    assert ledger.verify() == (False, 0)


def test_payload_snapshotted_and_different_valid_chain_fails_original_checkpoint():
    from bingebook.ledger import verify_entries

    original, other = Ledger(), Ledger()
    payload = {"shares": [1, 2]}
    original.append("trade", payload)
    payload["shares"].append(3)
    other.append("trade", payload)
    assert original.verify() == (True, None)
    assert other.verify() == (True, None)
    assert verify_entries(other.entries, original.checkpoint) == (False, 0)
