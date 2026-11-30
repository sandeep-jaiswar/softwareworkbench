from softwareworkbench.providers import BudgetedProvider
from softwareworkbench.runtime import AgentRuntime, Decision
from softwareworkbench.usage import AsyncUsageTrackingProvider, UsageTrackingProvider
import asyncio


class Provider:
    def implement(self, decision):
        return {"answer": "ok"}


def test_usage_tracking_provider_records_estimated_usage():
    provider = UsageTrackingProvider(Provider())
    provider.implement(Decision("implement", {"value": 1}, "facts"))
    assert provider.last_usage.input_tokens > 0
    assert provider.last_usage.output_tokens > 0


def test_runtime_persists_usage_in_effect_event():
    runtime = AgentRuntime(UsageTrackingProvider(Provider()))
    runtime.run("goal")
    usage = runtime.log.all()[-2].payload["usage"]
    assert usage["estimated"] is True


def test_async_usage_tracking_provider_supports_async_implementations():
    class AsyncProvider:
        async def implement(self, decision):
            return {"answer": "ok"}

    provider = AsyncUsageTrackingProvider(AsyncProvider())
    asyncio.run(provider.implement(Decision("implement", {"value": 1}, "facts")))
    assert provider.last_usage.input_tokens > 0
    assert provider.last_usage.output_tokens > 0


def test_async_usage_tracking_provider_offloads_sync_implementations():
    import threading

    class SyncProvider:
        def implement(self, decision):
            return {"thread": threading.get_ident()}

    async def run():
        loop_thread = threading.get_ident()
        result = await AsyncUsageTrackingProvider(SyncProvider()).implement(
            Decision("implement", {}, "facts"))
        return loop_thread, result["thread"]

    loop_thread, worker_thread = asyncio.run(run())
    assert worker_thread != loop_thread
