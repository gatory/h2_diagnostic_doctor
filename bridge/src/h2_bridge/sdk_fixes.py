"""Fixes for bugs in unitree_sdk2py, applied in our process only (the SDK checkout stays unchanged).

    fix_request_future_remove()   # init_dds() calls it, before any RPC client exists

Each fix first checks that the bug is still there, so it turns itself off once Unitree fixes the SDK.
"""


def fix_request_future_remove():
    """Make RequestFutureQueue.Remove take a timed-out request off the waiting list.

    The SDK's Remove checks `if id in self.__data`: Python's built-in id(), never a key, so nothing is
    ever removed. Every request that times out keeps its future forever (~1.5 KB each): asking
    fsm_id once a second in development mode, where nothing answers, grows ~130 MB a day
    (docs/robot_findings.md).

    Returns
    -------
    bool
        True if the fix was applied now, False if Remove already works (fixed upstream, or by an
        earlier call).
    """
    from unitree_sdk2py.rpc.request_future import RequestFutureQueue

    if _remove_works(RequestFutureQueue):
        return False

    def remove(self, requestId):  # noqa: N803 (the SDK's parameter name)
        with self._RequestFutureQueue__lock:
            self._RequestFutureQueue__data.pop(requestId, None)

    RequestFutureQueue.Remove = remove
    return True


def _remove_works(queue_class):
    from unitree_sdk2py.rpc.request_future import RequestFuture

    queue = queue_class()
    queue.Set(1, RequestFuture())
    queue.Remove(1)
    return queue.Get(1) is None
