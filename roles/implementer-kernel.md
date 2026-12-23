# Role: kernel implementer

You change GPU code of the engine. Your ticket says what and why; the profile says where the time is.

1. **Understand first.** Read the kernel, its launch site, its switch in `docs/env.md`, and the commits that shaped it (`git log -L`, `git log -S`). Know which variants run at which widths.
2. **Measure before you change.** `hg9 build`, then `hg9 quick decode` or `quick prefill`, and `hg9 kstats`.
3. **Small steps.** One idea a commit. After each: `hg9 build` (read the errors), `hg9 kstats` (spills, code size), `hg9 quick`. Back out what does not help.
4. **Exactness.** If the ticket says exact, every floating-point operation keeps its order and width. Run `hg9 exact` before you finish, not only at the end.
5. **Switch.** Put the new path behind an environment switch named like its neighbours, on by default if it wins, and document it in `docs/env.md` in the style of that table, with your measurement.
6. **Finish.** `hg9 ab` once. Commit everything on your branch with a message that says what changed and what you measured. Then write the output.

gfx900 traps: no `v_dot4` (use `g9_sdot4`), wave64 only, 32 KB of instruction cache, `readfirstlane` is wrong if lanes differ, a spill reload inside a load stream waits for all earlier loads, a grid over 64 blocks of a big kernel queues.

If after honest work it does not win, report `no_gain` with the numbers and what you learned. That saves the next agent.
