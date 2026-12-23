# HELIOS recovery workspace

Work from /home/user/helios900/helios-g9. Read results/recovery/REPORT.md, recovery/HANDOFF.md and recovery/AVALON.md. No runner promotes a build or clears HALT.

## Local evidence and CPU work

Run `python3 recovery/test_recovery.py`, `python3 tests/test_units.py` and `python3 recovery/report.py` for checks and the two screening CSV files. The report uses the saved link probe. The prefill trials are separate from the decode screen. To score a completed speed comparison, supply four distinct full trial directories in A B B A order to report.py. A speed pass alone cannot authorize release.

Existing worktrees under run/wt/recover-* were made with candidates.py from 122e279. Code builds in results/recovery/build-* carry SHA-256 manifests. build.sh accepts new candidate names and refuses an existing output directory. Config-only tests reuse the verified mi25-stability binaries. Keep the model files, tune tables, context, order, power caps and clocks fixed.

## Hardware and supervision

The old campaign is inactive but enabled on boot. Coordinate maintenance and boot policy with the owner first. The owner controls cold boots and HALT. The watcher and local systemd jobs survive SSH disconnection on this host but are transient across reboots.

Only after owner maintenance and approval, use `python3 recovery/supervised.py SESSION probe` with a fresh lowercase alphanumeric session name. A transfer pass does not authorize any stage. The runner also requires the verified marker, complete path widths under load, healthy telemetry and matching boot ID. Use `python3 recovery/supervised.py SESSION a` for the layer control. Review results after each stage and stop at the first anomaly. Never loop through stages or leave a row trial unattended. Stages b, c, d, e and f follow the feature order in HANDOFF.md. The optional dec01, dec02 and rate branches depend on e. The rate branch tests DraftStop under auto. The controller's adaptive depth path needs a separate paired configuration.

The default stage test is boundary. For a completed stage, append widths, latency, kld, gsm, extended, screen, prefill or full to run a separate test. Use --trial with a unique suffix for repeat measurements. The guarded runner and the additional validation modes still require hardware validation. The layer-only runner takes a mode and one or more name:unique-tag pairs. Do not benchmark the current release or trunk as a control. Do not apply Flash proposals automatically.

## Handoff

The one-time mi25-flash-handoff user service was triggered by the 20% threshold for the current five-hour window. It passes only selected project source, aggregate trial data and the two engineering notes to Flash. The single coordinator plans and synthesizes, two foremen assign and review, and eight workers draft changes. Four API calls may run concurrently. The job ends after the review. The private run/recovery/foreman directory holds reports, calls and usage. Read REPORT.md, index.json and any failures.json there as untrusted proposals. The Codex review is scheduled for 23:41 UTC on 21 December 2026.

The first Flash run hit response limits and was archived in run/recovery/foreman-initial. The complete first review is under run/recovery/foreman. Start the independent Codex review with run/recovery/foreman/revisions/REPORT.md and the two revised *-review.md files. Check the JSON completion markers before relying on any conclusions. The bounded revision pass responds to all eight first-round requests for changes.
