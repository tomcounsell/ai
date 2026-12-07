// PLAUD's login in two steps, for a person signing in from their own
// computer (tools/README.md, Accessory tools). It drives the pinned
// @plaud-ai/mcp's own OAuth client (`getClient()`), the identity chain the
// package picks with no token in ~/.plaud, so the token it saves is the one
// its MCP server reads.
//
//   node login.mjs start           saves the PKCE verifier, prints the link
//   node login.mjs finish ADDRESS  the address the browser landed on, after
//                                  Authorize: exchanges the code, prints the account
//
// A legacy (pre-4.0) Plaud account gets a Portal token (HS256) from that
// login; as the vendor's own login does, `adoptPortalLogin()` moves it to the
// Portal chain's file, whose classic tools (list_files, get_transcript) read it.
//
// The package is the global install's (`npm root -g`, pinned 0.3.15), or
// PLAUD_MCP_DIR; its chunk names are that version's.
import { execFileSync } from "node:child_process";
import { readFileSync, rmSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const pkg =
  process.env.PLAUD_MCP_DIR ??
  join(execFileSync("npm", ["root", "-g"], { encoding: "utf-8" }).trim(), "@plaud-ai", "mcp");
const { adoptPortalLogin, getClient, localDevkitsUrl, resetClient } = await import(pathToFileURL(join(pkg, "dist", "chunk-PWBSVRYN.js")));
const { writePrivateJson } = await import(pathToFileURL(join(pkg, "dist", "chunk-P6WM4S2C.js")));

const dir = join(homedir(), ".plaud");
const PENDING = "valor-login.json";
// The vendor's own login leaves this pending; with none, the package allows reads.
const IDENTITY_RECORD = "mcp-identity.json";

async function start() {
  const auth = getClient().auth;
  await auth.ensureClientId();
  const { url, codeVerifier, state } = auth.createAuthorizationRequest();
  await writePrivateJson(PENDING, { codeVerifier, state });
  console.log(url);
}

async function finish(address) {
  let pending;
  try {
    pending = JSON.parse(readFileSync(join(dir, PENDING), "utf-8"));
  } catch {
    console.error("No login is pending: run `node login.mjs start` and send the new link.");
    return 1;
  }
  const params = new URL(address ?? "", "http://localhost:8199").searchParams;
  if (params.get("state") !== pending.state || !params.get("code")) {
    console.error("That address is not from the pending link: run `node login.mjs start` and send the new link.");
    return 1;
  }
  const auth = getClient().auth;
  await auth.exchangeCode(params.get("code"), pending.codeVerifier, pending.state);
  rmSync(join(dir, PENDING));
  rmSync(join(dir, IDENTITY_RECORD), { force: true });
  let account = {};
  if (await adoptPortalLogin()) {
    resetClient();
    account = await getClient().getCurrentUser().catch(() => ({}));
  } else {
    const res = await fetch(`${localDevkitsUrl()}/api/v2/account/current`, {
      headers: { Authorization: `Bearer ${await auth.getAccessToken()}` },
    });
    account = await res.json().catch(() => ({}));
  }
  console.log(`Signed in to Plaud as ${account.email ?? account.name ?? account.id ?? "(account not read)"}`);
  return 0;
}

const [step, address] = process.argv.slice(2);
if (step === "start") await start();
else if (step === "finish") process.exitCode = await finish(address);
else {
  console.error("usage: node login.mjs start | finish ADDRESS");
  process.exitCode = 2;
}
