# The suite's JUnit report empty: the disk was full (task 4a232a8d)

**Case (observed, 2027-01-02 02:08).** The verify run of main at 42e878f7fefd
died in `junitxml`'s `pytest_sessionfinish` with `OSError: [Errno 28] No space
left on device`, so the report file was empty. The home volume now has 3.8 GB
free of 228 GB (98% used), under the kernel's own `LOW_DISK_GB` (20), and
`Kernel.reclaim`/`clear_targets` have nothing left to remove: the remaining task
folders are live, a task's Postgres is 1.5–1.8 GB, and one `-n auto` run writes
~0.5 GB of pytest tmp plus its worker databases. No code at head writes
unbounded data; the run simply met a full disk.

The tail's `rm_rf ... Directory not empty` warnings are a real, small defect:
`tests/test_delegation.py::test_the_command_prints_the_facts_with_no_spec_readable`
makes `tmp_path / "projects"` with mode 0 and never restores it, so pytest can
neither remove that run's folder nor its `garbage-*` copy. Eleven such
`garbage-*` folders have piled up since 2026-12-30. The two sibling tests that
chmod a folder to 0 (`test_private_projects.py:45`, `test_call.py:4221`)
restore it in `finally`.

## Build

1. `tests/test_delegation.py`: the test restores `shut` to `0o700` in a
   `finally`, as its siblings do. A bug fix: commit with the test change.
2. On this Mac, no merge: chmod and remove the leftover mode-0 folders and the
   `garbage-*` folders under `$TMPDIR/pytest-of-valorengels`; `uv cache prune`
   (unused entries only, 8.2 GB cache). Record free GB before and after.

## Tests / evidence

- The changed test passes; after it, `find $TMPDIR/pytest-of-valorengels -perm
  000` finds nothing from the new run, and a second run leaves no new
  `garbage-*` folder and no `rm_rf` warning.
- The full suite, `uv run pytest -q -n auto -p no:cacheprovider
  --junitxml=<file>`, writes a report that `xml.etree` parses; its failures, if
  any, are named against the base run's.

## Out of scope

- Any free-disk check before a suite run, or refusing to run on low disk:
  that is a guard (governance), with no grant.
- A low-disk alert: health's own note says Tom wants none.
- Deleting anything outside the suite's own leftovers and uv's unused cache
  (`~/src`, other projects' caches, `valor-retired`, `valor-blind`): not this
  task's to judge. The Mac stays structurally near full; the delivery says so
  with the largest folders measured, as a product note.
