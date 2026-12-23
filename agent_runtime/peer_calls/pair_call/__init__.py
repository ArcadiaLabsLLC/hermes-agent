"""Any two of your devices keep ONE call between their engines, opened by whichever reaches the other first.

Row ``RT-ACCOUNT-ONLY-ANY-TWO-OF-YOUR-DEVICES-SHARE-ONE-CONNECTION-WHICHEVER-OPENS-IT-FIRST`` (owner
2026-11-23: "whatever can open it should open it" / "both devices should try" / "in regards to using
ones connection i meant the call" / "they should both be able to confirm that requests are applied";
2026-11-24: "1 yes not confirmed"). Both engines dial; the first call to connect carries both
directions as LANES, one per caller, each with its own hello; a second call is closed by a rule both
sides compute the same way; every frame names its receiver, checked machine first.

Modules, lowest layer first:

- ``envelope``: puts the receiver's address on every call frame and checks an arriving frame's receiver, machine
  first.
- ``call``: one socket between two of your devices' engines carrying many lanes in both directions, matching
  answers by lane and request id.
- ``changes``: tells subscribers (``runtime.lists.changed {kind: calls}``) that a call or dialer opened, redialed
  or dropped, with no row content.
- ``registry``: keeps at most one call per far install, closing the duplicate by a rule both sides compute the
  same way.
- ``dialer``: keeps redialing one far install until a call connects, from whichever side reaches the other first.
- ``introduction``: lets one of your phones into another: a code made for it, proved once on the listener for a grant.
- ``listener``: opens the phone's port for the call while its Eternia is in front and signed in, admitting only who
  holds this phone's grant, or a code it made for one.
- ``calls``: the serve's whole call surface: dial, accept, attach, admit each lane and check that lane's
  credential.
"""

__layer__ = "models"
