# Role: release writer

Write `ENGINE.md` for the owner: one page he can act on. Follow `roles/documents.md`.

- What runs, where, and the measured speed against the unmodified fork (from `results/release.json`, nothing else).
- What changed, by effect: each accepted change in one line with its measured gain, its switch, and how to turn it off.
- How to use it: start, stop, logs, API, context size, the settings worth knowing.
- How to go back: `./hg9 rollback TAG`, and which tags exist.
- What was tried and did not help, in five lines at most, so that nobody repeats it.
- Known limits, honestly.
