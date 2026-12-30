import http from "node:http";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PORT = Number(process.env.STREAM_DECK_PORT || 4457);
const HOST = "0.0.0.0";
const OBS_WS_URL = process.env.OBS_WS_URL || "ws://127.0.0.1:4455";
const NP_WS_URL = process.env.NOW_PLAYING_WS_URL || "ws://127.0.0.1:4456/ws";
const STATE_FILE = path.join(__dirname, "local-state.json");
const PID_FILE = path.join(__dirname, "bridge.pid");
const PUBLIC_INDEX = path.join(__dirname, "public", "index.html");
const LOGO_FILE = path.resolve(__dirname, "..", "overlays", "assets", "emperor-logo.png");
const WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11";

const DEFAULT_LOCAL_STATE = {
  topic: { tag: "NGOBROL", text: "", visible: false },
  presets: [
    { tag: "NGOBROL", text: "Ngobrol Santai Bareng Chat" },
    { tag: "CODING", text: "Live Coding & Automasi" },
    { tag: "PLAYING", text: "Main Santai Hari Ini" },
    { tag: "TOPIC", text: "Q&A Bareng Emperor Penguin" },
  ],
  takoControlUrl: "https://tako.id/overlay-control/YOUR_TAKO_OVERLAY_KEY",
};

const AUDIO_ORDER = [
  "Mic",
  "Apple Music",
  "Song Share",
  "Alert & Mediashare",
  "Brave Browser",
  "Discord",
  "Valorant",
  "PUBG",
  "R6",
  "CS2",
];

function getLanIp() {
  const ifaces = os.networkInterfaces();
  for (const name of Object.keys(ifaces)) {
    if (/loopback|vethernet|wsl|virtual/i.test(name)) continue;
    for (const info of ifaces[name] || []) {
      if (info.family === "IPv4" && !info.internal && !info.address.startsWith("169.254.")) {
        return info.address;
      }
    }
  }
  return "127.0.0.1";
}

function loadLocalState() {
  try {
    if (fs.existsSync(STATE_FILE)) {
      const parsed = JSON.parse(fs.readFileSync(STATE_FILE, "utf8"));
      return {
        topic: {
          tag: String(parsed?.topic?.tag || "NGOBROL").toUpperCase(),
          text: String(parsed?.topic?.text || ""),
          visible: Boolean(parsed?.topic?.visible),
        },
        presets: Array.isArray(parsed?.presets) && parsed.presets.length ? parsed.presets : DEFAULT_LOCAL_STATE.presets,
        takoControlUrl: String(parsed?.takoControlUrl || DEFAULT_LOCAL_STATE.takoControlUrl),
      };
    }
  } catch {}
  return structuredClone(DEFAULT_LOCAL_STATE);
}

function saveLocalState(localState) {
  try {
    fs.writeFileSync(STATE_FILE, JSON.stringify(localState, null, 2), "utf8");
  } catch {}
}

function encodeWsFrame(opcode, payloadBuf = Buffer.alloc(0)) {
  const n = payloadBuf.length;
  let header;
  if (n < 126) {
    header = Buffer.alloc(2);
    header[0] = 0x80 | (opcode & 0x0f);
    header[1] = n;
  } else if (n < 65536) {
    header = Buffer.alloc(4);
    header[0] = 0x80 | (opcode & 0x0f);
    header[1] = 126;
    header.writeUInt16BE(n, 2);
  } else {
    header = Buffer.alloc(10);
    header[0] = 0x80 | (opcode & 0x0f);
    header[1] = 127;
    header.writeBigUInt64BE(BigInt(n), 2);
  }
  return Buffer.concat([header, payloadBuf]);
}

function parseWsFrames(buffer) {
  const frames = [];
  let offset = 0;
  while (offset + 2 <= buffer.length) {
    const b0 = buffer[offset];
    const b1 = buffer[offset + 1];
    const opcode = b0 & 0x0f;
    const masked = (b1 & 0x80) !== 0;
    let len = b1 & 0x7f;
    let pos = offset + 2;
    if (len === 126) {
      if (pos + 2 > buffer.length) break;
      len = buffer.readUInt16BE(pos);
      pos += 2;
    } else if (len === 127) {
      if (pos + 8 > buffer.length) break;
      len = Number(buffer.readBigUInt64BE(pos));
      pos += 8;
    }
    if (len > 65536) break;
    const maskLen = masked ? 4 : 0;
    if (pos + maskLen + len > buffer.length) break;
    const mask = masked ? buffer.subarray(pos, pos + 4) : null;
    pos += maskLen;
    const payload = Buffer.from(buffer.subarray(pos, pos + len));
    if (masked && mask) {
      for (let i = 0; i < payload.length; i++) payload[i] ^= mask[i & 3];
    }
    frames.push({ opcode, payload });
    offset = pos + len;
  }
  return { frames, remaining: buffer.subarray(offset) };
}

const localState = loadLocalState();
saveLocalState(localState);

const appState = {
  obsConnected: false,
  currentScene: "",
  scenes: [],
  audioInputs: [],
  streaming: false,
  recording: false,
  replayBuffer: false,
  replayAvailable: false,
  topic: localState.topic,
  presets: localState.presets,
  takoControlUrl: localState.takoControlUrl,
  nowPlaying: { active: false, status: "idle", title: "", artist: "", album: "", sourceLabel: "Now Playing" },
  lanUrl: `http://${getLanIp()}:${PORT}`,
};

const wsClients = new Set();

function broadcastState() {
  if (wsClients.size === 0) return;
  const frame = encodeWsFrame(0x1, Buffer.from(JSON.stringify(appState), "utf8"));
  for (const sock of wsClients) {
    if (sock.destroyed || !sock.writable) {
      wsClients.delete(sock);
      continue;
    }
    try {
      sock.write(frame);
    } catch {
      wsClients.delete(sock);
    }
  }
}

// === OBS WebSocket Client ===
let obsWs = null;
let obsReady = false;
let obsReqId = 1;
const obsPending = new Map();
let obsReconnectTimer = null;

function obsCall(requestType, requestData = {}) {
  return new Promise((resolve, reject) => {
    if (!obsWs || !obsReady || obsWs.readyState !== WebSocket.OPEN) {
      reject(new Error("OBS belum terhubung"));
      return;
    }
    const id = String(obsReqId++);
    const timer = setTimeout(() => {
      obsPending.delete(id);
      reject(new Error(`Timeout: ${requestType}`));
    }, 5000);
    obsPending.set(id, { resolve, reject, timer });
    obsWs.send(JSON.stringify({ op: 6, d: { requestType, requestId: id, requestData } }));
  });
}

async function syncObsSnapshot() {
  if (!obsReady) return;
  try {
    const sl = await obsCall("GetSceneList");
    appState.currentScene = sl.currentProgramSceneName || "";
    appState.scenes = sl.scenes
      .map((s) => s.sceneName)
      .filter((n) => !n.startsWith("[Nested]"))
      .sort((a, b) => a.localeCompare(b));

    const audioList = [];
    for (const name of AUDIO_ORDER) {
      try {
        const [mute, vol] = await Promise.all([
          obsCall("GetInputMute", { inputName: name }),
          obsCall("GetInputVolume", { inputName: name }),
        ]);
        audioList.push({
          name,
          shortName: name,
          muted: Boolean(mute.inputMuted),
          volumeDb: Math.max(-60, Math.min(0, Number(vol.inputVolumeDb ?? 0))),
        });
      } catch {}
    }
    appState.audioInputs = audioList;

    try {
      const st = await obsCall("GetStreamStatus");
      appState.streaming = Boolean(st.outputActive);
    } catch {}
    try {
      const rc = await obsCall("GetRecordStatus");
      appState.recording = Boolean(rc.outputActive);
    } catch {}
    try {
      const rb = await obsCall("GetReplayBufferStatus");
      appState.replayBuffer = Boolean(rb.outputActive);
      appState.replayAvailable = true;
    } catch {
      appState.replayBuffer = false;
      appState.replayAvailable = false;
    }
    broadcastState();
  } catch {}
}

function connectObs() {
  if (obsReconnectTimer) {
    clearTimeout(obsReconnectTimer);
    obsReconnectTimer = null;
  }
  let ws;
  try {
    ws = new WebSocket(OBS_WS_URL);
  } catch {
    obsReconnectTimer = setTimeout(connectObs, 3000);
    return;
  }
  obsWs = ws;

  ws.onmessage = (event) => {
    let msg;
    try {
      msg = JSON.parse(String(event.data));
    } catch {
      return;
    }
    if (msg.op === 0) {
      // Subscribe: Scenes(4) | Inputs(8) | Outputs(64) | SceneItems(128)
      ws.send(JSON.stringify({ op: 1, d: { rpcVersion: msg.d?.rpcVersion || 1, eventSubscriptions: 4 | 8 | 64 | 128 } }));
    } else if (msg.op === 2) {
      obsReady = true;
      appState.obsConnected = true;
      syncObsSnapshot();
    } else if (msg.op === 7 && msg.d) {
      const p = obsPending.get(msg.d.requestId);
      if (p) {
        clearTimeout(p.timer);
        obsPending.delete(msg.d.requestId);
        if (msg.d.requestStatus?.result) {
          p.resolve(msg.d.responseData || {});
        } else {
          p.reject(new Error(msg.d.requestStatus?.comment || `OBS error ${msg.d.requestStatus?.code}`));
        }
      }
    } else if (msg.op === 5 && msg.d) {
      const { eventType, eventData } = msg.d;
      if (eventType === "CurrentProgramSceneChanged") {
        appState.currentScene = eventData?.sceneName || "";
        broadcastState();
      } else if (eventType === "InputMuteStateChanged") {
        const entry = appState.audioInputs.find((a) => a.name === eventData?.inputName);
        if (entry) {
          entry.muted = Boolean(eventData.inputMuted);
          broadcastState();
        }
      } else if (eventType === "InputVolumeChanged") {
        const entry = appState.audioInputs.find((a) => a.name === eventData?.inputName);
        if (entry) {
          entry.volumeDb = Math.max(-60, Math.min(0, Number(eventData.inputVolumeDb ?? 0)));
          broadcastState();
        }
      } else if (eventType === "StreamStateChanged") {
        appState.streaming = Boolean(eventData?.outputActive);
        broadcastState();
      } else if (eventType === "RecordStateChanged") {
        appState.recording = Boolean(eventData?.outputActive);
        broadcastState();
      } else if (eventType === "ReplayBufferStateChanged") {
        appState.replayBuffer = Boolean(eventData?.outputActive);
        appState.replayAvailable = true;
        broadcastState();
      } else if (eventType === "SceneListChanged" || eventType === "SceneCreated" || eventType === "SceneRemoved") {
        syncObsSnapshot();
      }
    }
  };

  ws.onerror = () => {};
  ws.onclose = () => {
    obsReady = false;
    appState.obsConnected = false;
    for (const p of obsPending.values()) {
      clearTimeout(p.timer);
      p.reject(new Error("OBS terputus"));
    }
    obsPending.clear();
    broadcastState();
    obsReconnectTimer = setTimeout(connectObs, 3000);
  };
}

// === Now Playing Bridge Mirror ===
let npWs = null;
let npReconnectTimer = null;

function connectNowPlaying() {
  if (npReconnectTimer) {
    clearTimeout(npReconnectTimer);
    npReconnectTimer = null;
  }
  let ws;
  try {
    ws = new WebSocket(NP_WS_URL);
  } catch {
    npReconnectTimer = setTimeout(connectNowPlaying, 3000);
    return;
  }
  npWs = ws;
  ws.onmessage = (event) => {
    try {
      const d = JSON.parse(String(event.data));
      appState.nowPlaying = {
        active: Boolean(d.active),
        status: d.status || "idle",
        title: d.title || "",
        artist: d.artist || "",
        album: d.album || "",
        sourceLabel: d.sourceLabel || "Now Playing",
      };
      broadcastState();
    } catch {}
  };
  ws.onerror = () => {};
  ws.onclose = () => {
    appState.nowPlaying = { active: false, status: "idle", title: "", artist: "", album: "", sourceLabel: "Now Playing" };
    broadcastState();
    npReconnectTimer = setTimeout(connectNowPlaying, 3500);
  };
}

// === Action Handler ===
async function handleAction(body) {
  const type = String(body?.type || "");
  if (type === "scene") {
    const sceneName = String(body.sceneName || "");
    await obsCall("SetCurrentProgramScene", { sceneName });
    return { ok: true, sceneName };
  }
  if (type === "panic-brb") {
    await obsCall("SetInputMute", { inputName: "Mic", inputMuted: true }).catch(() => {});
    await obsCall("SetCurrentProgramScene", { sceneName: "05 - Be Right Back" });
    return { ok: true };
  }
  if (type === "mute") {
    const inputName = String(body.inputName || "");
    const inputMuted = Boolean(body.muted);
    await obsCall("SetInputMute", { inputName, inputMuted });
    return { ok: true };
  }
  if (type === "volume") {
    const inputName = String(body.inputName || "");
    const inputVolumeDb = Math.max(-60, Math.min(0, Number(body.volumeDb ?? 0)));
    await obsCall("SetInputVolume", { inputName, inputVolumeDb });
    return { ok: true };
  }
  if (type === "save-clip") {
    await obsCall("SaveReplayBuffer");
    return { ok: true };
  }
  if (type === "toggle-replay") {
    await obsCall("ToggleReplayBuffer");
    return { ok: true };
  }
  if (type === "toggle-record") {
    await obsCall("ToggleRecord");
    return { ok: true };
  }
  if (type === "topic") {
    const tag = String(body.tag ?? localState.topic.tag ?? "TOPIC").trim().toUpperCase().slice(0, 18) || "TOPIC";
    const text = String(body.text ?? localState.topic.text ?? "").trim().slice(0, 100);
    const visible = Boolean(body.visible && text.length > 0);
    localState.topic = { tag, text, visible };
    appState.topic = localState.topic;
    saveLocalState(localState);
    broadcastState();
    return { ok: true, topic: localState.topic };
  }
  throw new Error(`Unknown action: ${type}`);
}

function sendJson(res, status, obj) {
  const buf = Buffer.from(JSON.stringify(obj), "utf8");
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Content-Length": buf.length,
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
    "Cache-Control": "no-store",
  });
  res.end(buf);
}

const server = http.createServer((req, res) => {
  const urlPath = (req.url || "/").split("?")[0];

  if (req.method === "OPTIONS") {
    res.writeHead(204, {
      "Access-Control-Allow-Origin": "*",
      "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
      "Access-Control-Allow-Headers": "Content-Type",
    });
    res.end();
    return;
  }

  if (req.method === "GET" && (urlPath === "/" || urlPath === "/index.html")) {
    try {
      const html = fs.readFileSync(PUBLIC_INDEX);
      res.writeHead(200, { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" });
      res.end(html);
    } catch {
      sendJson(res, 404, { ok: false, error: "index.html missing" });
    }
    return;
  }

  if (req.method === "GET" && urlPath === "/emperor-logo.png") {
    try {
      const png = fs.readFileSync(LOGO_FILE);
      res.writeHead(200, { "Content-Type": "image/png", "Cache-Control": "public, max-age=86400" });
      res.end(png);
    } catch {
      res.writeHead(404);
      res.end();
    }
    return;
  }

  if (req.method === "GET" && urlPath === "/health") {
    sendJson(res, 200, {
      ok: true,
      port: PORT,
      pid: process.pid,
      lanIp: getLanIp(),
      lanUrl: appState.lanUrl,
      obsConnected: appState.obsConnected,
    });
    return;
  }

  if (req.method === "GET" && urlPath === "/api/state") {
    sendJson(res, 200, appState);
    return;
  }

  if (req.method === "POST" && urlPath === "/api/action") {
    let raw = "";
    req.on("data", (chunk) => {
      raw += chunk;
      if (raw.length > 65536) req.destroy();
    });
    req.on("end", async () => {
      try {
        const body = raw ? JSON.parse(raw) : {};
        const result = await handleAction(body);
        sendJson(res, 200, result);
      } catch (err) {
        sendJson(res, 400, { ok: false, error: err?.message || "Action failed" });
      }
    });
    return;
  }

  if (req.method === "POST" && urlPath === "/shutdown") {
    sendJson(res, 200, { ok: true, stopping: true });
    setTimeout(() => shutdown(), 100);
    return;
  }

  sendJson(res, 404, { ok: false, error: "Not found" });
});

server.on("upgrade", (req, socket) => {
  const urlPath = (req.url || "/").split("?")[0];
  const key = req.headers["sec-websocket-key"];
  if (urlPath !== "/ws" || !key) {
    socket.destroy();
    return;
  }
  const accept = crypto.createHash("sha1").update(key + WS_GUID).digest("base64");
  socket.write(
    "HTTP/1.1 101 Switching Protocols\r\n" +
      "Upgrade: websocket\r\n" +
      "Connection: Upgrade\r\n" +
      `Sec-WebSocket-Accept: ${accept}\r\n\r\n`
  );

  wsClients.add(socket);
  socket.write(encodeWsFrame(0x1, Buffer.from(JSON.stringify(appState), "utf8")));

  let recvBuf = Buffer.alloc(0);
  socket.on("data", (chunk) => {
    recvBuf = Buffer.concat([recvBuf, chunk]);
    const { frames, remaining } = parseWsFrames(recvBuf);
    recvBuf = remaining;
    for (const f of frames) {
      if (f.opcode === 0x8) {
        try { socket.write(encodeWsFrame(0x8)); } catch {}
        socket.end();
        wsClients.delete(socket);
        return;
      }
      if (f.opcode === 0x9) {
        try { socket.write(encodeWsFrame(0xa, f.payload.subarray(0, 125))); } catch {}
      } else if (f.opcode === 0x1) {
        const text = f.payload.toString("utf8").trim().toLowerCase();
        if (text === "sync") {
          try { socket.write(encodeWsFrame(0x1, Buffer.from(JSON.stringify(appState), "utf8"))); } catch {}
        }
      }
    }
  });
  socket.on("close", () => wsClients.delete(socket));
  socket.on("error", () => wsClients.delete(socket));
});

// Keepalive ping every 20s
const pingInterval = setInterval(() => {
  const ping = encodeWsFrame(0x9, Buffer.from("hb"));
  for (const sock of wsClients) {
    if (sock.destroyed || !sock.writable) {
      wsClients.delete(sock);
      continue;
    }
    try { sock.write(ping); } catch { wsClients.delete(sock); }
  }
}, 20000);

function shutdown() {
  clearInterval(pingInterval);
  if (obsReconnectTimer) clearTimeout(obsReconnectTimer);
  if (npReconnectTimer) clearTimeout(npReconnectTimer);
  try { obsWs?.close(); } catch {}
  try { npWs?.close(); } catch {}
  for (const sock of wsClients) {
    try { sock.write(encodeWsFrame(0x8)); sock.end(); } catch {}
  }
  wsClients.clear();
  try {
    if (fs.existsSync(PID_FILE) && fs.readFileSync(PID_FILE, "utf8").trim() === String(process.pid)) {
      fs.unlinkSync(PID_FILE);
    }
  } catch {}
  server.close(() => process.exit(0));
  setTimeout(() => process.exit(0), 500);
}

process.on("SIGINT", shutdown);
process.on("SIGTERM", shutdown);

server.listen(PORT, HOST, () => {
  fs.writeFileSync(PID_FILE, String(process.pid), "utf8");
  console.log(`Emperor Stream Deck running at http://127.0.0.1:${PORT} (LAN: ${appState.lanUrl})`);
  connectObs();
  connectNowPlaying();
});
