from artworkreport.ids import new_id


def test_format_and_uniqueness():
    ids = {new_id("z") for _ in range(50)}
    assert len(ids) == 50
    for value in ids:
        prefix, _, digest = value.partition("-")
        assert prefix == "z"
        assert len(digest) == 12
        int(digest, 16)
