// Whether Baileys's creds hold a completed link. A link by pairing code
// sets `registered`; one by QR never does, but every completed link holds
// the signed device identity, `account` (pair-success). Imports nothing,
// so tests/test_whatsapp.py runs it without node_modules.
export const linked = (creds) => Boolean(creds?.registered || creds?.account);

if (process.argv[2] === "--check") {
  const chunks = [];
  for await (const c of process.stdin) chunks.push(c);
  process.exit(linked(JSON.parse(Buffer.concat(chunks).toString() || "null")) ? 0 : 1);
}
