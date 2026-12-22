const state = {
  tracks: [],
  selectedTrack: "genai_ml",
  sessionId: null,
  sessionData: null,
  ws: null,
  timerInterval: null,
  startedAt: null,
  micMuted: false,
  micStream: null,
  audioCtx: null,
  micProcessor: null,
  videoStream: null,
  frameTimer: null,
  playbackCtx: null,
  nextPlayTime: 0,
  activeSources: [],
  liveBubbles: { candidate: null, interviewer: null },
  turnCount: 0,
};

const $ = (id) => document.getElementById(id);

function showView(view) {
  for (const name of ["setup-view", "room-view", "report-view"]) {
    $(name).classList.toggle("hidden", name !== view);
  }
}

function arrayBufferToBase64(buffer) {
  const bytes = new Uint8Array(buffer);
  let binary = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
}

function base64ToInt16(b64) {
  const binary = atob(b64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return new Int16Array(bytes.buffer);
}

function float32ToPcm16Buffer(float32) {
  const out = new Int16Array(float32.length);
  for (let i = 0; i < float32.length; i++) {
    const s = Math.max(-1, Math.min(1, float32[i]));
    out[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
  }
  return out.buffer;
}

function appendTranscript(speaker, text, isFinal = true) {
  const feed = $("transcript-feed");
  if (!isFinal && state.liveBubbles[speaker]) {
    state.liveBubbles[speaker].querySelector(".content").textContent += text;
    feed.scrollTop = feed.scrollHeight;
    return;
  }
  const bubble = document.createElement("div");
  bubble.className = `bubble ${speaker}`;
  bubble.innerHTML = `<div class="speaker">${speaker === "interviewer" ? "Alex · Interviewer" : "You"}</div><div class="content"></div>`;
  bubble.querySelector(".content").textContent = text;
  feed.appendChild(bubble);
  feed.scrollTop = feed.scrollHeight;
  if (!isFinal) {
    state.liveBubbles[speaker] = bubble;
  } else {
    state.liveBubbles[speaker] = null;
    state.turnCount += 1;
    $("turn-count").textContent = `${state.turnCount} turns`;
  }
}

function clearPlaybackQueue() {
  for (const src of state.activeSources) {
    try { src.stop(); } catch (_) {}
  }
  state.activeSources = [];
  if (state.playbackCtx) state.nextPlayTime = state.playbackCtx.currentTime;
  $("ai-pulse").classList.remove("speaking");
}

function playPcm24k(b64Data, sampleRate = 24000) {
  if (!state.playbackCtx) {
    state.playbackCtx = new (window.AudioContext || window.webkitAudioContext)({ sampleRate });
    state.nextPlayTime = state.playbackCtx.currentTime;
  }
  const int16 = base64ToInt16(b64Data);
  const float32 = new Float32Array(int16.length);
  for (let i = 0; i < int16.length; i++) float32[i] = int16[i] / 0x8000;

  const buffer = state.playbackCtx.createBuffer(1, float32.length, sampleRate);
  buffer.getChannelData(0).set(float32);

  const source = state.playbackCtx.createBufferSource();
  source.buffer = buffer;
  source.connect(state.playbackCtx.destination);

  const startAt = Math.max(state.playbackCtx.currentTime, state.nextPlayTime);
  source.start(startAt);
  state.nextPlayTime = startAt + buffer.duration;
  state.activeSources.push(source);
  $("ai-pulse").classList.add("speaking");

  source.onended = () => {
    state.activeSources = state.activeSources.filter((s) => s !== source);
    if (!state.activeSources.length) $("ai-pulse").classList.remove("speaking");
  };
}

async function startMicrophone() {
  if (!navigator.mediaDevices?.getUserMedia) return;
  try {
    state.micStream = await navigator.mediaDevices.getUserMedia({ audio: true });
    state.audioCtx = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: 16000 });
    const src = state.audioCtx.createMediaStreamSource(state.micStream);
    state.micProcessor = state.audioCtx.createScriptProcessor(4096, 1, 1);
    src.connect(state.micProcessor);
    state.micProcessor.connect(state.audioCtx.destination);
    state.micProcessor.onaudioprocess = (ev) => {
      if (state.micMuted || !state.ws || state.ws.readyState !== WebSocket.OPEN) return;
      const pcm = float32ToPcm16Buffer(ev.inputBuffer.getChannelData(0));
      state.ws.send(JSON.stringify({ type: "audio", data: arrayBufferToBase64(pcm) }));
    };
  } catch (err) {
    console.warn("Microphone unavailable:", err);
  }
}

function stopVision() {
  if (state.frameTimer) { clearInterval(state.frameTimer); state.frameTimer = null; }
  if (state.videoStream) {
    state.videoStream.getTracks().forEach((t) => t.stop());
    state.videoStream = null;
  }
  $("vision-preview").srcObject = null;
  $("vision-placeholder").classList.remove("hidden");
}

async function startVision(mode = "camera") {
  stopVision();
  try {
    state.videoStream = mode === "screen"
      ? await navigator.mediaDevices.getDisplayMedia({ video: true })
      : await navigator.mediaDevices.getUserMedia({ video: true });
    const video = $("vision-preview");
    video.srcObject = state.videoStream;
    $("vision-placeholder").classList.add("hidden");

    const canvas = $("frame-canvas");
    state.frameTimer = setInterval(() => {
      if (!state.ws || state.ws.readyState !== WebSocket.OPEN || !video.videoWidth) return;
      canvas.width = 640;
      canvas.height = Math.round((video.videoHeight / video.videoWidth) * 640);
      canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
      const dataUrl = canvas.toDataURL("image/jpeg", 0.65);
      state.ws.send(JSON.stringify({ type: "video", data: dataUrl }));
    }, 1000);
  } catch (err) {
    console.warn("Vision capture unavailable:", err);
  }
}

function stopMedia() {
  stopVision();
  if (state.micProcessor) { state.micProcessor.disconnect(); state.micProcessor = null; }
  if (state.audioCtx) { state.audioCtx.close().catch(() => {}); state.audioCtx = null; }
  if (state.micStream) { state.micStream.getTracks().forEach((t) => t.stop()); state.micStream = null; }
  clearPlaybackQueue();
  if (state.timerInterval) { clearInterval(state.timerInterval); state.timerInterval = null; }
}

function startTimer() {
  state.startedAt = Date.now();
  state.timerInterval = setInterval(() => {
    const secs = Math.floor((Date.now() - state.startedAt) / 1000);
    const m = String(Math.floor(secs / 60)).padStart(2, "0");
    const s = String(secs % 60).padStart(2, "0");
    $("session-timer").textContent = `${m}:${s}`;
  }, 1000);
}

function renderReport(session) {
  state.sessionData = session;
  const ev = session.evaluation;
  const track = state.tracks.find((t) => t.id === session.track_id);
  $("report-title").textContent = `${track ? track.title : session.track_id} Scorecard`;
  $("report-meta").textContent = `${session.candidate_name} · ${session.difficulty} · Evaluator: ${ev.evaluator_model}`;
  $("report-overall").textContent = Number(ev.overall_score).toFixed(1);
  $("report-rec").textContent = ev.recommendation;
  $("report-summary").textContent = ev.executive_summary;

  const dims = $("report-dimensions");
  dims.innerHTML = "";
  for (const d of ev.dimensions || []) {
    const card = document.createElement("div");
    card.className = "dim-card";
    card.innerHTML = `
      <div class="dim-top"><span>${d.dimension}</span><span>${d.score}/5</span></div>
      <div class="bar"><div style="width:${(d.score / 5) * 100}%"></div></div>
      <p class="muted" style="margin:0">${d.evidence}</p>
    `;
    dims.appendChild(card);
  }

  $("report-strengths").innerHTML = (ev.strengths || []).map((s) => `<li>${s}</li>`).join("");
  $("report-gaps").innerHTML = (ev.improvement_areas || []).map((s) => `<li>${s}</li>`).join("");
  $("report-topics").innerHTML = (ev.recommended_study_topics || []).map((t) => `<span class="chip">${t}</span>`).join("");
  showView("report-view");
}

async function init() {
  const [healthRes, tracksRes] = await Promise.all([fetch("/api/health"), fetch("/api/tracks")]);
  const health = await healthRes.json();
  state.tracks = await tracksRes.json();

  const badge = $("mode-badge");
  if (health.mode === "live") {
    badge.textContent = `LIVE · ${health.live_model}`;
    badge.className = "badge badge-live";
  } else {
    badge.textContent = "DEMO MODE (No API Key)";
    badge.className = "badge badge-demo";
  }

  const grid = $("track-grid");
  grid.innerHTML = "";
  for (const t of state.tracks) {
    const card = document.createElement("div");
    card.className = `track-card ${t.id === state.selectedTrack ? "selected" : ""}`;
    card.innerHTML = `<span class="eyebrow">${t.category}</span><h4>${t.title}</h4><p>${t.focus}</p>`;
    card.onclick = () => {
      state.selectedTrack = t.id;
      document.querySelectorAll(".track-card").forEach((c) => c.classList.remove("selected"));
      card.classList.add("selected");
    };
    grid.appendChild(card);
  }
}

$("setup-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const payload = {
    candidate_name: $("candidate-name").value.trim() || "Candidate",
    track_id: state.selectedTrack,
    difficulty: $("difficulty").value,
    job_description: $("job-description").value,
    resume_summary: $("resume-summary").value,
  };
  const res = await fetch("/api/sessions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const session = await res.json();
  state.sessionId = session.id;
  state.turnCount = 0;
  $("transcript-feed").innerHTML = "";
  $("turn-count").textContent = "0 turns";
  const track = state.tracks.find((t) => t.id === session.track_id);
  $("room-track-label").textContent = `${track ? track.title : session.track_id} · ${session.difficulty}`;
  showView("room-view");
  startTimer();

  const proto = location.protocol === "https:" ? "wss" : "ws";
  state.ws = new WebSocket(`${proto}://${location.host}/ws/interview/${session.id}`);
  state.ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.type === "status") {
      $("room-status-text").textContent = msg.message;
    } else if (msg.type === "audio") {
      playPcm24k(msg.data, msg.sample_rate || 24000);
    } else if (msg.type === "transcript") {
      appendTranscript(msg.speaker, msg.text, Boolean(msg.final));
    } else if (msg.type === "interrupted") {
      clearPlaybackQueue();
    } else if (msg.type === "turn_complete") {
      if (state.liveBubbles.candidate) { state.liveBubbles.candidate = null; state.turnCount++; }
      if (state.liveBubbles.interviewer) { state.liveBubbles.interviewer = null; state.turnCount++; }
      $("turn-count").textContent = `${state.turnCount} turns`;
    } else if (msg.type === "error") {
      $("room-status-text").textContent = `Error: ${msg.message}`;
    }
  };
  state.ws.onopen = async () => {
    if ($("enable-mic").checked && session.mode === "live") await startMicrophone();
    if ($("enable-cam").checked) await startVision("camera");
  };
});

$("text-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const text = $("text-input").value.trim();
  if (!text || !state.ws || state.ws.readyState !== WebSocket.OPEN) return;
  state.ws.send(JSON.stringify({ type: "text", text }));
  $("text-input").value = "";
});

$("mute-btn").onclick = () => {
  state.micMuted = !state.micMuted;
  $("mute-btn").textContent = state.micMuted ? "Unmute Mic" : "Mute Mic";
};
$("cam-btn").onclick = () => startVision("camera");
$("screen-btn").onclick = () => startVision("screen");

$("end-btn").onclick = async () => {
  $("end-btn").disabled = true;
  $("end-btn").textContent = "Evaluating…";
  if (state.ws && state.ws.readyState === WebSocket.OPEN) {
    state.ws.send(JSON.stringify({ type: "end" }));
    state.ws.close();
  }
  stopMedia();
  const res = await fetch(`/api/sessions/${state.sessionId}/evaluate`, { method: "POST" });
  const evaluated = await res.json();
  $("end-btn").disabled = false;
  $("end-btn").textContent = "End & Evaluate";
  renderReport(evaluated);
};

$("new-interview-btn").onclick = () => showView("setup-view");
$("download-md").onclick = () => {
  if (state.sessionId) window.open(`/api/sessions/${state.sessionId}/export.md`, "_blank");
};
$("download-json").onclick = () => {
  if (!state.sessionData) return;
  const blob = new Blob([JSON.stringify(state.sessionData, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `interview-${state.sessionData.id}.json`;
  a.click();
};

$("history-toggle").onclick = async () => {
  const res = await fetch("/api/sessions");
  const rows = await res.json();
  const list = $("history-list");
  list.innerHTML = rows.length ? "" : '<p class="muted">No interviews recorded yet.</p>';
  for (const r of rows) {
    const item = document.createElement("div");
    item.className = "history-item";
    item.innerHTML = `<strong>${r.candidate_name}</strong> · <span class="muted">${r.difficulty}</span>
      <div class="muted">${r.track_id} · ${r.turn_count} turns ${r.overall_score ? `· <b>${r.overall_score}/5</b>` : ""}</div>`;
    item.onclick = async () => {
      const detail = await (await fetch(`/api/sessions/${r.id}`)).json();
      $("history-drawer").classList.add("hidden");
      if (detail.evaluation) {
        state.sessionId = detail.id;
        renderReport(detail);
      }
    };
    list.appendChild(item);
  }
  $("history-drawer").classList.remove("hidden");
};
$("close-history").onclick = () => $("history-drawer").classList.add("hidden");

init();
