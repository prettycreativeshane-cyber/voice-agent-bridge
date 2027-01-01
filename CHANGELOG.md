# Changelog

## 0.1.0 — initial reference

- Added strict, bounded JSON Lines processing and an action/argument allowlist.
- Added process-local request-ID reservation, exact replay and conflicting-request rejection.
- Added separate explicit confirmation and terminal deny states for the fictional note action.
- Added a read-only fictional lookup, synthetic note handler, scripted demo, examples, and stdlib tests covering malformed input, confirmation conflicts, concurrent replay, bounded state, and the actual CLI.
- Documented the demonstration's trust boundary and missing production requirements.
