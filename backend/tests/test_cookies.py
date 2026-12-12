from app.auth.cookies import sign_session_id, unsign_session_id, COOKIE_NAME


def test_sign_then_unsign_roundtrip():
    signed = sign_session_id("abc123")
    assert unsign_session_id(signed) == "abc123"


def test_tampered_cookie_is_rejected():
    signed = sign_session_id("abc123")
    tampered = signed[:-1] + ("a" if signed[-1] != "a" else "b")
    assert unsign_session_id(tampered) is None


def test_cookie_name_is_stable():
    assert COOKIE_NAME == "voltai_session"
