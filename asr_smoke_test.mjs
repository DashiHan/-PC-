import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";
import crypto from "node:crypto";
import WebSocket from "ws";

const WS_URL = "wss://openspeech.bytedance.com/api/v3/sauc/bigmodel_async";

function parseArgs(argv) {
  const args = {};
  for (let i = 0; i < argv.length; i += 1) {
    const token = argv[i];
    if (!token.startsWith("--")) continue;
    const key = token.slice(2);
    const next = argv[i + 1];
    if (!next || next.startsWith("--")) {
      args[key] = "true";
    } else {
      args[key] = next;
      i += 1;
    }
  }
  return args;
}

function fail(message) {
  console.error(message);
  process.exit(1);
}

function parseWav(buffer) {
  if (buffer.toString("ascii", 0, 4) !== "RIFF" || buffer.toString("ascii", 8, 12) !== "WAVE") {
    throw new Error("Only RIFF/WAVE files are supported.");
  }

  let offset = 12;
  let fmt = null;
  let data = null;

  while (offset + 8 <= buffer.length) {
    const chunkId = buffer.toString("ascii", offset, offset + 4);
    const chunkSize = buffer.readUInt32LE(offset + 4);
    const chunkStart = offset + 8;
    const chunkEnd = chunkStart + chunkSize;

    if (chunkEnd > buffer.length) {
      throw new Error(`Invalid WAV chunk ${chunkId}.`);
    }

    if (chunkId === "fmt ") {
      fmt = {
        audioFormat: buffer.readUInt16LE(chunkStart),
        channels: buffer.readUInt16LE(chunkStart + 2),
        sampleRate: buffer.readUInt32LE(chunkStart + 4),
        bitsPerSample: buffer.readUInt16LE(chunkStart + 14),
      };
    } else if (chunkId === "data") {
      data = buffer.subarray(chunkStart, chunkEnd);
    }

    offset = chunkEnd + (chunkSize % 2);
  }

  if (!fmt || !data) {
    throw new Error("WAV file is missing fmt or data chunk.");
  }
  if (fmt.audioFormat !== 1) {
    throw new Error(`Expected PCM WAV, got format=${fmt.audioFormat}.`);
  }
  if (fmt.bitsPerSample !== 16) {
    throw new Error(`Expected 16-bit WAV, got ${fmt.bitsPerSample}-bit.`);
  }
  if (fmt.channels !== 1) {
    throw new Error(`Expected mono WAV, got ${fmt.channels} channels.`);
  }

  return {
    pcmData: data,
    sampleRate: fmt.sampleRate,
    channels: fmt.channels,
    bitsPerSample: fmt.bitsPerSample,
  };
}

function buildHeader({
  version = 1,
  headerSize = 1,
  messageType,
  messageFlags,
  serialization,
  compression,
  reserved = 0,
}) {
  const header = Buffer.alloc(4);
  header[0] = ((version & 0x0f) << 4) | (headerSize & 0x0f);
  header[1] = ((messageType & 0x0f) << 4) | (messageFlags & 0x0f);
  header[2] = ((serialization & 0x0f) << 4) | (compression & 0x0f);
  header[3] = reserved & 0xff;
  return header;
}

function buildFullClientRequest(payloadObj) {
  const payload = zlib.gzipSync(Buffer.from(JSON.stringify(payloadObj), "utf8"));
  const header = buildHeader({
    messageType: 0x1,
    messageFlags: 0x0,
    serialization: 0x1,
    compression: 0x1,
  });
  const size = Buffer.alloc(4);
  size.writeUInt32BE(payload.length, 0);
  return Buffer.concat([header, size, payload]);
}

function buildAudioRequest(audioBytes, isLast) {
  const payload = zlib.gzipSync(audioBytes);
  const header = buildHeader({
    messageType: 0x2,
    messageFlags: isLast ? 0x2 : 0x0,
    serialization: 0x0,
    compression: 0x1,
  });
  const size = Buffer.alloc(4);
  size.writeUInt32BE(payload.length, 0);
  return Buffer.concat([header, size, payload]);
}

function decodeServerFrame(buffer) {
  const version = buffer[0] >> 4;
  const headerSize = buffer[0] & 0x0f;
  const messageType = buffer[1] >> 4;
  const messageFlags = buffer[1] & 0x0f;
  const serialization = buffer[2] >> 4;
  const compression = buffer[2] & 0x0f;
  const headerBytes = headerSize * 4;

  if (messageType === 0xf) {
    const code = buffer.readUInt32BE(headerBytes);
    const size = buffer.readUInt32BE(headerBytes + 4);
    let payload = buffer.subarray(headerBytes + 8, headerBytes + 8 + size);
    if (compression === 0x1) payload = zlib.gunzipSync(payload);
    return {
      version,
      messageType,
      messageFlags,
      serialization,
      compression,
      errorCode: code,
      payloadText: payload.toString("utf8"),
    };
  }

  let sequence = null;
  let sizeOffset = headerBytes;

  if (messageType === 0x9 && messageFlags !== 0x0) {
    sequence = buffer.readInt32BE(headerBytes);
    sizeOffset += 4;
  } else if (messageType === 0xb && messageFlags !== 0x0) {
    sequence = buffer.readInt32BE(headerBytes);
    sizeOffset += 4;
  } else if (messageType !== 0x9 && messageType !== 0xb) {
    sequence = buffer.readInt32BE(headerBytes);
    sizeOffset += 4;
  }

  const size = buffer.readUInt32BE(sizeOffset);
  let payload = buffer.subarray(sizeOffset + 4, sizeOffset + 4 + size);

  if (compression === 0x1) {
    payload = zlib.gunzipSync(payload);
  }

  let body = payload;
  if (serialization === 0x1) {
    const text = payload.toString("utf8").replace(/^\u0000+|\u0000+$/g, "");
    body = text ? JSON.parse(text) : null;
  }

  return {
    version,
    messageType,
    messageFlags,
    serialization,
    compression,
    sequence,
    body,
    rawPayloadHex: payload.subarray(0, Math.min(payload.length, 32)).toString("hex"),
  };
}

async function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const apiKey = args["api-key"] || process.env.VOLC_API_KEY;
  const appKey = args["app-key"] || process.env.VOLC_APP_KEY;
  const accessKey = args["access-key"] || process.env.VOLC_ACCESS_KEY;
  const resourceId = args["resource-id"] || process.env.VOLC_RESOURCE_ID || "volc.seedasr.sauc.duration";
  const filePath = path.resolve(args.file || "test_zh.wav");
  const language = args.lang || "zh-CN";
  const chunkMs = Number(args["chunk-ms"] || 200);

  if (!apiKey && !(appKey && accessKey)) {
    fail("Provide either --api-key or both --app-key and --access-key.");
  }
  if (!fs.existsSync(filePath)) fail(`Audio file not found: ${filePath}`);

  const wav = parseWav(fs.readFileSync(filePath));
  if (wav.sampleRate !== 16000) {
    fail(`This smoke test expects 16kHz WAV because the API only supports 16000. Got ${wav.sampleRate}.`);
  }

  const bytesPerSecond = wav.sampleRate * wav.channels * (wav.bitsPerSample / 8);
  const chunkBytes = Math.max(1, Math.floor((bytesPerSecond * chunkMs) / 1000));
  const connectId = crypto.randomUUID();

  const headers = {
    "X-Api-Resource-Id": resourceId,
    "X-Api-Connect-Id": connectId,
  };
  if (apiKey) {
    headers["X-Api-Key"] = apiKey;
  } else {
    headers["X-Api-App-Key"] = appKey;
    headers["X-Api-Access-Key"] = accessKey;
  }

  const ws = new WebSocket(WS_URL, { headers });

  const transcript = [];
  let settled = false;

  function finish(code) {
    if (settled) return;
    settled = true;
    try {
      ws.close();
    } catch {}
    process.exit(code);
  }

  ws.on("unexpected-response", (_request, response) => {
    console.error(`Unexpected handshake response: ${response.statusCode} ${response.statusMessage}`);
    response.on("data", (chunk) => {
      process.stderr.write(chunk.toString("utf8"));
    });
    response.on("end", () => finish(1));
  });

  ws.on("error", (error) => {
    console.error("WebSocket error:", error?.message || error);
    finish(1);
  });

  ws.on("close", (code, reasonBuffer) => {
    const reason = reasonBuffer?.toString?.("utf8") || "";
    if (!settled) {
      console.log(`Connection closed before completion. code=${code} reason=${reason}`);
      finish(1);
    }
  });

  ws.on("message", (data) => {
    let frame;
    try {
      frame = decodeServerFrame(Buffer.from(data));
    } catch (error) {
      const raw = Buffer.from(data);
      console.error("Failed to decode server frame.");
      console.error(`header=${raw.subarray(0, Math.min(raw.length, 24)).toString("hex")}`);
      console.error(error?.stack || error);
      finish(1);
      return;
    }

    if (frame.messageType === 0xf) {
      console.error(`Server error ${frame.errorCode}: ${frame.payloadText}`);
      finish(1);
      return;
    }

    const body = frame.body;
    const text =
      body?.result?.text ||
      body?.result?.utterances?.map((item) => item.text).filter(Boolean).join("") ||
      body?.audio_info?.text ||
      "";
    const definite =
      body?.result?.utterances?.some((item) => item.definite === true) ||
      body?.result?.definite === true ||
      body?.audio_info?.is_last_package === true;

    console.log(`[type=${frame.messageType} flags=${frame.messageFlags} seq=${frame.sequence}] ${JSON.stringify(body)}`);

    if (!body) {
      if (frame.messageFlags === 0x3 || frame.messageFlags === 0x2) {
        console.log("FINAL_TEXT=");
        finish(0);
      }
      return;
    }

    if (text) {
      transcript.push(text);
    }

    if (frame.messageFlags === 0x3 || frame.messageFlags === 0x2 || definite) {
      const merged = transcript.at(-1) || text || "";
      console.log(`FINAL_TEXT=${merged}`);
      finish(0);
    }
  });

  await new Promise((resolve) => ws.once("open", resolve));
  console.log(`Connected. connect_id=${connectId}`);

  const initialRequest = {
    user: {
      uid: `smoke-${connectId}`,
    },
    audio: {
      format: "pcm",
      codec: "raw",
      rate: wav.sampleRate,
      bits: wav.bitsPerSample,
      channel: wav.channels,
      language,
    },
    request: {
      model_name: "bigmodel",
      enable_itn: true,
      enable_punc: true,
      enable_ddc: false,
    },
  };

  ws.send(buildFullClientRequest(initialRequest));

  for (let offset = 0; offset < wav.pcmData.length; offset += chunkBytes) {
    const end = Math.min(offset + chunkBytes, wav.pcmData.length);
    const chunk = wav.pcmData.subarray(offset, end);
    const isLast = end >= wav.pcmData.length;
    ws.send(buildAudioRequest(chunk, isLast));
    await sleep(chunkMs);
  }

  setTimeout(() => {
    if (!settled) {
      console.error("Timed out waiting for final ASR result.");
      finish(1);
    }
  }, 15000);
}

await main();
