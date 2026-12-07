import pytest

from shared.tokens import ExpiredToken, InvalidToken, make_token, read_token

SECRET = "test-secret"


def test_token_round_trips_the_email():
    token = make_token(SECRET, "confirm", "a@b.co", 60)
    assert read_token(SECRET, "confirm", token) == "a@b.co"


def test_token_without_expiry_never_expires():
    token = make_token(SECRET, "unsubscribe", "a@b.co", None, now=lambda: 1)
    assert read_token(SECRET, "unsubscribe", token, now=lambda: 10**10) == "a@b.co"


def test_expired_token_is_reported_as_expired():
    token = make_token(SECRET, "confirm", "a@b.co", 60, now=lambda: 1000)
    with pytest.raises(ExpiredToken):
        read_token(SECRET, "confirm", token, now=lambda: 1061)


def test_token_for_one_purpose_is_refused_for_another():
    token = make_token(SECRET, "confirm", "a@b.co", 60)
    with pytest.raises(InvalidToken):
        read_token(SECRET, "unsubscribe", token)


def test_wrong_secret_is_refused():
    token = make_token(SECRET, "confirm", "a@b.co", 60)
    with pytest.raises(InvalidToken):
        read_token("other", "confirm", token)


def test_changing_the_email_part_breaks_the_signature():
    mine = make_token(SECRET, "confirm", "me@x.co", 60)
    theirs = make_token(SECRET, "confirm", "victim@x.co", 60)
    forged = theirs.split(".")[0] + "." + ".".join(mine.split(".")[1:])
    with pytest.raises(InvalidToken):
        read_token(SECRET, "confirm", forged)


@pytest.mark.parametrize("bad", ["", "abc", "a.b", "a.b.c.d", None, "a.notint.c"])
def test_garbage_is_refused(bad):
    with pytest.raises(InvalidToken):
        read_token(SECRET, "confirm", bad)
