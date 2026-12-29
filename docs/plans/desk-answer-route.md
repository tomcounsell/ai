# Someone's desk: answer route per desk, and a readable sheet (task 4831c69a)

A bug fix: one commit with its test. This page exists only because the
plan stage needs one.

## The defect

- `core/desk.py:609` `REPLY = "Reply to Valor in our chat"` fills every
  "Answer here" cell that has no link (lines 497 and 601). Some people have
  no chat with Valor. Observed 2026-12-29: a client's person answers their
  desk by email to valor@yuda.me with Tom in Cc, as Tom decided that day.
  Valor set the cells by hand. The watch's next rewrite (`keep` →
  `write_desk`) puts the chat text back.
- `open_desk` and `write_desk` leave the tab unformatted: narrow columns,
  no wrap, a plain header. Text is clipped. Tom asked whether it renders.

## The fix

1. **Route as its own fact.** The route is stored as a live fact of kind
   `desk-answer` about the person, and its claim is the text. The `desk`
   fact's claim stays exactly the Sheet id. The watch on every Mac runs
   the old `desks()` until this lands, and that code uses the whole claim
   as the id, so a two-line claim would break `keep` for every desk.
   `desks()` reads both kinds in each spec of the client group and returns
   `(who, sheet, group, route)`. The route is the latest `since` among the
   person's `desk-answer` facts in the group, else `REPLY`. Taking the
   latest means no project's order can revert it. `keep` passes it as
   `asks(..., reply=route)`, which uses it where it used `REPLY`.
2. **Setting it.** `open_desk(..., answer=None)` and the CLI `desk open
   --answer TEXT` write the `desk-answer` fact in each of the client's
   projects the person is in, on a new desk and also on an existing one.
   Today the early return at core/desk.py:1059-1061 drops it. If a
   different live `desk-answer` fact exists in a project, it is superseded,
   not added beside. The `toms-desk` skill's "Open it" names `--answer`.
3. **Formatting by the writer.** `write_desk`, whenever it writes values,
   resolves the tab's sheetId by PERSON_TAB's title
   (`spreadsheets.get`, fields `sheets.properties`). The client's sheet may
   not be one `open_desk` made, so sheetId 0 is not assumed. It then sends one
   `batchUpdate`: widths A 260, B 420, C 300, D–E 95, F 220 px; wrap and
   top-align on A:F; a bold header on grey, frozen; then
   `autoResizeDimensions` on the rows, after the values. `open_desk` gets
   it through its `write_desk` call, and older desks on their next
   rewrite. The `RAW` values write leaves the format intact.

## The observed case

The build runs the workspace's own code against the live record:
`python -m core desk open --project <the client's project> --person
'<their name>' --folder - --answer 'Reply by email to valor@yuda.me, Tom in Cc'`.
Their desk exists, so this only writes the `desk-answer` facts, which the
old live code ignores. Then `desk rows` for them confirms that each
no-link row reads that text. If the workspace can't reach the live record,
it uses `valor-record fact add --kind desk-answer --about '<their name>'`
in each of the client's projects and says so. It never touches their Sheet or contacts
anyone at the client. After the merge, the first rewrite writes the same
text and format that Valor set by hand.

## Tests (`tests/test_desk.py`)

The fake `Sheets` is extended first. `spreadsheets get` returns a tab
titled `Desk` with a non-zero sheetId, and `spreadsheets batchUpdate`
bodies are recorded. The test at lines 1394-1405 unpacks the new tuple.

- Formatting: when `write_desk` writes, it sends the format batchUpdate
  for the resolved sheetId (each width, wrap/top, bold frozen header,
  autoResize after the values). With nothing changed, it sends neither.
- New desk: `open_desk(..., answer=X)` records `desk-answer` X in each of
  the client's projects. The `desk` claim is still the bare id. `keep`
  writes X in Answer here on a post wait with no link and on a held
  question with no http source; a linked row keeps its link.
- Existing desk across two projects of one client: `desk open --answer Y`
  on a live desk supersedes X with Y in both projects, and `desks()`
  returns Y.
- A desk with no `desk-answer` fact still shows `REPLY` (line 1341
  stands).
- The CLI parser accepts `desk open --answer`.

## Out of scope

Tom's own laptop tab. Any check, guard or validator; none is added.
Suite: `uv run pytest -q -n auto` under 5 minutes, as before.
