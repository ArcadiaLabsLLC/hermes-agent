# Keep Linux sandbox working directories absolute on Windows hosts

Note for an upstream fix, not sent: upstream pull requests wait for the owner's word (`FH-UPSTREAM-PRS-REBASE-V0231`).
The defect is in upstream's own files; the fork carries only strict Windows markers for the cases it breaks
(`tests/_downstream/id_markers/upstream_reds.py::_HOSTED_CWD_REDS`).

## Hosted working directory

On Windows `os.path.isabs("/custom/work")` is false and
`posixpath.isabs("/custom/work")` is true. A hosted terminal starts in the
sandbox home despite the explicit override. Resolving `../escape.txt` against
`/srv/app` yields `/escape.txt` instead of `/srv/escape.txt`.

In `terminal_backends/config.py`, use `posixpath.isabs(cwd)` for the Linux
container check in `_is_unusable_container_cwd`. Preserve the mounted-host
equality and host-prefix checks, including Windows drives. Review the second
absolute-path check in `terminal_backends/workspace_paths.py` in
`_sentinel_free_abs_cwd` for the same distinction. Apply POSIX semantics only
to sandbox paths. Local anchors still need native absolute-path checks.

## Local expectations

For local tilde expansion, set the test profile using the platform home variable
(`USERPROFILE` on Windows) and assert the Docker host-drive mapping separately.
Use a native join for the local profile’s `notes.txt` expectation. Keep the
hosted assertions in POSIX form.

## Verification

Run `bash scripts/run_tests.sh tests/tools/test_hosted_relative_paths.py tests/tools/test_hosted_tilde_paths.py`
on Windows and Linux. Remove each strict Windows marker when its case passes.
Confirm host paths, mounted directories and relative inputs still fall back,
and the warning for a relative escape still names the resolved sandbox file.
