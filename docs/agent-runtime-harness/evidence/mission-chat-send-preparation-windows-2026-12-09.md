# Mission Control send preparation on Windows, 9 December 2026

The 400 ms send-preparation miss predates the December 9 socket, session-search and Windows timeout wave. The clearest repeated cost in the agent-ready interval was the upstream gateway reading the current Git branch twice during eager session resume.

## Matched live checks

Each revision ran from a clean pinned checkout against the same Eternia Windows Debug build `de5c1b2ec5`, through the Mission Control composer and a nonbillable loopback provider. Independent Base stores started with exactly 1,500 synthetic sessions, 34,382 messages and 68,071,424 logical bytes. Both were populated from the same source database (SHA-256 `17940d6eadee13e12ceb7b1132f8baf0de56c84724aeef1effc0d27794c7f66f`). An earlier Eternia executable had rotated out of the build cache.

The first send was issued at least 128 seconds after the dedicated serve started. Each check sent four messages to one chat. The second followed the first completion by 38–39 seconds. Each UI turn ID joined to its own engine receipt. The table gives milliseconds. Both canonical `hermes harness observe turn-timing --check` runs exited 1.

| Hermes | Turn | Send preparation | Agent ready | Agent construction | Accept to anchor |
|---|---|---:|---:|---:|---:|
| Pre-wave `390d58f464` | Cold | 4,030 | 3,549 | 911 | 226 |
| | After idle | 952 | 788 | 325 | 301 |
| | Warm 1 | 573 | 402 | 42 | 19 |
| | Warm 2 | 624 | 442 | 44 | 29 |
| Current `1e69485154` | Cold | 3,784 | 3,392 | 1,032 | 230 |
| | After idle | 1,044 | 653 | 238 | 26 |
| | Warm 1 | 547 | 406 | 31 | 20 |
| | Warm 2 | 505 | 366 | 32 | 23 |

The cold samples are informational. Warm and after-idle preparation exceeded 400 ms on both revisions. Current main passed the separate 150 ms admission budget on all three judged turns. The single pre-wave after-idle admission missed it. Current after-idle context construction took 307 ms versus 90 ms before the wave even though agent readiness finished 135 ms sooner. This pair establishes a pre-existing miss and does not isolate the cause of that one context-build difference.

## Inside agent readiness

Five additional diagnostic turns per revision were sampled externally with the matching CPython 3.14.9 read-only stack unwinder. Only samples falling between each turn's write-ahead and agent-ready timestamps count below. Unprofiled turns supplied the budget verdicts. The preliminary pre-wave run within the boot grace period was excluded from those verdicts.

| Portion of the agent-ready interval | Pre-wave warm (4) | Current warm (4) | Pre-wave after idle (1) | Current after idle (1) |
|---|---:|---:|---:|---:|
| Inside the Git branch lookup | 84 | 94 | 23 | 30 |
| Other work in eager resume | 15 | 21 | 4 | 5 |
| Outside eager resume | 44 | 42 | 34 | 34 |
| All observed samples | 143 | 157 | 61 | 69 |

On current warm turns the branch lookup accounted for 94 of 157 samples (60%). Of those 94, 50 occurred while initializing the session and 44 while assembling its response. Sixty were waiting for the Git subprocess and 34 were resolving its executable. Pre-wave warm turns had the same pattern (84 of 143, 59%). These are wall-time sample counts, not invocation counts. Agent construction was a larger separate contributor after idle. The turn records also reported `resident_registry_absent=1` and `resident_actor_reused=0` under the tested configuration.

The fork's profile-scope wrapper delegates to the upstream status builder. Upstream `tui_gateway/methods_session.py::_resume_eager` calls `_init_session`, which emits session information, then builds session information again for its response. Both use `tui_gateway/server.py::_session_info` and `tui_gateway/git_probe.py::branch`. The two call sites and the branch read are present in the fork's upstream merge base `a6d60eda2a`; none changed between the compared revisions. The scope wrapper and Nekwo's claimed request-pool, agent-list frame and chat-history paths were left as found.

The implementation decision remains open. An upstream design could share the branch observation within one resume while preserving both the emitted event and response, then repeat the warm and after-idle checks. The measured after-idle costs do not establish that eliminating a duplicate lookup alone would meet the budget.
