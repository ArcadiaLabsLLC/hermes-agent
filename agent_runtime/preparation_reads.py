"""An explicit request-preparation snapshot of the persona instances; authority always uses fresh readers.

The skill-manifest snapshot (``SkillPreparationEpoch``) lives with the manifests it reads, behind the skills door.
"""
from __future__ import annotations

import copy
from dataclasses import fields
import os

__layer__ = "stores"


class InstanceReadEpoch:
    """Reuse decoded rows while the request's directory/file identities agree.

    No global cache. Every projection read fingerprints the full directory,
    including file identity, so external writes/retirement invalidate reuse.
    Unknown fingerprints are never cache hits. scan_all remains authoritative.
    """
    def __init__(self):
        self._entry = None
        self._closed = False

    @staticmethod
    def _fingerprint(root):
        try:
            # A new scandir per read observes external changes. DirEntry's
            # enumeration stat avoids 256 extra pathname probes on Windows.
            with os.scandir(root) as entries:
                rows = []
                for entry in entries:
                    name = entry.name.lower() if os.name == "nt" else entry.name
                    if not name.endswith(".json"):
                        continue
                    st = entry.stat()
                    rows.append((entry.name, st.st_dev, st.st_ino, st.st_mtime_ns,
                                 st.st_ctime_ns, st.st_size))
                return tuple(sorted(rows))
        except FileNotFoundError:
            return ()
        except OSError:
            return None

    @staticmethod
    def _copy_scan(scan):
        # PersonaInstance's scalar/date/enum fields are immutable. Copy each
        # row once and recursively copy only its mutable containers; generic
        # deepcopy traverses every scalar through reconstruction machinery.
        from agent_runtime.persona_assignments.scan import PersonaInstanceScan
        instances = []
        names = tuple(field.name for field in fields(scan.instances[0])) if scan.instances else ()
        for row in scan.instances:
            cloned = object.__new__(type(row))
            for name in names:
                value = getattr(row, name)
                if isinstance(value, (dict, list, set, tuple, bytearray)):
                    value = copy.deepcopy(value)
                setattr(cloned, name, value)
            instances.append(cloned)
        return PersonaInstanceScan(instances, scan.unreadable)

    def scan(self, store):
        from agent_runtime.install_roots import paths
        root = paths.persona_instances_dir().resolve()
        before = self._fingerprint(root)
        key = (str(root), before)
        if not self._closed and before is not None and self._entry is not None and self._entry[0] == key:
            return self._copy_scan(self._entry[1])
        result = store.scan_all()
        after = self._fingerprint(root)
        if not self._closed and before is not None and before == after:
            self._entry = (key, self._copy_scan(result))
        else:
            self.invalidate()
        return result

    def invalidate(self):
        self._entry = None

    def close(self):
        self.invalidate()
        self._closed = True

