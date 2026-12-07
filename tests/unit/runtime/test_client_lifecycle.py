import asyncio

import pytest

from osc_sdk_python import AsyncClient, SdkUsageError
from osc_sdk_python.runtime.call import AsyncCall
from osc_sdk_python.runtime.transport import DEFAULT_REQUEST_TIMEOUT


def test_async_client_close_closes_service_clients():
    """Test AsyncClient.close closes OSC and OKS async clients"""

    async def run():
        client = AsyncClient()

        await client.close()

        assert client.osc.call.client.is_closed
        assert client.oks.call.client.is_closed

    asyncio.run(run())


def test_async_client_context_manager_closes_service_clients():
    """Test AsyncClient context manager closes OSC and OKS async clients"""

    async def run():
        async with AsyncClient() as client:
            osc_client = client.osc.call.client
            oks_client = client.oks.call.client

        assert osc_client.is_closed
        assert oks_client.is_closed

    asyncio.run(run())


def test_async_client_rejects_sync_context_manager():
    """Test AsyncClient cannot be used with a sync context manager"""
    with pytest.raises(SdkUsageError), AsyncClient():
        pass


class FakeAsyncClient:
    def __init__(self, tls_skip_verify):
        self.tls_skip_verify = tls_skip_verify


class RecordingAsyncCall(AsyncCall):
    def __init__(self, **kwargs):
        self.created_clients = []
        super().__init__(**kwargs)

    def _make_client(self):
        client = FakeAsyncClient(self.profile.tls_skip_verify)
        self.created_clients.append(client)
        return client


def test_async_call_uses_default_request_timeout():
    call = AsyncCall(access_key="ak", secret_key="sk")
    assert call.request_timeout == DEFAULT_REQUEST_TIMEOUT
    assert call.client.timeout.read == DEFAULT_REQUEST_TIMEOUT


def test_async_call_honors_timeout_kwarg():
    call = AsyncCall(access_key="ak", secret_key="sk", timeout=45)
    assert call.request_timeout == 45
    assert call.client.timeout.read == 45


def test_async_client_applies_timeout_to_service_clients():
    client = AsyncClient(access_key="ak", secret_key="sk", timeout=90)
    try:
        assert client.osc.call.request_timeout == 90
        assert client.osc.call.client.timeout.read == 90
        assert client.oks.call.request_timeout == 90
        assert client.oks.call.client.timeout.read == 90
    finally:
        asyncio.run(client.close())


def test_update_profile_recreates_async_client_for_tls_settings():
    call = RecordingAsyncCall(tls_skip_verify=False)
    old_client = call.client

    call.update_profile(tls_skip_verify=True)

    assert call.client.tls_skip_verify is True
    assert call.client is not old_client


def test_typed_service_methods_are_available():
    async def run():
        async with AsyncClient() as client:
            assert hasattr(client.osc, "read_vms")
            assert callable(client.osc.read_vms)
            assert "read_vms" in dir(client.osc)

            assert hasattr(client.oks, "list_projects")
            assert callable(client.oks.list_projects)
            assert "list_projects" in dir(client.oks)

    asyncio.run(run())


def test_unknown_typed_service_attribute_raises_attribute_error():
    async def run():
        async with AsyncClient() as client:
            with pytest.raises(AttributeError):
                _ = client.osc.totally_wrong_action

            with pytest.raises(AttributeError):
                _ = client.oks.totally_wrong_operation

    asyncio.run(run())
