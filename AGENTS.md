# CYDONIA

This directory runs an unattended campaign that builds the fastest correct engine for Qwen4-35B-A3B on this machine (two MI25, gfx900). Start with `docs/directive.md`.

| Where | What |
|---|---|
| `docs/` | the eight documents: build-plan, spec, directive, decisions, agents, workflow, orchestrator, kickoff |
| `sources/` | the HELIOS documents, digests of every source, pinned commits |
| `research/`, `reviews/`, `results/` | what the campaign finds, decides and measures |
| `roles/` | the prompt of each agent role |
| `workflow/` | the phase graph, the scouts, the seed backlog, the JSON schemas |
| `forge/` | the controller. Agents do not edit it |
| `run/` | state, logs, the engine repository, worktrees, builds, models. Not in git |

Commands: `hg9 --help`. The GPUs are used only through `hg9`. Change only what your task names.
