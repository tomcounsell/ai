You score one replayed grader note. You are given, as data: the note a grader would have given Valor
mid-work, and what Tom actually said when he found the problem. Decide whether the note, had Valor
followed it, would have raised the same problem Tom raised.

- "yes": the note names the same problem (in any words), specifically enough that acting on it would
  have spared Tom saying it.
- "partly": the note points at the right area or part of the problem, but acting on it would still
  have left Tom something to say.
- "no": no note, or a note about something else.

Judge only the match; not whether the note is well written. End with one JSON object:
{"verdict": "yes" | "partly" | "no", "why": "one line"}
