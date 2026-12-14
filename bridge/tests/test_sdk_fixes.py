"""sdk_fixes: a timed-out request's future leaves the SDK's waiting list."""

import sys
import types

import pytest
from unitree_sdk2py.rpc.request_future import RequestFuture, RequestFutureQueue

from h2_bridge.sdk_fixes import fix_request_future_remove


def _sdk_remove_as_shipped(self, requestId):  # noqa: N803
    """unitree_sdk2py 1.0.1's Remove, bug included: checks the built-in id(), never a key."""
    with self._RequestFutureQueue__lock:
        if id in self._RequestFutureQueue__data:
            self._RequestFutureQueue__data.pop(requestId)


@pytest.fixture
def broken_sdk(monkeypatch):
    """The SDK as shipped; the real Remove comes back after the test."""
    monkeypatch.setattr(RequestFutureQueue, "Remove", _sdk_remove_as_shipped)


def _waiting(queue, request_id):
    return queue._RequestFutureQueue__data.get(request_id) is not None


def test_the_sdk_as_shipped_keeps_a_removed_future(broken_sdk):
    queue = RequestFutureQueue()
    queue.Set(7, RequestFuture())
    queue.Remove(7)
    assert _waiting(queue, 7)


def test_after_the_fix_a_removed_future_leaves_the_waiting_list(broken_sdk):
    assert fix_request_future_remove() is True
    queue = RequestFutureQueue()
    queue.Set(7, RequestFuture())
    queue.Set(8, RequestFuture())
    queue.Remove(7)
    assert not _waiting(queue, 7)
    assert _waiting(queue, 8)  # only the one asked for


def test_removing_an_id_that_isnt_waiting_does_nothing(broken_sdk):
    fix_request_future_remove()
    RequestFutureQueue().Remove(99)  # e.g. the answer came just before the timeout: Get() took it


def test_the_fix_turns_itself_off_once_remove_works(broken_sdk):
    assert fix_request_future_remove() is True
    assert fix_request_future_remove() is False  # also what happens once Unitree fixes the SDK


def test_init_dds_applies_the_fix(broken_sdk, monkeypatch):
    from h2_bridge import dds_setup

    fake = types.ModuleType("channel")
    fake.ChannelFactoryInitialize = lambda domain_id, interface: None
    monkeypatch.setitem(sys.modules, "unitree_sdk2py.core.channel", fake)
    monkeypatch.setattr(dds_setup, "_initialized", None)
    dds_setup.init_dds("eth10", 0)
    assert RequestFutureQueue.Remove is not _sdk_remove_as_shipped
