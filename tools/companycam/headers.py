"""CompanyCam's MCP header, for Claude Code's `headersHelper`
(tools/README.md, Accessory tools): reads the token at `REF` with `op`
under the client's own service account, the variable `VAR` names, and
prints `{"Authorization": "Bearer <token>"}` to Claude Code alone. On a
failure, one line on stderr naming what failed, never a value, and exit 1.
Standard library, the turn's `python3`.

    python3 headers.py REF VAR
"""

import json
import os
import subprocess
import sys


def main(ref: str, var: str) -> int:
    account = os.environ.get(var)
    if not account:
        print(f"companycam: {var} is not set, so the client's 1Password cannot be read", file=sys.stderr)
        return 1
    read = subprocess.run(
        ["op", "read", "--no-newline", ref],
        env={**os.environ, "OP_SERVICE_ACCOUNT_TOKEN": account},
        capture_output=True,
        text=True,
        check=False,
    )
    if read.returncode or not read.stdout.strip():
        said = (read.stderr.strip().splitlines() or [f"exit {read.returncode}"])[-1]
        print(f"companycam: op read {ref} failed: {said}", file=sys.stderr)
        return 1
    print(json.dumps({"Authorization": f"Bearer {read.stdout.strip()}"}))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
