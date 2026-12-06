from app.passwords import hash_password, verify_password


def test_hash_roundtrip():
    stored = hash_password("correct horse battery")
    assert stored.startswith("scrypt$")
    assert verify_password("correct horse battery", stored)
    assert not verify_password("correct horse batterz", stored)
    assert not verify_password("anything", None)  # unknown account: still False, same work


def test_hashes_are_salted():
    assert hash_password("same password!") != hash_password("same password!")


def test_garbage_stored_hash_is_rejected_not_crashing():
    assert not verify_password("whatever12", "not-a-hash")
