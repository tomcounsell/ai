// The WhatsApp bridge's child: Valor's own WhatsApp account as a linked
// device, through Baileys, speaking JSON-RPC 2.0 one object a line on
// stdin and stdout (bridges/rpc.py). Governed by docs/bridges/whatsapp.md.
//
//   node wa.mjs run  --auth DIR             the bridge's child
//   node wa.mjs pair --auth DIR --phone N   link the device; prints the code
//                    [--qr PNG]             and writes each QR to PNG
//
// Practice taken from NousResearch/hermes-agent (MIT), commit 4519129,
// scripts/whatsapp-bridge/: the socket options (bridge.js:488-505), the
// reconnect delays and 405 handling (bridge_helpers.js:807-820), the Web
// version fetch (bridge_helpers.js:841-893), the decrypt-failure count
// (session_health.js), the voice-note send (bridge.js:1132-1159), and
// sends one at a time, 300 ms apart (bridge.js:180-240).
//
// The child decides nothing about who is read: every content message goes
// to the bridge, which drops what this Mac does not own before asking for
// its media. It logs nothing but states and counts: Baileys's logger is
// silent, and no message text, jid or key is written to stderr.

import "./stdio.mjs";
import { createHash } from "node:crypto";
import { mkdir, rename, writeFile } from "node:fs/promises";
import { existsSync } from "node:fs";
import path from "node:path";
import readline from "node:readline";
import pino from "pino";
import { linked } from "./linked.mjs";
import makeWASocket, {
  DisconnectReason,
  downloadMediaMessage,
  fetchLatestWaWebVersion,
  isJidGroup,
  isLidUser,
  jidNormalizedUser,
  makeCacheableSignalKeyStore,
  normalizeMessageContent,
  useMultiFileAuthState,
} from "@whiskeysockets/baileys";

const args = Object.fromEntries(
  process.argv.slice(3).reduce((acc, a, i, all) => (a.startsWith("--") ? [...acc, [a.slice(2), all[i + 1]]] : acc), []),
);
const MODE = process.argv[2];
const AUTH = args.auth;
const logger = pino({ level: "silent" });
const KEEP = 512; // messages kept for media and quoting (Hermes keeps 512)
const GAP_MS = 300; // between sends (Hermes's chunk delay)
const FAILING_AFTER = 5; // distinct decrypt failures with no success (session_health.js)

const say = (obj) => process.stdout.write(JSON.stringify({ jsonrpc: "2.0", ...obj }) + "\n");
const note = (method, params) => say({ method, params });
const show = (line) => process.stdout.write(`${line}\n`); // pair's lines, for the person at the terminal
const log = (line) => process.stderr.write(`whatsapp child: ${line}\n`);

const kept = new Map(); // message id -> WAMessage, the newest KEEP
const acked = new Set(); // ids of Valor's sends the server acknowledged
let sock = null;
let open = false;
let me = { pn: null, lid: null };
let failures = new Set();
let refusedBuilds = 0;

function keep(m) {
  kept.set(m.key.id, m);
  while (kept.size > KEEP) kept.delete(kept.keys().next().value);
}

async function version() {
  // Hermes asks WhatsApp's current Web build and falls back to Baileys's own.
  try {
    const got = await fetchLatestWaWebVersion({ signal: AbortSignal.timeout(15000) });
    return got?.version;
  } catch {
    return undefined;
  }
}

async function connect() {
  const { state, saveCreds } = await useMultiFileAuthState(AUTH);
  const v = await version();
  sock = makeWASocket({
    ...(v ? { version: v } : {}),
    auth: { creds: state.creds, keys: makeCacheableSignalKeyStore(state.keys, logger) },
    logger,
    printQRInTerminal: false,
    browser: ["Valor", "Chrome", "120.0"],
    syncFullHistory: false,
    markOnlineOnConnect: false,
    // Baileys 7 drops retry receipts without it (Hermes, bridge.js:498-504).
    getMessage: async () => ({ conversation: "" }),
  });
  sock.ev.on("creds.update", saveCreds);
  return { sock, state };
}

function reconnectDelay(code) {
  if (code === DisconnectReason.restartRequired) return 1000;
  if (code === 405) return Math.min(5000 * 2 ** refusedBuilds++, 300000);
  return 3000;
}

// -- run ---------------------------------------------------------------------

function content(m) {
  const c = normalizeMessageContent(m.message);
  if (!c) return null;
  const media =
    (c.imageMessage && ["image", c.imageMessage]) ||
    (c.videoMessage && ["video", c.videoMessage]) ||
    (c.audioMessage && ["audio", c.audioMessage]) ||
    (c.documentMessage && ["document", c.documentMessage]) ||
    (c.stickerMessage && ["sticker", c.stickerMessage]) ||
    null;
  const text = c.conversation || c.extendedTextMessage?.text || media?.[1]?.caption || "";
  if (!text && !media) return null; // reactions, edits, revokes, key distribution
  const ctx = c.extendedTextMessage?.contextInfo || media?.[1]?.contextInfo || {};
  const quoted = normalizeMessageContent(ctx.quotedMessage);
  return {
    text,
    mentioned: (ctx.mentionedJid || []).map(jidNormalizedUser),
    quoted_id: ctx.stanzaId || null,
    quoted_text: quoted?.conversation || quoted?.extendedTextMessage?.text || "",
    media: media && {
      kind: media[0],
      mime: media[1].mimetype || "",
      name: media[1].fileName || "",
      bytes: Number(media[1].fileLength || 0),
      ptt: Boolean(media[1].ptt),
    },
  };
}

async function phoneOf(jid, alt) {
  // A LID resolved to its phone form: the message's own alt, else the
  // mapping Baileys keeps (Hermes, whatsapp_identity.py).
  if (!jid || !isLidUser(jid)) return jid && jidNormalizedUser(jid);
  if (alt) return jidNormalizedUser(alt);
  try {
    const pn = await sock.signalRepository.lidMapping.getPNForLID(jid);
    return pn ? jidNormalizedUser(pn) : jidNormalizedUser(jid);
  } catch {
    return jidNormalizedUser(jid);
  }
}

async function upserted({ messages, type }) {
  for (const m of messages) {
    const body = content(m);
    if (!body) continue;
    keep(m);
    const k = m.key;
    const group = isJidGroup(k.remoteJid);
    const chat = group ? k.remoteJid : await phoneOf(k.remoteJid, k.remoteJidAlt);
    const sender = k.fromMe ? me.pn : group ? await phoneOf(k.participant, k.participantAlt) : chat;
    note("message", {
      id: k.id,
      upsert: type,
      chat,
      is_group: group,
      from_me: Boolean(k.fromMe),
      sender,
      push_name: m.pushName || "",
      ts: Number(m.messageTimestamp || 0),
      ...body,
    });
  }
}

async function download({ id, dir }) {
  const m = kept.get(id);
  if (!m) throw rpcError(-32020, "the message is no longer held", { retry_safe: true });
  const data = await downloadMediaMessage(m, "buffer", {}, { logger, reuploadRequest: sock.updateMediaMessage });
  const sha = createHash("sha256").update(data).digest("hex");
  await mkdir(dir, { recursive: true });
  const file = path.join(dir, sha);
  await writeFile(file, data);
  return { path: file, sha256: sha, bytes: data.length };
}

let queue = Promise.resolve();
function send(params) {
  // One send at a time, GAP_MS apart (Hermes, #33360: overlapping sends
  // crossed chats).
  const run = queue.then(() => sendOne(params));
  queue = run.catch(() => {}).then(() => new Promise((r) => setTimeout(r, GAP_MS)));
  return run;
}

async function sendOne({ to, text, file, kind, mime, name, quoted_id, message_id }) {
  if (!open) throw rpcError(-32010, "not connected to WhatsApp", { retry_safe: true });
  let msg;
  if (file === undefined) msg = { text };
  else if (kind === "voice") msg = { audio: { url: file }, mimetype: "audio/ogg; codecs=opus", ptt: true };
  else if (kind === "image") msg = { image: { url: file }, mimetype: mime };
  else if (kind === "video") msg = { video: { url: file }, mimetype: mime };
  else msg = { document: { url: file }, mimetype: mime || "application/octet-stream", fileName: name };
  const quoted = quoted_id ? kept.get(quoted_id) : undefined;
  try {
    const sent = await sock.sendMessage(to, msg, { messageId: message_id, ...(quoted ? { quoted } : {}) });
    if (sent) keep(sent);
    return { id: sent?.key?.id || message_id };
  } catch (e) {
    // Once Baileys has the message, it may have gone.
    throw rpcError(-32001, String(e?.message || e), { retry_safe: false });
  }
}

function rpcError(code, message, data) {
  return Object.assign(new Error(message), { rpc: { code, message, data } });
}

const CALLS = {
  "media.download": download,
  send,
  "sent.seen": async ({ id }) => ({ seen: acked.has(id) }),
};

function serve() {
  const rl = readline.createInterface({ input: process.stdin });
  rl.on("line", async (line) => {
    let req;
    try {
      req = JSON.parse(line);
    } catch {
      return;
    }
    const fn = CALLS[req.method];
    try {
      if (!fn) throw rpcError(-32601, `no method ${req.method}`);
      say({ id: req.id, result: await fn(req.params || {}) });
    } catch (e) {
      say({ id: req.id, error: e.rpc || { code: -32603, message: String(e?.message || e) } });
    }
  });
  rl.on("close", () => process.exit(0));
}

async function run() {
  const { state } = await useMultiFileAuthState(AUTH);
  if (!linked(state.creds)) {
    log("not paired: run `python -m bridges.whatsapp pair --phone <Valor's number>` on this Mac");
    process.exit(78);
  }
  serve();
  const start = async () => {
    const { sock: s } = await connect();
    s.ev.on("messages.upsert", (u) => upserted(u).catch((e) => log(`upsert failed: ${e?.name}`)));
    s.ev.on("messages.update", (updates) => {
      for (const { key, update } of updates) if (key.fromMe && (update.status ?? 0) >= 2) acked.add(key.id);
    });
    s.ev.on("connection.update", ({ connection, lastDisconnect }) => {
      if (connection === "open") {
        open = true;
        refusedBuilds = 0;
        me = { pn: s.user?.id && jidNormalizedUser(s.user.id), lid: s.user?.lid && jidNormalizedUser(s.user.lid) };
        note("state", { state: "open", me });
        log("open");
      }
      if (connection === "close") {
        open = false;
        const code = lastDisconnect?.error?.output?.statusCode;
        if (code === DisconnectReason.loggedOut) {
          note("state", { state: "logged_out", code });
          log("logged out by WhatsApp: the device must be linked again");
          // The creds are dead: set aside, so the next start says "not paired".
          rename(AUTH, `${AUTH}.logged-out-${Date.now()}`).finally(() => process.exit(1));
          return;
        }
        if (code === DisconnectReason.connectionReplaced || code === DisconnectReason.forbidden) {
          note("state", { state: code === 403 ? "forbidden" : "replaced", code });
          log(`closed for good (${code})`);
          process.exit(1);
        }
        const wait = reconnectDelay(code);
        note("state", { state: "reconnecting", code });
        log(`closed (${code}); reconnecting in ${wait} ms`);
        setTimeout(() => start().catch((e) => (log(`reconnect failed: ${e?.name}`), process.exit(1))), wait);
      }
    });
    // A Signal session can fail to decrypt while the socket looks open
    // (Hermes, session_health.js): counted, never logged with ids.
    s.ev.on("messages.upsert", ({ messages }) => {
      for (const m of messages) {
        if (m.messageStubType === 2) failures.add(m.key.id); // CIPHERTEXT: not decrypted
        else if (m.message) failures.clear();
      }
      if (failures.size === FAILING_AFTER) note("state", { state: "session_failing", failures: failures.size });
    });
  };
  await start();
}

// -- pair --------------------------------------------------------------------

async function pair() {
  if (existsSync(path.join(AUTH, "creds.json"))) {
    const { state } = await useMultiFileAuthState(AUTH);
    if (linked(state.creds)) {
      log("already paired");
      process.exit(0);
    }
    // A pairing that did not finish: WhatsApp refuses its keys (401), so start fresh.
    await rename(AUTH, `${AUTH}.unlinked-${Date.now()}`);
  }
  await mkdir(AUTH, { recursive: true, mode: 0o700 });
  const phone = (args.phone || "").replace(/\D/g, "");
  let asked = false;
  const start = async () => {
    const { sock: s } = await connect();
    s.ev.on("connection.update", async ({ connection, lastDisconnect, qr }) => {
      if (qr && args.qr) {
        const QR = await import("qrcode");
        await QR.toFile(args.qr, qr, { width: 512 });
        show(`qr: ${args.qr}`);
      }
      if (qr && phone && !asked) {
        asked = true;
        const code = await s.requestPairingCode(phone);
        show(`code: ${code.slice(0, 4)}-${code.slice(4)}`);
      }
      if (connection === "open") {
        show("paired");
        setTimeout(() => process.exit(0), 3000); // let creds.update land
      }
      if (connection === "close") {
        const code = lastDisconnect?.error?.output?.statusCode;
        if (code === DisconnectReason.restartRequired) start(); // WhatsApp's restart after linking
        else {
          log(`pairing closed (${code})`);
          process.exit(1);
        }
      }
    });
  };
  await start();
  setTimeout(() => (log("pairing timed out"), process.exit(1)), 5 * 60 * 1000);
}

if (!AUTH) {
  log("usage: wa.mjs run|pair --auth DIR [--phone N] [--qr PNG]");
  process.exit(2);
}
await mkdir(AUTH, { recursive: true, mode: 0o700 });
await (MODE === "pair" ? pair() : run());
