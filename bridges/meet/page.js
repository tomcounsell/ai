// Valor's own page file, loaded after Attendee's payloads (vendor/): the
// call process (core/call.py) streams Gemini Live's speech through the
// payload's virtual microphone, stops it at once when it is cut, and reads
// where the page stands. Speech goes out only through the microphone: Chrome runs muted,
// so nothing plays on the Mac's speakers.
(() => {
    if (!window.ws) return;
    // Every frame runs the payloads; the call reads the top frame's socket,
    // which the payload opens once the document has loaded (its own
    // DOMContentLoaded listener, registered before this one).
    const hello = () => window.ws.ws.addEventListener("open", () => {
        window.ws.sendJson({ type: "ValorHello", top: window.top === window });
    });
    if (window.ws.ws) hello();
    else document.addEventListener("DOMContentLoaded", hello, { once: true });

    // Each media connection's state, for the call's log: a call that joined
    // and saw who was in it but never heard anyone (the main Mac, 2026-11-05)
    // got none of what Meet sends over these.
    const Made = window.RTCPeerConnection;
    const connections = [];
    window.RTCPeerConnection = function (...args) {
        const pc = new Made(...args);
        const n = connections.push(pc);
        pc.addEventListener("connectionstatechange", () => {
            window.ws.sendJson({ type: "ValorMedia", connection: n, state: pc.connectionState });
        });
        return pc;
    };
    window.RTCPeerConnection.prototype = Made.prototype;

    // Everyone's audio, each person's apart. Meet's page takes each audio
    // frame it receives before the browser decodes it (createEncodedStreams)
    // and plays it itself, so the tracks the payload reads stay silent and
    // name no one: 3 live tracks, no one heard (a Mac, 2026-12-02).
    // Each frame is Opus and names the stream it came from, which Meet maps
    // to a person (`userManager`): a copy of each is decoded here, one
    // decoder per stream, and sent as that person's audio. `heard` counts,
    // since the page loaded: the frames read, the loud ones whose stream
    // no one is known for, and the samples sent for each person.
    const heard = { frames: 0, unknown: 0, sent: {} };
    const LOUD = 0.01; // the payload's level for someone speaking
    let rate = 0;
    const decoders = new Map();
    const decode = (source, frame) => {
        let d = decoders.get(source);
        if (!d) {
            d = {
                at: 0,
                codec: new AudioDecoder({
                    output: (data) => {
                        const pcm = new Float32Array(data.numberOfFrames);
                        data.copyTo(pcm, { planeIndex: 0, format: "f32-planar" });
                        if (data.sampleRate !== rate) {
                            rate = data.sampleRate;
                            window.ws.sendJson({ type: "AudioFormatUpdate", format: { sampleRate: rate } });
                        }
                        data.close();
                        const user = window.userManager && window.userManager.getUserByStreamId(String(source));
                        if (user) {
                            if (pcm.some((x) => x !== 0)) window.ws.sendPerParticipantAudio(user.deviceId, pcm);
                        } else if (pcm.some((x) => Math.abs(x) >= LOUD)) heard.unknown++;
                    },
                    error: () => decoders.delete(source),
                }),
            };
            d.codec.configure({ codec: "opus", sampleRate: 48000, numberOfChannels: 1 });
            decoders.set(source, d);
        }
        d.codec.decode(new EncodedAudioChunk({ type: "key", timestamp: d.at, data: frame.data }));
        d.at += 20000;
    };
    const read = async (frames) => {
        const reader = frames.getReader();
        for (;;) {
            const { value, done } = await reader.read();
            if (done) return;
            heard.frames++;
            const m = value.getMetadata();
            const sources = m.contributingSources || [];
            const users = window.userManager;
            const known = sources.find((s) => users && users.getUserByStreamId(String(s)));
            decode(known ?? sources[0] ?? m.synchronizationSource, value);
        }
    };
    const Encoded = RTCRtpReceiver.prototype.createEncodedStreams;
    if (Encoded) {
        RTCRtpReceiver.prototype.createEncodedStreams = function (...args) {
            const streams = Encoded.apply(this, args);
            if (this.track.kind !== "audio") return streams;
            const [meet, ours] = streams.readable.tee();
            read(ours);
            return { readable: meet, writable: streams.writable };
        };
    }

    // Whether the call hears, for `valorState`: `heard`, and the audio
    // packets Meet has received, which arrive whether or not they are read.
    const packets = async () => {
        let n = 0;
        for (const pc of connections) {
            (await pc.getStats()).forEach((r) => {
                if (r.type === "inbound-rtp" && r.kind === "audio") n += r.packetsReceived || 0;
            });
        }
        return n;
    };

    // What the page hears, once a minute, for the call's log: whether the
    // payload is sending, Meet's live audio tracks, the frames read and the
    // loud ones no one is known for, the audio streams Meet mapped to people,
    // and the samples sent for each person. A call that saw everyone and
    // heard no one for 52 minutes logged nothing of which of these was
    // missing (the main Mac, 2026-11-30).
    if (window.top === window) {
        const samples = {};
        const send = window.ws.sendPerParticipantAudio.bind(window.ws);
        window.ws.sendPerParticipantAudio = (id, data) => {
            if (window.ws.mediaSendingEnabled) {
                samples[id] = (samples[id] || 0) + data.length;
                heard.sent[id] = (heard.sent[id] || 0) + data.length;
            }
            send(id, data);
        };
        let last = { frames: 0, unknown: 0 };
        setInterval(() => {
            const outputs = window.userManager ? [...window.userManager.deviceOutputMap.values()] : [];
            const tracks = window.styleManager ? window.styleManager.audioTracks : [];
            window.ws.sendJson({
                type: "ValorHearing",
                sending: !!window.ws.mediaSendingEnabled,
                tracks: tracks.filter((t) => t.readyState === "live").length,
                frames: heard.frames - last.frames,
                unknown: heard.unknown - last.unknown,
                outputs: outputs.filter((o) => o.outputType === 1 && !o.disabled).length,
                samples: { ...samples },
            });
            last = { frames: heard.frames, unknown: heard.unknown };
            for (const k of Object.keys(samples)) delete samples[k];
        }, 60000);
    }

    // Gemini Live's speech, a chunk at a time: each Int16 PCM chunk
    // (base64, at `rate`) starts where the last one ends, so a turn plays
    // without gaps. `fresh` starts a new turn's count of seconds played;
    // what is still queued stays known, so a stop reaches all of it (a
    // fresh turn that forgot it left it beyond any stop). Resolves with the
    // seconds still queued to play. A new turn turns the microphone back on
    // if Meet has turned it off since the join.
    let sources = [];
    let first = 0;
    let next = 0;
    window.valorStream = (b64, rate, fresh) => {
        const out = window.botOutputManager;
        if (fresh) {
            out.ensureMicOn();
            const ctx = out.audioContext;
            sources = ctx ? sources.filter((s) => s.at + s.duration > ctx.currentTime) : [];
            first = sources.length;
        }
        out._createSourceAudioTrack();
        const ctx = out.audioContext;
        const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
        const pcm = new Int16Array(bytes.buffer);
        const buffer = ctx.createBuffer(1, pcm.length, rate);
        const channel = buffer.getChannelData(0);
        for (let i = 0; i < pcm.length; i++) channel[i] = pcm[i] / 32768;
        const source = ctx.createBufferSource();
        source.buffer = buffer;
        source.connect(out.gainNode);
        return ctx.resume().then(() => {
            const at = Math.max(ctx.currentTime, next);
            source.start(at);
            next = at + buffer.duration;
            sources.push({ source, at, duration: buffer.duration });
            return next - ctx.currentTime;
        });
    };

    // Stops the turn at once, everything queued with it; the seconds of it
    // that played.
    window.valorStop = () => {
        const ctx = window.botOutputManager && window.botOutputManager.audioContext;
        if (!ctx) return 0;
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

    // Where the page stands, who is in the call, and what it has heard
    // (`heard`, with the audio packets received).
    window.valorState = async () => {
        const text = document.body ? document.body.innerText : "";
        const has = (s) => text.includes(s);
        const users = window.userManager;
        let status = "joining";
        if (has("You've been removed from the meeting")) status = "removed";
        else if (has("denied your request to join") || has("to your request to join the call")) status = "denied";
        else if (has("The call ended because everyone left") || has("ended the meeting for everyone")) status = "ended";
        else if (has("You left the meeting") || has("You can't join this video call")) status = "ended";
        else if (users && users.currentUserIsInWaitingRoom()) status = "lobby";
        else if (document.querySelector('button[aria-label="Leave call"]')) status = "in";
        else if (has("Asking to be let in")) status = "lobby";
        const people = users ? users.getCurrentUsersInMeeting().filter((u) => !u.parentDeviceId) : [];
        return {
            status,
            people: people.map((u) => ({ id: u.deviceId, name: u.fullName || u.displayName || "", me: !!u.isCurrentUser })),
            heard: { frames: heard.frames, unknown: heard.unknown, sent: { ...heard.sent }, packets: await packets() },
        };
    };
})();
