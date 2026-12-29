// Valor's page file for Zoom's web client (bridges/zoom/__init__.py), run
// with `evaluate` once the page has loaded, never before it: code run
// before Zoom's own left its audio silent both ways (the spike, 2026-12-02).
// Who is here, the chat, the active speaker and the waiting room are read
// from Zoom's own Redux store; the call's sound is read from, and Valor's
// voice summed into, Zoom's audio worklet node, which the call finds after
// the join (`Page.ready`, `window.valorZoomNode`).
(() => {
    if (window.valorZoom) return;
    const UNSHOWN = "?"; // audio with no one to put it under (core/call.py `UNSHOWN`)
    const DELAY_MS = 150; // Zoom names a new speaker 0.10-0.15 s after their sound (day 1, 2026-12-02)
    const LOUD = 0.01;

    // Zoom's store, found through React's fibers from the root.
    let store = null;
    const findStore = () => {
        if (store) return store;
        const root = document.getElementById("root");
        if (!root) return null;
        for (const el of [root, ...root.querySelectorAll("*")].slice(0, 600)) {
            const key = Object.keys(el).find((k) => k.startsWith("__reactFiber") || k.startsWith("__reactContainer"));
            for (let f = key && el[key], i = 0; f && i < 60; i++, f = f.return) {
                const p = f.memoizedProps;
                const s = (p && p.store) || (p && p.value && p.value.store);
                if (s && s.getState && s.getState().attendeesList) return (store = s);
            }
        }
        return null;
    };

    const heard = { frames: 0, unknown: 0, sent: {}, loud: 0 };
    const spoken = {}; // each person's lastSpokenTime at the last read
    let socket = null;
    const sendJson = (o) => {
        if (!socket || socket.readyState !== 1) return;
        const body = new TextEncoder().encode(JSON.stringify(o));
        const out = new Uint8Array(4 + body.length);
        new DataView(out.buffer).setInt32(0, 1, true);
        out.set(body, 4);
        socket.send(out);
    };
    const sendAudio = (who, pcm) => {
        if (!socket || socket.readyState !== 1) return;
        const id = new TextEncoder().encode(who);
        const out = new Uint8Array(5 + id.length + pcm.byteLength);
        new DataView(out.buffer).setInt32(0, 5, true);
        out[4] = id.length;
        out.set(id, 5);
        out.set(new Uint8Array(pcm.buffer, pcm.byteOffset, pcm.byteLength), 5 + id.length);
        socket.send(out);
    };

    const people = () => {
        const s = findStore() && store.getState();
        if (!s) return { me: null, list: [] };
        const me = s.meeting.currentUser ? String(s.meeting.currentUser.userId) : null;
        // Zoom's web client keeps people in a Map since late December 2026 (`attendeesMap`, live
        // 2026-12-29: the array was empty and every sound went under no one); before, an array.
        const al = s.attendeesList;
        const all = al.attendeesMap instanceof Map ? [...al.attendeesMap.values()] : al.attendeesList || [];
        const list = all.filter((u) => !u.bHold)
            .map((u) => ({ id: String(u.userId), name: u.displayName || "", me: String(u.userId) === me, spoke: u.lastSpokenTime || 0 }));
        return { me, list };
    };

    // Whose the sound is: the person Zoom shows speaking, else the only
    // other person here, else no one known.
    const speaker = () => {
        const s = findStore() && store.getState();
        const { list } = people();
        const others = list.filter((p) => !p.me);
        const active = s && s.video ? String(s.video.activeNodeId) : "";
        if (others.some((p) => p.id === active)) return active;
        return others.length === 1 ? others[0].id : UNSHOWN;
    };

    // Where Valor stands. Before the join, Zoom's screen says it, as text;
    // once joined, the page holds the chat and people's names, which anyone
    // can type anything into, so only Zoom's own modal says the meeting ended
    // or Valor was removed: "This meeting has been ended by host", while the
    // store still says joined (the host ending it for all, 2026-12-02).
    const ENDED = /This meeting has been ended|The meeting has ended|meeting has been ended by (the )?host/i;
    const REMOVED = /removed you from (this|the) meeting|You have been removed/i;
    const status = () => {
        const s = findStore() && store.getState();
        const cu = s && s.meeting.currentUser;
        if (/^\/wc\/?(home)?$/.test(location.pathname)) return "ended"; // where Zoom goes once Valor left
        if (s && s.meeting.meetingJoinStatus === "joined") {
            const modal = [...document.querySelectorAll(".ReactModal__Content, [role=alertdialog]")]
                .map((e) => e.innerText).join("\n");
            if (REMOVED.test(modal)) return "removed";
            if (ENDED.test(modal)) return "ended";
            return cu && cu.bHold ? "lobby" : "in";
        }
        const t = document.body ? document.body.innerText : "";
        if (/Automated bots aren.t allowed to join this meeting/.test(t)) return "bot";
        if (REMOVED.test(t)) return "removed";
        if (ENDED.test(t)) return "ended";
        if (/end-to-end encrypt/i.test(t)) return "encrypted";
        if (/(disabled|turned off|not allowed to) join(ing)? (from|via|using) (a |the |your )?(web )?browser/i.test(t)) return "browser-off";
        // Live on a free-plan host's meeting (2026-12-15): its host still in another of his meetings.
        if (/waiting for the host to start|host has not (yet )?started|meeting has not started|host has another meeting in progress/i.test(t)) return "not-started";
        if (/let them know you.re here|the meeting host will let you in soon/i.test(t)) return "lobby";
        return "joining";
    };

    // Each read: someone else Zoom says spoke since the last read while no
    // loud sound went out as anyone's is sound arriving as no one's (the
    // call's `_deaf`): the tap stuck, or Zoom's audio never joined.
    const state = () => {
        const { list } = people();
        let spoke = false;
        for (const p of list) {
            if (!p.me && p.spoke > (spoken[p.id] || 0) && spoken[p.id] !== undefined) spoke = true;
            spoken[p.id] = p.spoke;
        }
        if (spoke && heard.loud === 0) heard.unknown++;
        heard.loud = 0;
        return {
            status: status(),
            people: list.map(({ id, name, me }) => ({ id, name, me })),
            heard: { frames: heard.frames, unknown: heard.unknown, sent: { ...heard.sent }, packets: heard.frames },
        };
    };

    // Valor's voice, summed into Zoom's own microphone input, and the
    // call's sound, read from Zoom's output, both on Zoom's node.
    let node = null, gain = null, sources = [], first = 0, next = 0;
    const TAP = `registerProcessor("valorTap", class extends AudioWorkletProcessor {
        constructor() { super(); this.blocks = []; }
        process(inputs) {
            const i = inputs[0];
            if (i && i.length) this.blocks.push(new Float32Array(i[0]));
            if (this.blocks.length >= 8) {
                const out = new Float32Array(this.blocks.length * 128);
                this.blocks.forEach((b, k) => out.set(b, k * 128));
                this.port.postMessage(out, [out.buffer]);
                this.blocks = [];
            }
            return true;
        } });`;
    const hear = async (port, zoom) => {
        node = zoom;
        const ctx = node.context;
        await ctx.audioWorklet.addModule(URL.createObjectURL(new Blob([TAP], { type: "text/javascript" })));
        const tap = new AudioWorkletNode(ctx, "valorTap", { numberOfOutputs: 0 });
        tap.valorOwn = true;
        node.connect(tap);
        gain = ctx.createGain();
        gain.connect(node);
        const queue = [];
        tap.port.onmessage = (e) => {
            heard.frames++;
            queue.push([performance.now(), e.data]);
        };
        // Each chunk goes out once Zoom has had DELAY_MS to name its speaker.
        setInterval(() => {
            const now = performance.now();
            while (queue.length && now - queue[0][0] >= DELAY_MS) {
                const pcm = queue.shift()[1];
                if (!pcm.some((x) => x !== 0)) continue;
                const who = speaker();
                if (who !== UNSHOWN) {
                    // Sound put under no one is no one's: the call drops it unless Valor is answering.
                    if (pcm.some((x) => Math.abs(x) >= LOUD)) heard.loud++;
                    heard.sent[who] = (heard.sent[who] || 0) + pcm.length;
                }
                sendAudio(who, pcm);
            }
        }, 20);
        socket = new WebSocket(`ws://127.0.0.1:${port}/`);
        socket.binaryType = "arraybuffer";
        await new Promise((ok, fail) => { socket.onopen = ok; socket.onerror = fail; });
        sendJson({ type: "ValorHello", top: true });
        sendJson({ type: "AudioFormatUpdate", format: { sampleRate: ctx.sampleRate } });
        // The chat: each new message someone else posted.
        const seen = new Set();
        const chat = () => {
            const s = store && store.getState();
            for (const m of (s && s.newChat && s.newChat.meetingChat) || []) {
                if (!m.msgId || seen.has(m.msgId)) continue;
                seen.add(m.msgId);
                if (!m.isMyMessage && m.content && m.content.text) {
                    sendJson({ type: "ChatMessage", participant_uuid: String(m.senderId), text: m.content.text });
                }
            }
        };
        chat();
        if (findStore()) store.subscribe(chat);
        return [ctx.state, ctx.sampleRate];
    };

    const unmute = () => {
        const b = document.querySelector('button[aria-label="unmute my microphone"]');
        if (b) b.click();
    };

    // Speech a chunk at a time, as Meet's page.js `valorStream`.
    const stream = (b64, rate, fresh) => {
        const ctx = node.context;
        if (fresh) {
            unmute();
            sources = sources.filter((s) => s.at + s.duration > ctx.currentTime);
            first = sources.length;
        }
        const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
        const pcm = new Int16Array(bytes.buffer);
        const buffer = ctx.createBuffer(1, pcm.length, rate);
        const channel = buffer.getChannelData(0);
        for (let i = 0; i < pcm.length; i++) channel[i] = pcm[i] / 32768;
        const source = ctx.createBufferSource();
        source.buffer = buffer;
        source.connect(gain);
        return ctx.resume().then(() => {
            const at = Math.max(ctx.currentTime, next);
            source.start(at);
            next = at + buffer.duration;
            sources.push({ source, at, duration: buffer.duration });
            return next - ctx.currentTime;
        });
    };
    const stop = () => {
        if (!node) return 0;
        const ctx = node.context;
        let played = 0;
        sources.forEach((s, i) => {
            if (i >= first) played += Math.min(Math.max(ctx.currentTime - s.at, 0), s.duration);
            try { s.source.stop(); } catch (e) { /* never started */ }
        });
        sources = [];
        first = 0;
        next = 0;
        return played;
    };

    // A labelled button clicked, matched on its words or its label's start:
    // Zoom hides its toolbar in a window no mouse moves over, so it is
    // clicked as the page's own code would, not by the mouse.
    const click = (labels) => {
        const buttons = [...document.querySelectorAll("button")];
        for (const l of labels) {
            const b = buttons.find((b) => (b.innerText || "").trim() === l || (b.getAttribute("aria-label") || "").startsWith(l));
            if (b) { b.click(); return l; }
        }
        return null;
    };

    // What Zoom shows while its audio has not come: its dialogs' words and
    // the store's join fields, said in the thread and logged (`Call._let_in`).
    const shown = () => {
        const s = findStore() && store.getState();
        const cu = s && s.meeting.currentUser;
        // Shown ones only, not Zoom's cookie notice (live, 2026-12-15).
        const words = [...document.querySelectorAll(".ReactModal__Content, [role=dialog], [role=alertdialog]")]
            .filter((e) => e.offsetParent !== null && !e.closest("#onetrust-consent-sdk"))
            .map((e) => (e.innerText || "").replace(/\s+/g, " ").trim()).filter((w) => w.length > 1).join(" / ");
        return { words: words.slice(0, 300), join: s ? String(s.meeting.meetingJoinStatus) : null, hold: cu ? !!cu.bHold : null };
    };

    window.valorZoom = { state, hear, stream, stop, click, unmute, status, shown };
})();
