def test_get_redis_returns_same_instance_on_repeat_calls():
    from app.core import redis as redis_module
    redis_module._redis = None
    first = redis_module.get_redis()
    second = redis_module.get_redis()
    assert first is second
