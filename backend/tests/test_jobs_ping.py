from fakeredis import FakeStrictRedis
from rq import Queue, SimpleWorker
from app.jobs.ping import ping


def test_ping_job_runs_to_completion_via_rq_worker():
    conn = FakeStrictRedis()
    queue = Queue("default", connection=conn, is_async=False)
    job = queue.enqueue(ping)
    worker = SimpleWorker([queue], connection=conn)
    worker.work(burst=True)
    assert job.result == "pong"
