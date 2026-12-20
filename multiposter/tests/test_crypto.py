from mposter import crypto


def test_crypto_roundtrip_unicode():
    text = "токен-🔥-abc"
    blob = crypto.protect(text)
    assert blob != text
    assert blob.split(":", 1)[0] in ("dpapi", "plain")
    assert crypto.unprotect(blob) == text


def test_unprotect_empty_and_none():
    assert crypto.protect("") == ""
    assert crypto.unprotect("") == ""
    assert crypto.unprotect(None) == ""
