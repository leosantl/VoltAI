from app.auth.cookies import sign_session_id, unsign_session_id, COOKIE_NAME


def test_sign_then_unsign_roundtrip():
    signed = sign_session_id("abc123")
    assert unsign_session_id(signed) == "abc123"


def test_tampered_cookie_is_rejected():
    signed = sign_session_id("abc123")
    # Flip the first payload character rather than the last signature character:
    # the last base64 char of the signature can have unused padding bits, so
    # some replacements there decode to the same signature bytes by chance
    # (~6% flake rate). Tampering the payload's leading character always
    # changes the signed bytes meaningfully, so the signature check reliably
    # fails.
    tampered = ("a" if signed[0] != "a" else "b") + signed[1:]
    assert unsign_session_id(tampered) is None


def test_cookie_name_is_stable():
    assert COOKIE_NAME == "voltai_session"
