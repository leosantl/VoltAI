from redis import Redis
from rq import Queue, Worker

from app.config import settings

if __name__ == "__main__":
    conn = Redis.from_url(settings.redis_url)
    queue = Queue("default", connection=conn)
    Worker([queue], connection=conn).work()
