"""The worker loop keeps running when the cache cannot be reached (Redis starting late)."""

import asyncio

import pytest
from redis.exceptions import TimeoutError as RedisTimeout

from app.realtime import worker as worker_mod
from app.realtime.worker import HealthSample, Worker, run_forever


class FlakyWorker(Worker):
    """Redis is unreachable for the first `down` rounds."""

    def __init__(self, down: int) -> None:
        super().__init__(kv=None, renfe_up=None, emt_rss_up=None)  # type: ignore[arg-type]
        self.down = down
        self.polls = 0
        self.ok_polls = 0
        self.status_calls = 0

    async def poll_renfe(self) -> HealthSample:
        self.polls += 1
        if self.polls <= self.down:
            raise RedisTimeout("Timeout connecting to server")
        self.ok_polls += 1
        return HealthSample("renfe_gtfsrt", ok=True)

    async def poll_alerts(self) -> list[HealthSample]:
        return []

    async def prune(self) -> None:
        return None

    async def publish_status(self) -> None:
        self.status_calls += 1


@pytest.fixture
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    async def instant(_s: float) -> None:
        return None

    monkeypatch.setattr(worker_mod.asyncio, "sleep", instant)


@pytest.mark.usefixtures("no_sleep")
def test_worker_survives_cache_outage_and_recovers() -> None:
    w = FlakyWorker(down=3)
    asyncio.run(run_forever(w, 30, 120, rounds=5))
    assert w.polls == 5
    assert w.ok_polls == 2
    assert w.status_calls == 5


@pytest.mark.usefixtures("no_sleep")
def test_other_errors_still_end_the_worker() -> None:
    class Broken(FlakyWorker):
        async def poll_renfe(self) -> HealthSample:
            raise ValueError("a real bug")

    with pytest.raises(ValueError):
        asyncio.run(run_forever(Broken(down=0), 30, 120, rounds=3))
