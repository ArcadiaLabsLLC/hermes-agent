"""The phone git's network steps: the transport, brokered smart HTTP, fetch, clone, pull, merge from the remote and push."""

from __future__ import annotations

import shutil
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse
from urllib.request import url2pathname

from dulwich.client import GitClient, HTTPUnauthorized, LocalGitClient, Urllib3HttpGitClient
from dulwich.config import ConfigDict
from dulwich.errors import GitProtocolError, HangupException, NotGitRepository
from dulwich.graph import can_fast_forward
from dulwich.repo import Repo

from agent_runtime.realms.sync.realm_sync.git_dulwich_merge import DulwichMergeSteps
from agent_runtime.realms.sync.realm_sync.git_dulwich_words import HEADS, REMOTES, b, failure, get, s
from agent_runtime.realms.sync.realm_sync.git_dulwich_worktree import reset_worktree
from agent_runtime.realms.sync.realm_sync.git_plumbing import MERGE_REMOTE_THEIRS_STEP, _push_was_rejected, push_step
from agent_runtime.realms.sync.realm_sync.git_port import FetchOutcome, MergeOutcome, PushOutcome, PushReport
from agent_runtime.realms.sync.realm_sync.merge_theirs import Favour
from agent_runtime.realms.sync.realm_sync.models import RealmSyncError

if TYPE_CHECKING:
    from agent_runtime.realms.membership.realm_membership import RealmSyncCredential

__layer__ = "stores"
__all__ = ["DulwichRemoteSteps"]


class _BrokeredHttpClient(Urllib3HttpGitClient):
    """Smart HTTP with the credential Eternia brokers for this ONE call (Decision 4: never stored).

    The ``Authorization`` value (``Basic …`` or ``Bearer …``) rides dulwich's own per-origin slot, so a
    request to any other origin — a redirect included — carries none. Never ``extra_headers=`` (stored and
    never sent in 1.2.21) and never a config ``http.extraHeader`` (the pool sends it to every origin). An
    empty config: nothing of the member's own git config (helpers, headers, proxies' auth) is read."""

    def __init__(self, url: str, authorization: str | None) -> None:
        super().__init__(url, config=ConfigDict(), timeout=300)
        if authorization:
            self._auth_header = authorization
            self._auth_origin = self._origin(url)


class _Diverged(Exception):
    """The remote's branch is not an ancestor of ours: refused BEFORE anything is sent."""



class DulwichRemoteSteps(DulwichMergeSteps):
    """``git_port.SyncGit``'s network steps over dulwich: every exchange through a transport built here."""

    def _transport(self, url: str, step: Sequence[str]) -> tuple[GitClient, str]:
        """The client for ``url``, built here and never guessed from it (no process, no ssh)."""

        if url.startswith(("http://", "https://")):
            return _BrokeredHttpClient(url, None), urlparse(url).path
        if url.startswith("file://"):
            # The URL's path in the file system's spelling: on Windows ``file:///X:/a.git`` is ``X:\a.git``, where
            # the bare ``/X:/a.git`` named no repository and every local clone, fetch and push of a realm failed
            # (hermes row RT-FU-SEVEN-MORE-AGENT-RUNTIME-TEST-FILES-RED-ON-MAIN-ON-WINDOWS). Elsewhere this is unquote.
            # MUTATION: ``unquote(urlparse(url).path)`` and the ``[dulwich]`` cases of
            # tests/agent_runtime/test_realm_sync_clone_per_realm.py redden on Windows (NotGitRepository).
            return LocalGitClient(), url2pathname(urlparse(url).path)
        if "://" in url or url.startswith("git@") or (":" in url.split("/", 1)[0] and len(url.split(":", 1)[0]) > 1):
            raise RealmSyncError(
                "sync_remote_unreachable",
                "This device syncs realms over https only; this realm's remote is not reachable from it.",
                retryable=False,
                safe_details={"git_args": list(step), "reason": "transport_not_on_this_device"},
            )
        return LocalGitClient(), url

    def _client(self, url: str, auth: RealmSyncCredential | None, step: Sequence[str]) -> tuple[GitClient, str]:
        client, path = self._transport(url, step)
        if isinstance(client, Urllib3HttpGitClient) and auth is not None:
            client = _BrokeredHttpClient(url, auth.git_authorization)
        return client, path

    def _wire(self, step: Sequence[str], url: str, auth: RealmSyncCredential | None, call: Callable[[], Any]) -> Any:
        """Run one network exchange; any failure is the typed refusal git's would be, scrubbed of the credential."""

        try:
            return call()
        except (RealmSyncError, _Diverged):
            raise
        except HTTPUnauthorized as exc:
            detail = f"fatal: Authentication failed for '{url}'"
            cause: Exception = exc
        except NotGitRepository as exc:
            detail = (f"remote: Repository not found.\nfatal: unable to access '{url}': The requested URL returned error: 404"
                      if url.startswith("http") else f"fatal: '{url}' does not appear to be a git repository")
            cause = exc
        except GitProtocolError as exc:
            status = str(exc).split("unexpected http resp ", 1)
            detail = (f"fatal: unable to access '{url}': The requested URL returned error: {status[1].split()[0]}"
                      if len(status) == 2 else f"fatal: {exc}")
            cause = exc
        except (HangupException, OSError, KeyError, ValueError) as exc:
            detail = f"fatal: unable to access '{url}': {exc}"
            cause = exc
        from agent_runtime.realms.sync.realm_sync.git_redaction import _redact_text, scrub_config_values

        secrets = auth.git_extra_config() + [f"x={auth.git_authorization}"] if auth is not None else []
        text = _redact_text(scrub_config_values(detail, secrets))
        code = "sync_auth_failed" if "authentication" in text.lower() else "sync_remote_unreachable"
        raise RealmSyncError(code, "git command failed for realm sync.", retryable=True,
                             safe_details={"git_args": list(step), "stderr": text}) from cause

    def _fetch(self, repo: Repo, auth: RealmSyncCredential | None, step: Sequence[str],
               branch: str | None = None) -> tuple[dict[bytes, bytes], dict[bytes, bytes]]:
        """Fetch ``origin``'s branches (or one) into ``refs/remotes/origin/*``; the remote's heads and symrefs."""

        url = get(repo.get_config(), (b"remote", b"origin"), b"url")
        if url is None:
            raise failure(step, "fatal: 'origin' does not appear to be a git repository")
        location = s(url)
        client, path = self._client(location, auth, step)
        only = HEADS + b(branch) if branch is not None else None

        def wants(refs: dict[bytes, bytes], *_args: Any, **_kwargs: Any) -> list[bytes]:
            return sorted({sha for ref, sha in refs.items() if sha and ref.startswith(HEADS)
                           and (only is None or ref == only) and sha not in repo.object_store})

        result = self._wire(step, location, auth, lambda: client.fetch(path, repo, determine_wants=wants))
        heads = {ref: sha for ref, sha in (result.refs or {}).items()
                 if sha and ref.startswith(HEADS) and (only is None or ref == only)}
        for ref, sha in heads.items():
            repo.refs[REMOTES + b"origin/" + ref[len(HEADS):]] = sha
        return heads, dict(result.symrefs or {})

    def fetch(self, auth: RealmSyncCredential | None, *, branch: str | None = None) -> FetchOutcome:
        step = ["fetch"] if branch is None else ["fetch", "-q", "origin", branch]
        with self._open() as repo:
            heads, _symrefs = self._fetch(repo, auth, step, branch)
        return FetchOutcome.EMPTY_REMOTE if branch is not None and not heads else FetchOutcome.FETCHED

    def clone(self, url: str, auth: RealmSyncCredential | None) -> None:
        made = not self.repo.exists()
        try:
            self.init()
            with self._open() as repo:
                config = repo.get_config()
                config.set((b"remote", b"origin"), b"url", b(url))
                config.set((b"remote", b"origin"), b"fetch", b"+refs/heads/*:refs/remotes/origin/*")
                config.write_to_path()
                heads, symrefs = self._fetch(repo, auth, ["clone", url], None)
                head = symrefs.get(b"HEAD")
                if head not in heads:
                    head = next((ref for ref in (HEADS + b"main", HEADS + b"master") if ref in heads),
                                min(heads) if heads else head)
                if head:
                    repo.refs.set_symbolic_ref(b"HEAD", head)
                if head in heads:
                    repo.refs[head] = heads[head]
                    section = (b"branch", head[len(HEADS):])
                    config.set(section, b"remote", b"origin")
                    config.set(section, b"merge", head)
                    config.write_to_path()
                    reset_worktree(repo, heads[head])
        except RealmSyncError as exc:
            if made:
                shutil.rmtree(self.repo, ignore_errors=True)
            raise RealmSyncError(exc.code, "Could not clone realm sync repository.", retryable=exc.retryable,
                                 safe_details={key: value for key, value in exc.safe_details.items() if key != "git_args"}) from exc

    def pull_fast_forward(self, auth: RealmSyncCredential | None) -> None:
        step = ["pull", "--ff-only"]
        with self._open() as repo:
            self._fetch(repo, auth, step)
            from .guards import verify_fetch
            verify_fetch(self.repo)
            upstream = self._upstream(repo)
            if upstream is None:
                raise failure(step, "There is no tracking information for the current branch.")
            theirs, head, branch = repo.refs[upstream[0]], self._resolve(repo, "HEAD"), self._head_ref(repo)
            if head == theirs or (head is not None and can_fast_forward(repo, theirs, head)):
                return  # already up to date
            if head is not None and not can_fast_forward(repo, head, theirs):
                raise failure(step, "fatal: Not possible to fast-forward, aborting.")
            self._move_to(repo, head, theirs, branch, step)

    def merge_remote_theirs(self, auth: RealmSyncCredential | None) -> MergeOutcome:
        step = list(MERGE_REMOTE_THEIRS_STEP)
        with self._open() as repo:
            self._fetch(repo, auth, step)
            from .guards import verify_fetch
            verify_fetch(self.repo)
            upstream = self._upstream(repo)
            if upstream is None:
                raise failure(step, "There is no tracking information for the current branch.")
            theirs, head, branch = repo.refs[upstream[0]], self._resolve(repo, "HEAD"), self._head_ref(repo)
            if head == theirs or (head is not None and can_fast_forward(repo, theirs, head)):
                return MergeOutcome()  # already up to date
            if head is None or can_fast_forward(repo, head, theirs):
                self._move_to(repo, head, theirs, branch, step)  # git's pull fast-forwards when it can
                return MergeOutcome()
            url = s(get(repo.get_config(), (b"remote", b"origin"), b"url") or b"origin")
            message = f"Merge branch '{upstream[1].split('/', 1)[-1]}' of {url}\n"
            return self._merge(repo, head, theirs, branch, Favour.THEIRS, message, step)

    def push(self, auth: RealmSyncCredential | None, *, set_upstream: bool, branch: str | None = None) -> PushReport:
        step = list(push_step(set_upstream=set_upstream, branch=branch))
        with self._open() as repo:
            head_ref = self._head_ref(repo)
            local = repo.refs[head_ref] if head_ref is not None and head_ref in repo.refs else None
            if local is None:
                raise failure(step, "error: src refspec HEAD does not match any")
            config = repo.get_config()
            merge = get(config, (b"branch", head_ref[len(HEADS):]), b"merge")
            if branch is not None:
                target = HEADS + b(branch)
            elif set_upstream:
                target = head_ref
            elif merge is not None:
                target = merge
            else:
                raise failure(step, f"fatal: The current branch {s(head_ref[len(HEADS):])} has no upstream branch.")
            url = get(config, (b"remote", b"origin"), b"url")
            if url is None:
                raise failure(step, "fatal: 'origin' does not appear to be a git repository")
            location = s(url)
            client, path = self._client(location, auth, step)

            def update_refs(refs: dict[bytes, bytes]) -> dict[bytes, bytes]:
                # dulwich's send_pack replaces a diverged remote branch (a teammate's newer publish);
                # git refuses it client-side. So do we, before a byte is sent.
                old = refs.get(target)
                if old and old != local and not (old in repo.object_store and can_fast_forward(repo, old, local)):
                    raise _Diverged(s(old))
                return {target: local}

            def pack(have: Any, want: Any, *, ofs_delta: bool = False, progress: Any = None) -> Any:
                return repo.generate_pack_data(set(have), set(want), progress=progress, ofs_delta=ofs_delta)

            try:
                result = self._wire(step, location, auth, lambda: client.send_pack(b(path), update_refs, pack))
            except _Diverged:
                return PushReport(PushOutcome.REJECTED, {
                    "git_args": step,
                    "stderr": f" ! [rejected]        HEAD -> {s(target[len(HEADS):])} (fetch first)"})
            refused = (getattr(result, "ref_status", None) or {}).get(target)
            if refused:
                text = f" ! [remote rejected] HEAD -> {s(target[len(HEADS):])} ({refused})"
                # MUTATION: test a hand-kept tuple here again and
                # test_a_push_github_refuses_with_cannot_lock_ref_reads_as_a_lost_race reddens on this backend.
                if _push_was_rejected(refused):
                    return PushReport(PushOutcome.REJECTED, {"git_args": step, "stderr": text})
                raise failure(step, text)
            repo.refs[REMOTES + b"origin/" + target[len(HEADS):]] = local
            if set_upstream or branch is not None:
                section = (b"branch", head_ref[len(HEADS):])
                config.set(section, b"remote", b"origin")
                config.set(section, b"merge", target)
                config.write_to_path()
        return PushReport(PushOutcome.PUSHED)
