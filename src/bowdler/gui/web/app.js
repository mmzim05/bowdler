"use strict";

// ---------- small DOM helpers ----------

const $ = (id) => document.getElementById(id);

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// ---------- tabs ----------

document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    $(`tab-${btn.dataset.tab}`).classList.add("active");
  });
});

// ---------- log helpers ----------

function logLine(text, cls) {
  const line = el("div", cls || "log-line", text);
  const log = $("log");
  log.appendChild(line);
  log.scrollTop = log.scrollHeight;
}

$("btn-copy-log").addEventListener("click", async () => {
  const text = Array.from($("log").children).map((n) => n.textContent).join("\n");
  try {
    await navigator.clipboard.writeText(text);
  } catch (err) {
    const area = document.createElement("textarea");
    area.value = text;
    document.body.appendChild(area);
    area.select();
    document.execCommand("copy");
    area.remove();
  }
  $("status-label").textContent = "Log copied";
});

// ---------- run state ----------

let jobRunning = false;

function setRunning(running) {
  jobRunning = running;
  if (running) etaState = null;
  $("btn-dryrun").disabled = running;
  $("btn-run").disabled = running;
  $("btn-cancel").disabled = !running;
}

function setProgress(percent) {
  $("progress-fill").style.width = `${Math.max(0, Math.min(100, percent))}%`;
}

// ---------- callbacks invoked from Python ----------

// Time-remaining estimate: elapsed time since the first percent seen for this
// step, extrapolated to 100%. Resets when the step changes or progress goes backwards.
let etaState = null;

function formatDuration(seconds) {
  const total = Math.max(0, Math.round(seconds));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  if (h > 0) return `${h}h ${m}m`;
  if (m > 0) return `${m}m ${total % 60}s`;
  return `${total}s`;
}

function estimateRemaining(percent, label) {
  const now = Date.now();
  if (!etaState || etaState.label !== label || percent < etaState.lastPercent) {
    etaState = { label, startPercent: percent, startTime: now, lastPercent: percent };
    return null;
  }
  etaState.lastPercent = percent;
  const elapsed = (now - etaState.startTime) / 1000;
  const gained = percent - etaState.startPercent;
  if (elapsed < 20 || gained < 0.5) return null;
  return (elapsed / gained) * (100 - percent);
}

window.onProgress = function (percent, label) {
  setProgress(percent);
  const remaining = estimateRemaining(percent, label);
  const eta = remaining === null || percent >= 100 ? "" : ` · ~${formatDuration(remaining)} left`;
  $("status-label").textContent = `${label}: ${percent.toFixed(0)}%${eta}`;
};

window.onLog = function (line) {
  logLine(line);
};

window.onDone = function (returncode, jobName) {
  setRunning(false);
  const ok = returncode === 0;
  if (ok) setProgress(100);
  $("status-label").textContent = ok ? "Done" : `Failed (exit ${returncode})`;
  logLine(`[exit code ${returncode}]`);
  if (jobName === "transcribe" && ok && window._pendingTranscriptPath) {
    $("f-transcript").value = window._pendingTranscriptPath;
  }
  if (jobName === "split-fused-words" && ok && window._pendingSplitOutputPath) {
    $("f-transcript").value = window._pendingSplitOutputPath;
  }
  if (window._jobWaiter) {
    const resolve = window._jobWaiter;
    window._jobWaiter = null;
    resolve(ok);
  }
};

// ---------- file pickers ----------

$("btn-pick-audio").addEventListener("click", async () => {
  const result = await pywebview.api.pick_audio();
  if (!result) return;
  $("f-audio").value = result.audio;
  $("f-output").value = result.output;
  // Clear any transcript left over from a previous audiobook; Run transcribes if none is found.
  $("f-transcript").value = result.transcript;
});

$("btn-pick-transcript").addEventListener("click", async () => {
  const path = await pywebview.api.pick_transcript();
  if (path) $("f-transcript").value = path;
});

$("btn-pick-rules").addEventListener("click", async () => {
  const path = await pywebview.api.pick_rules();
  if (path) $("f-rules").value = path;
});

$("btn-pick-output").addEventListener("click", async () => {
  const path = await pywebview.api.pick_output();
  if (path) $("f-output").value = path;
});

// ---------- actions ----------

function requireFields(pairs) {
  const missing = pairs.filter(([, value]) => !value.trim()).map(([name]) => name);
  if (missing.length) {
    alert(`Please set: ${missing.join(", ")}`);
    return false;
  }
  return true;
}

// Starts WhisperX on an audio file. Returns the transcript path that will be
// written, or null if transcription couldn't start. Only the source
// audiobook's transcript should fill the Transcript field, not the output's.
async function startTranscribe(audioPath, fillTranscriptField = true) {
  if (!(await pywebview.api.whisperx_available())) {
    alert("WhisperX not found. Set up the WhisperX venv first (see README.md; the AppImage does it with --setup-whisperx).");
    return null;
  }
  logLine(`$ transcribe ${audioPath}`, "log-cmd");
  setProgress(0);
  $("status-label").textContent = "Transcribing... (first progress update can take a few minutes on CPU)";
  const result = await pywebview.api.start_transcribe(audioPath);
  if (!result.ok) {
    alert(result.error);
    return null;
  }
  window._pendingTranscriptPath = fillTranscriptField ? result.transcript_path : null;
  return result.transcript_path;
}

function waitForJob() {
  return new Promise((resolve) => {
    window._jobWaiter = resolve;
  });
}

$("btn-transcribe").addEventListener("click", async () => {
  if (jobRunning) return;
  if (!requireFields([["Audiobook", $("f-audio").value]])) return;
  setRunning(true);
  if (!(await startTranscribe($("f-audio").value))) setRunning(false);
});

// Splits any configured fused words in the transcript (re-aligning them) before a run.
// Returns the transcript path to use, or null if the run should abort.
async function autoSplitFusedWords(transcriptPath, audioPath, rulesPath) {
  const rulesResult = await pywebview.api.load_rules(rulesPath);
  if (!rulesResult.ok) {
    alert(rulesResult.error);
    return null;
  }
  const fusedWords = rulesResult.document.fused_words || {};
  if (!Object.keys(fusedWords).length) return transcriptPath;
  if (!(await pywebview.api.split_fused_words_available())) {
    logLine("(WhisperX not found; skipping automatic fused-word splitting)");
    return transcriptPath;
  }
  logLine(`$ split-fused-words ${transcriptPath}`, "log-cmd");
  $("status-label").textContent = "Splitting fused words...";
  const result = await pywebview.api.start_split_fused_words(audioPath, transcriptPath, fusedWords);
  if (!result.ok) {
    alert(result.error);
    return null;
  }
  window._pendingSplitOutputPath = result.output_path;
  const ok = await waitForJob();
  return ok ? result.output_path : null;
}

$("btn-inspect").addEventListener("click", async () => {
  if (jobRunning) return;
  if (!requireFields([["Transcript", $("f-transcript").value], ["Search word", $("f-search").value]])) return;
  logLine(`$ inspect ${$("f-transcript").value} --search ${$("f-search").value}`, "log-cmd");
  setRunning(true);
  $("status-label").textContent = "Searching...";
  const result = await pywebview.api.start_inspect($("f-transcript").value, $("f-search").value);
  if (!result.ok) {
    setRunning(false);
    alert(result.error);
  }
});

// Starts one filtering pass and waits for it. Returns true on success.
async function renderPass(audio, transcript, rules, mode, output, dryRun, fixes, editsOut) {
  logLine(`$ ${dryRun ? "dry-run" : "run"} (${mode || "per-rule"} actions${fixes ? ", with verify fixes" : ""})`, "log-cmd");
  $("status-label").textContent = dryRun ? "Dry run..." : "Filtering...";
  const result = await pywebview.api.start_pipeline(audio, transcript, rules, mode, output, dryRun, fixes, editsOut);
  if (!result.ok) {
    alert(result.error);
    return false;
  }
  return waitForJob();
}

// Re-transcribes the output and compares it with the source transcript.
// With fixesOut, writes what it found there. Returns true on success.
async function verifyPass(paths, fixesOut, round) {
  logLine(`--- verify pass ${round}: re-transcribing the output ---`, "log-cmd");
  const transcribed = await startTranscribe(paths.output, false);
  if (!transcribed || !(await waitForJob())) return false;
  setRunning(true);
  logLine(`$ verify ${paths.output}`, "log-cmd");
  $("status-label").textContent = "Comparing output with the original...";
  const result = await pywebview.api.start_verify(paths.edits, paths.output_transcript, fixesOut || "");
  if (!result.ok) {
    alert(result.error);
    return false;
  }
  return waitForJob();
}

async function runPipeline(dryRun) {
  if (jobRunning) return;
  if (
    !requireFields([
      ["Audiobook", $("f-audio").value],
      ["Rules file", $("f-rules").value],
    ])
  )
    return;
  const mode = document.querySelector('input[name="mode"]:checked').value;
  const audio = $("f-audio").value;
  const rules = $("f-rules").value;
  setRunning(true);
  setProgress(0);
  try {
    // No transcript yet: transcribe first, so Run is a single click from audiobook to output.
    if (!$("f-transcript").value.trim()) {
      const transcriptPath = await startTranscribe(audio);
      if (!transcriptPath || !(await waitForJob())) return;
      setRunning(true);
    }
    const transcript = await autoSplitFusedWords($("f-transcript").value, audio, rules);
    if (!transcript) return;
    setRunning(true);

    const verify = !dryRun && $("f-verify").checked;
    const paths = await pywebview.api.verify_paths(audio, $("f-output").value);
    const editsOut = verify ? paths.edits : "";
    if (!(await renderPass(audio, transcript, rules, mode, $("f-output").value, dryRun, "", editsOut))) return;
    if (!verify) return;
    setRunning(true);

    const autofix = $("f-autofix").checked;
    if (!(await verifyPass(paths, autofix ? paths.fixes : "", 1))) return;
    if (!autofix) return;
    const fixCount = await pywebview.api.count_fixes(paths.fixes);
    if (!fixCount) {
      $("status-label").textContent = "Done: verify found nothing to fix";
      return;
    }
    setRunning(true);
    logLine(`--- applying ${fixCount} fix(es) from verify and filtering again ---`, "log-cmd");
    if (!(await renderPass(audio, transcript, rules, mode, $("f-output").value, false, paths.fixes, paths.edits))) return;
    setRunning(true);
    // Final check reports only, so a fix that didn't take can't loop forever.
    if (await verifyPass(paths, "", 2)) {
      $("status-label").textContent = "Done: verified twice; see the log for anything left";
    }
  } finally {
    setRunning(false);
  }
}

$("btn-dryrun").addEventListener("click", () => runPipeline(true));
$("btn-run").addEventListener("click", () => runPipeline(false));
$("btn-cancel").addEventListener("click", async () => {
  await pywebview.api.cancel();
  logLine("(cancelled)");
});

// ---------- rules tab: card-based editor ----------

const WILDCARD = "*";

function formatPosition(value) {
  if (value === WILDCARD) return WILDCARD;
  if (Array.isArray(value)) return value.join(", ");
  return String(value);
}

function parsePosition(text) {
  const trimmed = text.trim();
  if (!trimmed) throw new Error("a position can't be empty");
  if (trimmed === WILDCARD) return WILDCARD;
  const parts = trimmed
    .split(",")
    .map((p) => p.trim())
    .filter((p) => p.length > 0);
  if (!parts.length) throw new Error("a position can't be empty");
  return parts.length === 1 ? parts[0] : parts;
}

function makePositionRow(card, initialText) {
  const row = el("div", "position-row");
  const radio = document.createElement("input");
  radio.type = "radio";
  radio.name = card.dataset.radioGroup;
  const input = document.createElement("input");
  input.type = "text";
  input.value = initialText || "";
  input.placeholder = "word, or comma, separated, variants, or *";
  const removeBtn = el("button", "btn icon", "✕");
  removeBtn.type = "button";
  removeBtn.addEventListener("click", () => {
    const rows = card.querySelector(".positions").children;
    if (rows.length <= 1) {
      alert("A rule needs at least one word position.");
      return;
    }
    const wasChecked = radio.checked;
    row.remove();
    if (wasChecked) {
      const first = card.querySelector(".position-row input[type=radio]");
      if (first) first.checked = true;
    }
  });
  row.append(radio, input, removeBtn);
  return row;
}

let ruleCardCounter = 0;

const RULE_ACTIONS = [
  ["", "Default"],
  ["cut", "Cut"],
  ["mute", "Mute"],
  ["beep", "Beep"],
  ["replace", "Replace"],
];

// Per-rule action pills, plus a clip picker (Replace only) and a padding override.
function makeActionRow(card, rule) {
  const row = el("div", "rule-action-row");
  row.appendChild(el("span", "field-label", "Action"));
  const groupName = `action-${card.dataset.radioGroup}`;
  RULE_ACTIONS.forEach(([value, label]) => {
    const pill = el("label", "pill");
    const radio = document.createElement("input");
    radio.type = "radio";
    radio.name = groupName;
    radio.value = value;
    radio.checked = (rule.action || "") === value;
    radio.addEventListener("change", updateClipVisibility);
    pill.append(radio, el("span", null, label));
    row.appendChild(pill);
  });

  const clipInput = document.createElement("input");
  clipInput.type = "text";
  clipInput.className = "clip-input";
  clipInput.placeholder = "Replacement clip (blank = default replace clip)";
  clipInput.value = rule.replace_with || "";
  const clipBtn = el("button", "btn", "Browse…");
  clipBtn.type = "button";
  clipBtn.addEventListener("click", async () => {
    const path = await pywebview.api.pick_clip();
    if (path) clipInput.value = path;
  });

  const paddingInput = document.createElement("input");
  paddingInput.type = "text";
  paddingInput.className = "small";
  paddingInput.placeholder = "default";
  paddingInput.title = "Padding in seconds for this rule (blank = the default for its action)";
  paddingInput.value = rule.padding !== undefined && rule.padding !== null ? rule.padding : "";

  row.append(clipInput, clipBtn, el("span", "field-label", "Padding (s)"), paddingInput);

  function updateClipVisibility() {
    const isReplace = row.querySelector(`input[name="${groupName}"]:checked`).value === "replace";
    clipInput.style.display = isReplace ? "" : "none";
    clipBtn.style.display = isReplace ? "" : "none";
  }
  updateClipVisibility();

  card._actionGroup = groupName;
  card._clipInput = clipInput;
  card._paddingInput = paddingInput;
  return row;
}

function createRuleCard(rule) {
  ruleCardCounter += 1;
  const card = el("div", "rule-card");
  card.dataset.radioGroup = `remove-index-${ruleCardCounter}`;

  const header = el("div", "rule-card-header");
  const nameInput = document.createElement("input");
  nameInput.type = "text";
  nameInput.placeholder = "Name (optional)";
  nameInput.value = (rule && rule.name) || "";
  nameInput.className = "rule-name";
  const deleteBtn = el("button", "btn danger", "✕ Delete");
  deleteBtn.type = "button";
  deleteBtn.addEventListener("click", () => card.remove());
  header.append(nameInput, deleteBtn);

  const hint = el(
    "div",
    "rule-card-hint",
    "One row per word that must appear in order. A single word, comma-separated variants, or * for any word. The selected radio marks the word that gets removed."
  );

  const actionRow = makeActionRow(card, rule || {});

  const positions = el("div", "positions");
  const words = (rule && rule.words && rule.words.length ? rule.words : [""]).map(formatPosition);
  words.forEach((text, i) => {
    const row = makePositionRow(card, text === WILDCARD ? WILDCARD : text);
    if (i === (rule ? rule.remove_index || 0 : 0)) {
      row.querySelector("input[type=radio]").checked = true;
    }
    positions.appendChild(row);
  });
  if (!positions.children.length) {
    const row = makePositionRow(card, "");
    row.querySelector("input[type=radio]").checked = true;
    positions.appendChild(row);
  } else if (!card.querySelector(".position-row input[type=radio]:checked")) {
    positions.children[0].querySelector("input[type=radio]").checked = true;
  }

  const footer = el("div", "rule-card-footer");
  const addWordBtn = el("button", "btn", "+ Add word");
  addWordBtn.type = "button";
  addWordBtn.addEventListener("click", () => positions.appendChild(makePositionRow(card, "")));
  const errorLabel = el("span", "rule-error", "");
  footer.append(addWordBtn, errorLabel);

  card.append(header, actionRow, hint, positions, footer);
  card._errorLabel = errorLabel;
  return card;
}

function cardToRule(card) {
  const rows = Array.from(card.querySelectorAll(".position-row"));
  const words = rows.map((row) => parsePosition(row.querySelector("input[type=text]").value));
  const checkedIndex = rows.findIndex((row) => row.querySelector("input[type=radio]").checked);
  const removeIndex = checkedIndex === -1 ? 0 : checkedIndex;
  if (words[removeIndex] === WILDCARD) {
    throw new Error("remove_index can't point at a wildcard ('*') position");
  }
  const rule = { words, remove_index: removeIndex };
  const name = card.querySelector(".rule-name").value.trim();
  if (name) rule.name = name;
  const action = card.querySelector(`input[name="${card._actionGroup}"]:checked`).value;
  if (action) rule.action = action;
  const clip = card._clipInput.value.trim();
  if (action === "replace" && clip) rule.replace_with = clip;
  const paddingText = card._paddingInput.value.trim();
  if (paddingText) {
    const padding = parseFloat(paddingText);
    if (Number.isNaN(padding) || padding < 0) throw new Error("padding must be a number of seconds");
    rule.padding = padding;
  }
  return rule;
}

function renderCards(rules) {
  const container = $("cards");
  container.innerHTML = "";
  if (!rules.length) {
    container.appendChild(el("div", "empty-hint", "No rules yet — click “+ Add Rule” to create one."));
    return;
  }
  rules.forEach((rule) => container.appendChild(createRuleCard(rule)));
}

function loadDocumentIntoUI(document_) {
  const defaults = document_.defaults || {};
  const mode = defaults.mode || "cut";
  document.querySelector(`input[name="r-mode"][value="${mode}"]`).checked = true;
  const padding = defaults.padding || {};
  $("r-padding-cut").value = padding.cut !== undefined ? padding.cut : 0.03;
  $("r-padding-mute").value = padding.mute !== undefined ? padding.mute : 0.05;
  $("r-replace-with").value = defaults.replace_with || "";
  const beep = defaults.beep || {};
  document.querySelector(`input[name="r-beep-wave"][value="${beep.waveform || "sine"}"]`).checked = true;
  $("r-beep-freq").value = beep.frequency !== undefined ? beep.frequency : 1000;
  $("r-beep-volume").value = Math.round((beep.volume !== undefined ? beep.volume : 1) * 100);
  renderCards(document_.rules || []);
  renderFusedWords(document_.fused_words || {});
}

// ---------- fused words editor ----------

function makeFusedWordRow(fusedWord, splitAs) {
  const row = el("div", "fused-word-row");
  const fusedInput = document.createElement("input");
  fusedInput.type = "text";
  fusedInput.placeholder = "fused word, e.g. kitkat";
  fusedInput.value = fusedWord || "";
  const arrow = el("span", "fused-word-arrow", "→ split as →");
  const splitInput = document.createElement("input");
  splitInput.type = "text";
  splitInput.placeholder = "split words, e.g. gadzooks oops";
  splitInput.value = splitAs || "";
  const removeBtn = el("button", "btn icon", "✕");
  removeBtn.type = "button";
  removeBtn.addEventListener("click", () => row.remove());
  row.append(fusedInput, arrow, splitInput, removeBtn);
  row._fusedInput = fusedInput;
  row._splitInput = splitInput;
  return row;
}

function renderFusedWords(fusedWords) {
  const container = $("fused-words-rows");
  container.innerHTML = "";
  Object.entries(fusedWords).forEach(([key, value]) => container.appendChild(makeFusedWordRow(key, value)));
}

function collectFusedWords() {
  const rows = Array.from($("fused-words-rows").querySelectorAll(".fused-word-row"));
  const result = {};
  for (const row of rows) {
    const key = row._fusedInput.value.trim().toLowerCase();
    const value = row._splitInput.value.trim();
    if (!key && !value) continue;
    if (!key || !value) throw new Error("Each fused word needs both a fused form and a split-as value.");
    result[key] = value;
  }
  return result;
}

// ---------- beep settings ----------

function readBeepSettings() {
  const frequency = parseFloat($("r-beep-freq").value);
  const volumePercent = parseFloat($("r-beep-volume").value);
  if (Number.isNaN(frequency) || frequency < 20 || frequency > 20000) {
    throw new Error("Beep pitch must be between 20 and 20000 Hz");
  }
  if (Number.isNaN(volumePercent) || volumePercent < 0) throw new Error("Beep volume must be a positive percentage");
  return {
    waveform: document.querySelector('input[name="r-beep-wave"]:checked').value,
    frequency,
    volume: volumePercent / 100,
  };
}

// Plays half a second of the beep. WebAudio's oscillator types are the same
// four waveforms ffmpeg renders, and its gain matches render.BEEP_LEVEL.
$("btn-beep-preview").addEventListener("click", () => {
  let beep;
  try {
    beep = readBeepSettings();
  } catch (err) {
    alert(err.message);
    return;
  }
  const ctx = new (window.AudioContext || window.webkitAudioContext)();
  const osc = ctx.createOscillator();
  const gain = ctx.createGain();
  osc.type = beep.waveform;
  osc.frequency.value = beep.frequency;
  gain.gain.value = 0.125 * beep.volume;
  osc.connect(gain).connect(ctx.destination);
  osc.start();
  osc.stop(ctx.currentTime + 0.5);
  osc.onended = () => ctx.close();
});

$("btn-pick-default-clip").addEventListener("click", async () => {
  const path = await pywebview.api.pick_clip();
  if (path) $("r-replace-with").value = path;
});

$("btn-add-fused-word").addEventListener("click", () => {
  $("fused-words-rows").appendChild(makeFusedWordRow("", ""));
});

async function loadRulesFrom(path) {
  const result = await pywebview.api.load_rules(path);
  if (!result.ok) {
    alert(result.error);
    return;
  }
  loadDocumentIntoUI(result.document);
}

$("btn-rules-browse").addEventListener("click", async () => {
  const path = await pywebview.api.pick_rules();
  if (!path) return;
  $("r-path").value = path;
  $("f-rules").value = path;
  await loadRulesFrom(path);
});

$("btn-rules-load").addEventListener("click", () => {
  const path = $("r-path").value.trim();
  loadRulesFrom(path);
});

$("btn-rules-new").addEventListener("click", () => {
  const cardsPresent = $("cards").querySelector(".rule-card");
  if (cardsPresent && !confirm("Discard the current rule list and start a new one?")) return;
  $("r-path").value = "";
  loadDocumentIntoUI({ defaults: { mode: "cut", padding: { cut: 0.03, mute: 0.05 } }, rules: [] });
});

$("btn-add-rule").addEventListener("click", () => {
  const container = $("cards");
  const emptyHint = container.querySelector(".empty-hint");
  if (emptyHint) emptyHint.remove();
  container.appendChild(createRuleCard(null));
});

$("btn-save-rules").addEventListener("click", async () => {
  let path = $("r-path").value.trim();
  if (!path) {
    path = await pywebview.api.pick_save_rules_path();
    if (!path) return;
    $("r-path").value = path;
  }

  const paddingCut = parseFloat($("r-padding-cut").value);
  const paddingMute = parseFloat($("r-padding-mute").value);
  if (Number.isNaN(paddingCut) || Number.isNaN(paddingMute)) {
    alert("Padding values must be numbers");
    return;
  }

  const cards = Array.from($("cards").querySelectorAll(".rule-card"));
  const rules = [];
  let hadError = false;
  cards.forEach((card) => {
    card._errorLabel.textContent = "";
    try {
      rules.push(cardToRule(card));
    } catch (err) {
      card._errorLabel.textContent = err.message;
      hadError = true;
    }
  });
  if (hadError) {
    alert("Fix the highlighted rule card(s) before saving.");
    return;
  }

  let fusedWords;
  try {
    fusedWords = collectFusedWords();
  } catch (err) {
    alert(err.message);
    return;
  }

  const defaults = {
    mode: document.querySelector('input[name="r-mode"]:checked').value,
    padding: { cut: paddingCut, mute: paddingMute },
  };
  const defaultClip = $("r-replace-with").value.trim();
  if (defaultClip) defaults.replace_with = defaultClip;
  let beep;
  try {
    beep = readBeepSettings();
  } catch (err) {
    alert(err.message);
    return;
  }
  defaults.beep = beep;
  const document_ = {
    defaults,
    rules,
    fused_words: fusedWords,
  };
  const result = await pywebview.api.save_rules(path, document_);
  if (!result.ok) {
    alert(result.error);
    return;
  }
  $("f-rules").value = path;
  alert(`Saved ${rules.length} rule(s) to:\n${path}`);
});

// ---------- updates ----------

const updateButton = $("btn-update");
let updateVersion = null;
let updateRestartReady = false;

async function checkForUpdate(silent) {
  updateButton.disabled = true;
  updateButton.textContent = "Checking\u2026";
  const result = await pywebview.api.check_update();
  updateButton.disabled = false;
  if (!result.ok) {
    updateButton.textContent = "Check for updates";
    if (!silent) alert(result.error);
    return;
  }
  if (result.newer) {
    updateVersion = result.latest;
    updateButton.textContent = `Update to v${result.latest}`;
    updateButton.classList.add("accent");
  } else {
    updateButton.textContent = "Up to date";
    if (!silent) alert("bowdler is up to date.");
  }
}

async function installUpdate() {
  if (jobRunning) {
    alert("Wait for the running job to finish first.");
    return;
  }
  updateButton.disabled = true;
  updateButton.textContent = "Installing\u2026";
  const result = await pywebview.api.install_update(updateVersion);
  updateButton.disabled = false;
  if (!result.ok) {
    updateButton.textContent = `Update to v${updateVersion}`;
    alert(result.error);
    return;
  }
  updateRestartReady = true;
  updateButton.textContent = "Restart to finish";
}

updateButton.addEventListener("click", async () => {
  if (updateRestartReady) {
    const result = await pywebview.api.restart_app();
    if (!result.ok) alert(result.error);
  } else if (updateVersion) {
    await installUpdate();
  } else {
    await checkForUpdate(false);
  }
});

async function setUpUpdates() {
  const info = await pywebview.api.get_version();
  $("version-label").textContent = `v${info.version}`;
  // A git checkout updates with git.
  if (info.kind !== "self" && info.kind !== "appimage") return;
  updateButton.hidden = false;
  await checkForUpdate(true);
}

// ---------- startup ----------

window.addEventListener("pywebviewready", async () => {
  setUpUpdates();
  const defaultRules = await pywebview.api.get_default_rules_path();
  if (defaultRules) {
    $("f-rules").value = defaultRules;
    $("r-path").value = defaultRules;
    await loadRulesFrom(defaultRules);
  } else {
    loadDocumentIntoUI({ defaults: { mode: "cut", padding: { cut: 0.03, mute: 0.05 } }, rules: [] });
  }
});
