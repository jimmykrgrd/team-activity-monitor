from app.rate_limit import check_rate_limit, reset_rate_limits


def test_rate_limit_blocks_after_cap():
    reset_rate_limits()
    key = "test-client"
    assert check_rate_limit(key, limit=2) is True
    assert check_rate_limit(key, limit=2) is True
    assert check_rate_limit(key, limit=2) is False
