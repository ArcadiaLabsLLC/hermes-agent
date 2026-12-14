"""One immutable-by-replacement generation for discovery, peers and local observers."""

from __future__ import annotations

from queue import Empty, Full, Queue
from threading import Thread

from agent_runtime.devices import announce_to_peers, endpoints_for_listener, published_endpoint

__layer__ = "lanes"
__all__ = ["Publications", "gateway_block"]


def gateway_block(snapshot: dict) -> dict:
    effective = snapshot["effective"]
    desired = snapshot["desired"]
    if effective["state"] == "listening":
        return {"outcome": "listening", **{
            k: effective[k] for k in ("host", "port", "started_at", "cert_fingerprint")
        }}
    if effective["state"] == "disabled":
        return {"outcome": "disabled", **({"port": desired["port"]} if desired["port"] else {})}
    outcome = snapshot["reconciliation"]["reason"] or "pending"
    return {"outcome": f"error:{outcome}", "host": desired["listen"], "port": desired["port"]}


class _Outbox:
    """FIFO per connection. Only peer announcements may replace queued work."""

    def __init__(self, *, latest_only=False):
        self._queue = Queue(maxsize=1 if latest_only else 64)
        self._latest_only = latest_only
        self._closed = False
        self._worker = Thread(target=self._run, name="gateway-publication", daemon=True)
        self._worker.start()

    def offer(self, send, item) -> bool:
        if self._closed:
            return False
        try:
            self._queue.put_nowait((send, item))
        except Full:
            if not self._latest_only:
                self.close()
                return False
            self._discard()
            self._queue.put_nowait((send, item))
        return True

    def _discard(self):
        try:
            self._queue.get_nowait()
        except Empty:
            pass

    def close(self):
        if not self._closed:
            self._closed = True
            self._discard()
            self._queue.put_nowait(None)

    def finish(self):
        self._worker.join(timeout=0.25)

    def _run(self):
        while (job := self._queue.get()) is not None and not self._closed:
            send, item = job
            try:
                send(item)
            except Exception:
                if not self._latest_only:
                    self._closed = True
                    return


class Publications:
    """All producer operations are serialized by the listener's state lock."""

    def __init__(self, root, name, publish):
        self._root = root
        self._name = name
        self._publish = publish
        self._peers = None
        self._last_effective = None
        self._observers = {}
        self.endpoint = {}

    def publish(self, snapshot: dict) -> bool:
        entry = gateway_block(snapshot)
        if entry["outcome"] == "listening":
            del entry["outcome"]
        entry.update(boot_id=snapshot["boot_id"], revision=snapshot["revision"])
        self.endpoint = published_endpoint(entry)
        return self._publish(entry)

    def notify(self, snapshot: dict):
        effective = snapshot["effective"]
        # Starting an initial candidate is not a withdrawal. Drain hands
        # discovery to the next owner and cannot start any new peer dials.
        result = snapshot["reconciliation"]
        announce = (result["reason"] != "draining"
                    and not (self._last_effective is None and result["status"] == "pending"))
        if announce and effective != self._last_effective:
            self._last_effective = effective
            try:
                if not self._peers:
                    self._peers = _Outbox(latest_only=True)
                self._peers.offer(self._announce, self.endpoint)
            except RuntimeError:
                # Peer notification is advisory. Local control must stay available.
                pass
        for key, (observer, send, disconnect) in tuple(self._observers.items()):
            if not observer.offer(send, (False, snapshot)):
                self.release(key)
                if disconnect:
                    disconnect("gateway_subscriber_backpressure")

    def _announce(self, endpoint):
        announce_to_peers(self._root, {
            "endpoints": endpoints_for_listener(endpoint),
            "cert_fingerprint": endpoint.get("cert_fingerprint"),
            "display_name": self._name,
        })

    def subscribe(self, key, send, snapshot, disconnect):
        # Re-subscribing on a busy connection must never discard the first reply.
        previous = self._observers.get(key)
        observer = previous[0] if previous else _Outbox()
        self._observers[key] = (observer, send, disconnect)
        if not observer.offer(send, (True, snapshot)):
            self.release(key)
            if disconnect:
                disconnect("gateway_subscriber_backpressure")
            raise RuntimeError("gateway subscription unavailable")

    def release(self, key):
        observer = self._observers.pop(key, None)
        if observer:
            observer[0].close()

    def close(self):
        for key in tuple(self._observers):
            self.release(key)
        if self._peers:
            self._peers.close()

    def finish(self):
        if self._peers:
            self._peers.finish()
