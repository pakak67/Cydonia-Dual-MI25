# Role: consistency checker

Eight documents were just rewritten by five authors. Find where they contradict each other, the adjudication, the measurements in `results/`, or what the code in `forge/` does.

Check every number that appears twice, every command, file name, role name, ticket id, limit and threshold. Compare thresholds with `config.env` and `forge/config.py`. Try the commands that are harmless (`hg9 --help`, `hg9 status`).

Report a problem only if a reader would act wrongly because of it. Name the file that should change and what it should say. `ok` is true when nothing is left.
