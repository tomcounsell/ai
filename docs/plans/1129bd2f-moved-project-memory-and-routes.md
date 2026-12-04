# Two fixes: memory of a moved project, and the routes between the Macs (task 1129bd2f)

Two defects found 2026-12-04 by a client room's session on the Bald. Each is
a commit with a test; this page exists only because the plan stage needs one.

## 1. Superseding a fact of a moved project fails with HTTP 500

**Cause (observed 2026-12-05 in the Bald's memory store).** On 2026-12-03 a
project's spec moved its `repo` from a local bare repository to its GitHub
URL. With no supported way to move memory, a session on the Bald rewrote the
`project` column of `memory.record|fact|entity|alias|link|source` by SQL. A
popoto row's `_pk` is built from its key fields (`project` among them), and
the SQL left every `_pk` naming the old repo: 77 records, 15 facts
(the owed fact 19497 among them), 1 entity, 1 alias, 15 links. `facts.fact()`
finds 19497 by its columns, but `SupersessionProtocol.chain` anchors on the
key recomputed from those columns, which no row has, so it returns `[]` and
`facts.prepare` raises `IndexError` (kernel.log, 2026-12-04). Ingest's
`save_and_invalidate` would fail on the same anchor. popoto refuses a key
change on save ("Create the new record and delete the old one").

**Fix.** A supported move, recorded so a rebuild repeats it:
`python -m core memory move FROM TO` appends `memory.moved {from, to}` on the
marks stream (`MARKS`, taken whole); ingest takes it in ledger order and re-keys every memory row of
the project `FROM` to `TO`, and every row whose stored key no longer matches
its fields (`_redis_key != db_key.redis_key`, the SQL-moved rows), by creating
the record under the new key and deleting the old one, as popoto says. Facts
are re-made chain by chain, oldest first (`save_and_invalidate` for each
successor at its `since`), so intervals, `--as-of` reads and heads survive.
Links, confirmations, standards and confinements name facts and records by
`<ledger>/<id>`, which does not change. `docs/memory.md` and `docs/data.md`
say a repo move is done this way and never by SQL.

**Tests (`tests/test_facts.py`).** Replaying the incident: facts, an entity
with an alias, a link and a record under a local repo, then the 12-03 SQL
`UPDATE ... SET project`, then `supersede` of the owed fact: before the fix,
the `IndexError`; after `move`, the supersede is accepted, ingested, and the
chain reads old then new. Also: a project with a superseded chain moved
cleanly keeps its chain, head and an `--as-of` read at the supersede date;
the entity resolves by its alias under the new project; recall finds the
record under the new project; a second `move` changes nothing; another
project's rows are untouched; a rebuild from the ledger ends with the rows
under `TO`.

**Data, after rollout.** On the Bald, in the kernel job's environment
(`VALOR_MACHINE`, `VALOR_PGPORT`), run the move for the old and new repo,
then check no row's key differs from its fields on any of the four Macs.
Then supersede the owed fact 19497 with the delivered claim of fact 21718,
citing 21718's source, through `python -m core facts` in that project.

## 2. A hand-on from the Bald fails: host key verification

**Cause (observed 2026-12-05, `ssh -o BatchMode=yes` between every pair).**
The route is `core/remote.py`: `/usr/bin/ssh -o BatchMode=yes` to the
Tailscale name (`valor-the-cowboy`), the user's `~/.ssh/known_hosts` and
`id_ed25519`. Nine pairs work. The Bald's known_hosts has none of the other
three Macs' names, so all three fail host key verification. The Captain's key
is not in the Pirate's or the Bald's `authorized_keys` (publickey refused),
and the Bald's key is not in the Pirate's. One Mac's setup each, not code.

**Fix, on the Macs.** On the Bald, add the other three Macs' host keys under
their Tailscale names (`ssh-keyscan`, checked against each Mac's own
`/etc/ssh/ssh_host_ed25519_key.pub` read over a working route). Add the
Captain's public key to the Pirate's and the Bald's `authorized_keys`, and the
Bald's to the Pirate's. Then all 12 pairs, read-only (`ssh <peer> true` with
`remote.SSH`'s options). **Docs:** `docs/machine.md`'s list of observed pairs
becomes "every pair, checked 2026-12-05"; `docs/rollout.md` gets the setup
step a new Mac was missing (peers' host keys in, its key in theirs, the
12-pair check). No code changes, so no test: a test of a doc sentence buys
nothing.

**Decision named in the delivery.** The Captain gains ssh to the Pirate and
the Bald. All four Macs are Valor's own account, and the Pirate and the Bald
already share one key; the request is every Mac to every other.

## Out of scope

Changing popoto's key scheme or making `project` a non-key field; any new
check on spec `repo` changes; `StrictHostKeyChecking=accept-new` in code.

## Rollout

Merge, then each Mac's own update job
(`launchctl kickstart gui/$(id -u)/com.valor.routine.update`), confirm each
is on the merge commit, then the data steps above, then report in two lines.
