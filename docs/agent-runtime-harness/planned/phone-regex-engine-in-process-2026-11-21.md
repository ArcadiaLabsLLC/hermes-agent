# Regular-expression search on an iPhone

Row `RT-PHONE-REGEX-SEARCH-SHIPS-ON-IPHONE` (needs a Mac). How the search works, and that Android has it, is in [04 — the bundled-phone build](../04-boot-and-lifecycle.md).

**Wanted:** an agent on an iPhone searches its project files with a regular expression.

**Today:** the library `crates/project_files_match` compiles for iOS, but it can only be linked on a Mac. No iOS wheel lies in `crates/project_files_match/dist/` and `phone_wheels.lock.json` pins `eternia-project-files-match` for Android only. No phone profile ships the `regex` package. So an iPhone's `search_files` refuses such a pattern in words (`agent_runtime/phone/file_tools.py::_content_matcher`).

**Left, on the Mac:**

1. Build for `aarch64-apple-ios` and `aarch64-apple-ios-sim` with `scripts/native/build_project_files_match.py`, which builds only Android today.
2. Wrap each as a framework. iOS wants every binary in the app to be one; whether that also works for a plain library Python opens with `ctypes.CDLL` is a guess. Read it first, in CPython's own iOS test app on the simulator. Eternia ships no Python on iPhone yet, so the proof is not in Eternia.
3. Pin both wheels in `phone_wheels.lock.json`.

**If a plain library cannot ship on iOS:** the `regex` package is the second step the owner ruled. A ready-made iOS wheel exists outside PyPI, but a phone pin must have the version `uv.lock` has (`scripts/bundles/phone_wheels.py::version_problems`), so the lock would move too. The owner has said for Android that ripgrep's matcher should be made to work rather than replaced; whether that holds for iPhone is still to be asked.
