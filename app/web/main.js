"use strict";
const $ = (id) => document.getElementById(id);
const groups = {
  repair: ["AI 人声修复", "根据录音问题选择工具，处理后可在同一位置对比原声。", "开始修复"],
  separate: ["声音分离", "从影视原声中分离对白、配乐和音效，或将歌曲拆成六轨。", "开始分离"],
  asr: ["语音转文字", "转录录音，校对说话人和文字，导出文稿或字幕。", "开始转录"],
  music: ["音乐创作", "从文字开始，或跟随参考歌曲的旋律重新编曲。", "生成音乐"],
  speak: ["文字生成", "输入台词，选择预设音色直接朗读，无需上传录音。", "生成语音"],
  design: ["音色设计", "用文字描述一个新声音，试听后选它来读新的台词。", "生成候选音色"],
  edit: ["局部改词", "在已有对白中替换台词，保留角色的声音和上下文。", "生成改词音频"],
  voice: ["音色转换", "用 Seed-VC 替换已有对白的音色，保留原来的台词和节奏。", "转换音色"],
  tts: ["音色克隆 · Qwen", "上传角色参考音频，输入新台词，用同一音色重新配音。", "生成配音"],
};
const drafts = {},
  filesByGroup = {},
  selected = {},
  working = {},
  tasks = {};
let {account, pageId, updateSource, models, sources, installable, manageModels, gpu, settings, inventory, shared, privateMusic, windowsVersion} = JSON.parse($("config").textContent);
const musicStorage = "orange-music-" + pageId;
let musicKey = "";
if (account.guest) {
  $("history").hidden = true;
  try {
    const saved = JSON.parse(localStorage.getItem("orange-guest-settings"));
    if (saved && Array.isArray(saved.disabled)) Object.assign(settings, saved);
  } catch {}
}
$("idle").closest("label").hidden = $("release").hidden = !account.admin;
$("folder").hidden = shared;
async function workbenchRequest(headers, body = "") {
  const res = await fetch("/", {method: "POST", headers: {...headers, "X-Page": pageId}, body});
  if (res.status === 401) location.reload();
  return res;
}
if (privateMusic) {
  const match = location.hash.match(/^#music\/([a-zA-Z0-9_-]{24,})$/);
  if (match) history.replaceState(null, "", "#music");
  musicKey = match?.[1] || "";
  try {
    if (musicKey) sessionStorage.setItem(musicStorage, musicKey);
    else musicKey = sessionStorage.getItem(musicStorage) || "";
  } catch {}
  if (!musicKey) {
    document.querySelector('nav a[href="#music"]').hidden = true;
    document.querySelector('.guide-list a[href="#music"]').hidden = true;
    delete groups.music;
    for (const id of Object.keys(models)) {
      if (models[id].group === "music" || id === "sheetsage2") delete models[id];
    }
  }
}
let
  group = "speak",
  model = "",
  peaks = null,
  waveVersion = 0;
const player = $("result");
const score = createScore();
const transcript = createTranscript();
function restoreModels() {
  if (settings.remember) {
    for (const [key, id] of Object.entries(settings.selected || {})) {
      if (models[id]?.group === key) selected[key] = id;
    }
  }
}
async function saveSettings() {
  const data = JSON.stringify({...settings, selected: settings.remember ? selected : {}});
  try {
    if (account.guest) {
      localStorage.setItem("orange-guest-settings", data);
      return true;
    }
    const res = await workbenchRequest({"X-Workbench": "settings"}, data);
    if (!res.ok) throw Error();
    return true;
  } catch {
    $("release-note").textContent = tr("设置未保存，请检查存储权限。");
    clearTimeout(noteTimer);
    noteTimer = setTimeout(() => { $("release-note").textContent = ""; }, 4000);
  }
}

const dialog = $("preferences");
$("settings").onclick = () => {
  $("language").value = settings.language;
  $("remember-model").checked = settings.remember;
  $("idle").value = settings.idle;
  $("auto-updates").checked = settings.autoUpdates;
  profile.settings();
  dialog.showModal();
};
$("cancel-settings").onclick = () => dialog.close();
$("settings-form").onsubmit = (event) => {
  event.preventDefault();
  const changed = settings.language !== $("language").value;
  settings.language = $("language").value;
  settings.remember = $("remember-model").checked;
  settings.idle = Number($("idle").value);
  settings.autoUpdates = $("auto-updates").checked;
  dialog.close();
  saveSettings();
  updates.refresh();
  if (changed) {
    translatePage();
    $("candidates").replaceChildren();
    {
      const advanced = $("advanced").open;
      const loop = $("clip-loop")?.checked;
      selectGroup(group);
      $("advanced").open = advanced;
      if ($("clip-loop")) $("clip-loop").checked = loop;
    }
  }
  paintModel();
};

function element(tag, cls, text) {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (text !== undefined) el.textContent = tr(text);
  return el;
}
function timeLabel(s) {
  return String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(Math.floor(s % 60)).padStart(2, "0");
}
function paint() {
  drawWave($("wave"), peaks, player.duration ? player.currentTime / player.duration : 0);
}
function drawWave(c, samples, fraction) {
  const d = window.devicePixelRatio || 1,
    w = Math.max(1, c.clientWidth),
    h = c.clientHeight;
  c.width = w * d;
  c.height = h * d;
  const ctx = c.getContext("2d");
  ctx.scale(d, d);
  ctx.lineWidth = 1;
  ctx.strokeStyle = "#4f3d31";
  ctx.beginPath();
  for (let x = 0; x < w; x += 24) {
    ctx.moveTo(x, 0);
    ctx.lineTo(x, h);
  }
  for (let y = (h / 2) % 24; y < h; y += 24) {
    ctx.moveTo(0, y);
    ctx.lineTo(w, y);
  }
  ctx.stroke();
  ctx.strokeStyle = "#87695a";
  ctx.beginPath();
  ctx.moveTo(0, h / 2);
  ctx.lineTo(w, h / 2);
  ctx.stroke();
  if (!samples) return;
  const bars = Math.floor(w / 3);
  for (let i = 0; i < bars; i++) {
    const v = samples[Math.floor((i / bars) * samples.length)] * h * 0.45;
    ctx.fillStyle = i / bars < fraction ? "#ffd292" : "#ff8b41";
    ctx.fillRect(i * 3, h / 2 - v, 2, Math.max(v * 2, 1));
  }
}
function getPeaks(buffer) {
  const result = new Float32Array(640);
  for (let channel = 0; channel < buffer.numberOfChannels; channel++) {
    const data = buffer.getChannelData(channel);
    for (let i = 0; i < data.length; i++) {
      const bin = Math.floor(i * result.length / data.length);
      result[bin] = Math.max(result[bin], Math.abs(data[i]));
    }
  }
  const max = Math.max(...result, 0.01);
  return result.map(x => x / max);
}
async function waveform(url) {
  const ticket = ++waveVersion;
  try {
    const response = await fetch(url);
    if (!response.ok) return;
    const bytes = await response.arrayBuffer();
    const context = new OfflineAudioContext(1, 1, 24000);
    const buffer = await context.decodeAudioData(bytes);
    if (ticket === waveVersion) {
      peaks = getPeaks(buffer);
      paint();
    }
  } catch {
    /* Native playback remains available when Web Audio cannot decode. */
  }
}
// F5 edits use the same two centisecond values for the controls, playback and form.
let clip, audioContext;
function mountClip() {
  const audioFiles = filesByGroup[group];
  const fileInput = $("in-source"), audio = fileInput.closest(".field").querySelector("audio");
  const panel = $("clip-template").content.firstElementChild.cloneNode(true);
  fileInput.closest(".field").after(panel);
  const track = $("clip-track"), tools = $("clip-tools"), hint = $("clip-hint");
  const start = $("in-start"), end = $("in-end"), loop = $("clip-loop");
  const original = $("play-original"), preview = $("play-clip");
  const handles = [$("clip-start"), $("clip-end")];
  let buffer, total, left, right, node, mode, offset, since, frame, position = 0;
  const seconds = ticks => (ticks / 100).toFixed(2);
  const percent = ticks => (100 * ticks / total) + "%";
  const clamp = (v, min, max) => Math.max(min, Math.min(max, v));

  function cursor(time) {
    position = time;
    $("clip-position").textContent = seconds(time);
    $("clip-cursor").style.left = percent(time);
  }
  function stop() {
    cancelAnimationFrame(frame);
    if (node) {
      node.onended = null;
      node.stop();
      node = null;
    }
    mode = null;
    original.classList.remove("playing");
    preview.classList.remove("playing");
    original.textContent = tr("播放原声");
    preview.textContent = tr("试听选区");
  }
  function tick() {
    const time = offset + (audioContext.currentTime - since) * 100;
    cursor(node.loop ? left + (time - left) % (right - left) : Math.min(time, mode === preview ? right : total));
    frame = requestAnimationFrame(tick);
  }
  function play(button) {
    stop();
    player.pause();
    audioContext ??= new AudioContext();
    audioContext.resume();
    mode = button;
    const selected = mode === preview, limit = selected ? right : total;
    offset = selected ? left : position >= total - 1 ? 0 : position;
    node = audioContext.createBufferSource();
    node.buffer = buffer;
    node.connect(audioContext.destination);
    node.loop = selected && loop.checked;
    node.loopStart = left / 100;
    node.loopEnd = right / 100;
    node.onended = () => { stop(); cursor(selected ? limit : 0); };
    since = audioContext.currentTime;
    if (node.loop) node.start(since, offset / 100);
    else node.start(since, offset / 100, (limit - offset) / 100);
    mode.classList.add("playing");
    mode.textContent = selected ? tr("停止试听") : tr("暂停原声");
    tick();
  }
  original.onclick = () => mode === original ? stop() : play(original);
  preview.onclick = () => mode === preview ? stop() : play(preview);
  loop.onchange = () => { if (mode === preview) play(preview); };

  function range(a, b, writeInputs = true) {
    left = a;
    right = b;
    if (writeInputs) {
      start.value = seconds(a);
      end.value = seconds(b);
    }
    start.max = seconds(total - 5);
    end.max = seconds(total);
    preview.disabled = false;
    end.setCustomValidity("");
    $("clip-span").style.left = percent(a);
    $("clip-span").style.width = percent(b - a);
    $("clip-length").textContent = seconds(b - a) + " " + tr("秒");
    handles.forEach((handle, i) => {
      handle.style.left = percent(i ? b : a);
      handle.setAttribute("aria-valuenow", seconds(i ? b : a));
      handle.setAttribute("aria-valuemin", seconds(i ? a + 5 : 0));
      handle.setAttribute("aria-valuemax", seconds(i ? total : b - 5));
    });
    if (mode === preview) play(preview);
  }
  function adjust(i, time) {
    if (i === 0) range(clamp(time, 0, right - 5), right);
    else range(left, clamp(time, left + 5, total));
  }
  [start, end].forEach((input, i) => {
    const field = input.closest(".field");
    field.querySelector(".hint")?.remove();
    const row = element("div", "clip-time"), mark = element("button", "", i ? tr("设为终点") : tr("设为起点"));
    mark.type = "button";
    mark.title = tr("使用当前播放位置");
    mark.hidden = true;
    mark.onclick = () => {
      const t = Math.round(position);
      // Marking in beyond the old selection starts a new interval.
      if (!i && t > right - 5) range(Math.min(t, total - 5), total);
      else if (i && t < left + 5) range(0, Math.max(5, t));
      else adjust(i, t);
    };
    field.append(row);
    row.append(input, mark);
    $("clip-times").append(field);
    input.oninput = () => {
      if (!buffer) return;
      const a = Math.round(start.valueAsNumber * 100), b = Math.round(end.valueAsNumber * 100);
      end.setCustomValidity(b - a < 5 ? tr("终点需比起点至少晚 0.05 秒。") : "");
      if (!start.validity.valid || !end.validity.valid) {
        if (mode === preview) stop();
        preview.disabled = true;
        return;
      }
      range(a, b, false);
    };
    handles[i].onkeydown = e => {
      const step = e.shiftKey ? 10 : 1, value = i ? right : left;
      const next = {ArrowLeft: value - step, ArrowRight: value + step, Home: 0, End: total}[e.key];
      if (next === undefined) return;
      e.preventDefault();
      adjust(i, next);
    };
  });

  track.onpointerdown = e => {
    if (!e.isPrimary || e.button !== 0) return;
    const box = track.getBoundingClientRect();
    const at = x => clamp(Math.round((x - box.left) * total / box.width), 0, total);
    const anchor = at(e.clientX);
    let i = handles.indexOf(e.target), moved = false;
    if (i >= 0 && Math.max(Math.abs(anchor - left), Math.abs(anchor - right)) * box.width / total < 12)
      i = e.clientY < box.top + box.height / 2 ? 0 : 1;
    const resume = mode === preview;
    if (resume) stop();
    track.setPointerCapture(e.pointerId);
    track.onpointermove = ev => {
      if (ev.pointerId !== e.pointerId || (!moved && Math.abs(ev.clientX - e.clientX) < 2)) return;
      moved = true;
      const t = at(ev.clientX);
      if (i >= 0) adjust(i, t);
      else if (Math.abs(t - anchor) >= 5) range(Math.min(anchor, t), Math.max(anchor, t));
    };
    track.onpointerup = ev => {
      if (ev.pointerId !== e.pointerId) return;
      if (i < 0 && !moved) {
        cursor(anchor);
        if (mode === original) play(original);
      } else if (resume) play(preview);
    };
    track.onlostpointercapture = () => { track.onpointermove = track.onpointerup = null; };
  };

  const emptyHint = hint.textContent;
  const marks = panel.querySelectorAll(".clip-time button");
  function load() {
    stop();
    const file = fileInput.files[0];
    buffer = null;
    audio.hidden = tools.hidden = true;
    marks.forEach(b => b.hidden = true);
    fileInput.setCustomValidity("");
    end.setCustomValidity("");
    start.max = "29.98";
    end.max = "30";
    hint.textContent = emptyHint;
    if (!file) return;
    // A source can also be replaced from the Seed-VC tab.
    if (!audioFiles.source.hasRange) {
      start.value = "0";
      end.value = "1";
      audioFiles.source.hasRange = true;
    }
    hint.textContent = tr("正在读取原声…");
    const active = () => panel.isConnected && fileInput.files[0] === file;
    function reject(message) {
      hint.textContent = message;
      fileInput.setCustomValidity(message);
    }
    if (file.size > 48 * 1024 ** 2) return reject(tr("请选择小于 48 MB 的原声。"));
    const durationHint = tr("请选择 0.2 到 30 秒的原声。");
    async function decode() {
      audio.onloadedmetadata = audio.onerror = null;
      if (!active()) return;
      if (Number.isFinite(audio.duration) && audio.duration > 30.1) return reject(durationHint);
      try {
        const decoded = await new OfflineAudioContext(1, 1, 48000).decodeAudioData(await file.arrayBuffer());
        if (!active()) return;
        if (decoded.duration < 0.2 || decoded.duration > 30.001) return reject(durationHint);
        buffer = decoded;
      } catch {
        if (active()) {
          audio.hidden = false;
          hint.textContent = tr("浏览器无法绘制波形。可手填秒数，或转成 30 秒内的 WAV 再试。");
        }
        return;
      }
      total = Math.floor(buffer.duration * 100 + 1e-6);
      const a = Math.round(start.valueAsNumber * 100), b = Math.round(end.valueAsNumber * 100);
      if (a >= 0 && a + 5 <= b && b <= total) range(a, b);
      else range(0, Math.min(100, total));
      tools.hidden = false;
      marks.forEach(b => b.hidden = false);
      $("clip-total").textContent = seconds(total);
      cursor(0);
      drawWave($("clip-wave"), getPeaks(buffer), 0);
      hint.textContent = tr("点击波形定位，拖动框选或调整两端。可边听原声边标记起止点。");
    }
    audio.onloadedmetadata = audio.onerror = decode;
    audio.load();
  }
  fileInput.addEventListener("change", load);
  if (fileInput.files.length) load();
  return {stop};
}

function draftKey() {
  if (model.startsWith("ace-")) return "music";
  if (model === "f5-ja") return "f5";
  const tool = models[model].group;
  return tool === "speak" || tool === "tts" ? tool : model;
}
function remember() {
  if (!model) return;
  const key = draftKey();
  drafts[key] ??= {};
  for (const f of models[model].fields) {
    const input = $("in-" + f.key);
    if (input && f.type !== "audio") drafts[key][f.key] = input.value;
  }
}
function assignFile(input, file) {
  const data = new DataTransfer();
  data.items.add(file);
  input.files = data.files;
  input.dispatchEvent(new Event("change"));
}
function field(f, previous) {
  const box = element("div", "field"),
    id = "in-" + f.key,
    label = element("label", "label", f.label);
  label.htmlFor = id;
  box.append(label);
  if (f.type === "audio") {
    const audioFiles = filesByGroup[group] ??= {};
    const drop = element("label", "drop"),
      icon = element("span", "upload-icon", "↑"),
      name = element("span", "", "选择或拖入音频");
    const input = element("input");
    input.type = "file";
    input.accept = "audio/*,.m4a,.flac,.ogg,.aif,.aiff";
    if (group === "separate" || group === "repair") input.accept += ",video/mp4,.mp4";
    input.id = id;
    input.name = f.key;
    input.required = true;
    drop.htmlFor = id;
    drop.append(icon, name, input);
    box.append(drop);
    const audio = element("audio", "preview");
    audio.controls = true;
    audio.hidden = true;
    audio.preload = "metadata";
    if (group === "separate") audio.onplay = () => {
      for (const track of document.querySelectorAll(".track audio")) track.pause();
    };
    if (group === "repair") {
      audio.onplay = () => {
        player.pause();
        $("compare").textContent = tr("听修复后");
      };
      audio.onpause = () => { $("compare").textContent = tr("对比原声"); };
    }
    box.append(audio);
    if (f.key === "reference") profile.reference(box, input);
    input.addEventListener("change", () => {
      const file = input.files[0];
      const old = audioFiles[f.key];
      if (old?.file !== file) {
        if (group === "tts" && old) transcript.clearReference();
        if (old && (group === "asr" || group === "separate" || group === "repair")) {
          clearTask(group);
          renderResult();
        }
        audio.removeAttribute("src");
        audio.load();
        if (old) URL.revokeObjectURL(old.url);
        audioFiles[f.key] = file && { file, url: URL.createObjectURL(file) };
      }
      if (!file) {
        name.textContent = tr("选择或拖入音频");
        audio.removeAttribute("src");
        audio.hidden = true;
        return;
      }
      name.textContent = file.name;
      audio.src = audioFiles[f.key].url;
      audio.hidden = false;
      $("error").textContent = "";
    });
    drop.ondragover = (e) => {
      e.preventDefault();
      drop.classList.add("over");
    };
    drop.ondragleave = () => drop.classList.remove("over");
    drop.ondrop = (e) => {
      e.preventDefault();
      drop.classList.remove("over");
      if (!input.disabled && e.dataTransfer.files[0]) {
        assignFile(input, e.dataTransfer.files[0]);
      }
    };
    if (audioFiles[f.key]) assignFile(input, audioFiles[f.key].file);
  } else {
    const input = element(f.type === "select" ? "select" : f.type === "text" ? "textarea" : "input");
    input.id = id;
    input.name = f.key;
    input.required = !f.optional;
    if (f.type === "select")
      for (const [val, text] of f.options) {
        const opt = element("option", "", text);
        opt.value = val;
        input.append(opt);
      }
    if (f.type === "text") {
      input.placeholder = tr(f.placeholder);
      input.maxLength = f.limit || 600;
      input.rows = 2;
    }
    if (f.type === "number") {
      input.type = "number";
      input.min = f.min;
      input.max = f.max;
      input.step = f.step;
    }
    input.value = previous ?? f.default;
    box.append(input);
  }
  if (f.key === "ref_text") {
    const row = element("div", "transcript-actions");
    box.prepend(row);
    row.append(label);
    transcript.mount(row);
  }
  if (f.hint) box.append(element("p", "hint", f.hint));
  return box;
}
function enabled(id) {
  return inventory[id]?.state === "ready" && !settings.disabled.includes(id);
}
function modelStatus(id) {
  const info = inventory[id];
  return info.state === "missing" ? "未安装" : info.state === "broken" ? "文件不完整" : enabled(id) ? "已启用" : "已停用";
}
function modelDetails(id) {
  const info = inventory[id], m = models[id];
  return [
    tr(m.group === "score" ? "自动扒谱" : groups[m.group][0]) + " · " + tr(m.name),
    tr(modelStatus(id)) + " · " + info.size + " GB · " + tr("建议显存") + " " + info.vram + " GB" + (info.version ? " · v" + info.version + "+" : ""),
    id === "groovamusic" ? tr("仅限非商业学术研究，从官方来源按需安装。") :
      id === "roformer" ? "models/roformer/bs-roformer-sw-q8_0.gguf" : info.archive,
  ];
}
$("save-models").onclick = () => {
  const sections = Object.keys(models).map(id => {
    const m = models[id], [name, status, install] = modelDetails(id);
    const purpose = m.group === "score" ? "从歌曲提取旋律与和弦，导出 ABC 乐谱。" : m.meta;
    const lines = [name, tr(purpose), status, install];
    lines.push(...Object.values(sources[id]));
    return lines.join("\r\n");
  });
  const text = [document.title, ...sections].join("\r\n\r\n");
  const link = element("a");
  link.href = URL.createObjectURL(new Blob(["\ufeff", text], {type: "text/plain;charset=utf-8"}));
  link.download = document.title + " - " + tr("模型清单") + ".txt";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 30000);
};
async function removeModel(id, button) {
  const name = tr(models[id].name);
  const prompt = shared
    ? "确认从服务器删除这个模型？所有用户都要等重新安装后才能使用。"
    : "确认从本机删除这个模型？下次使用需要重新安装。";
  if (!confirm(name + "\n\n" + tr(prompt) + "\n" + tr("会保留其他模型需要的文件和你的作品。"))) return;
  button.disabled = true;
  try {
    inventory = await control("remove-model", id);
    installFailures.delete(id);
    refreshModels();
    checkModel();
    $("scan-info").textContent = name + " · " + tr("已删除");
  } catch (err) {
    if (err.message === "409") return alert(tr("正在推理、下载或校验，请稍后再试。"));
    await scan();
    alert(tr("删除未完成，请检查文件是否被占用、目录是否可写或包含符号链接。"));
  } finally {
    button.disabled = false;
  }
}
function inventoryRow(id) {
  const info = inventory[id], m = models[id];
  const row = element("div", "model-row");
  const detail = element("div", "details");
  const [name, status] = modelDetails(id);
  const low = gpu.memory && gpu.memory < info.vram;
  detail.append(element("strong", "", name),
    element("small", info.state === "broken" || low ? "warning" : "", status));
  row.append(detail);
  if (info.state === "ready") {
    const verify = element("button", "secondary", "校验");
    verify.onclick = () => scan(id);
    const toggle = element("input");
    toggle.type = "checkbox";
    toggle.checked = enabled(id);
    toggle.setAttribute("role", "switch");
    toggle.setAttribute("aria-label", tr(m.name));
    toggle.onchange = async () => {
      const before = settings.disabled;
      settings.disabled = toggle.checked ? before.filter(k => k !== id) : [...before, id];
      if (!(await saveSettings())) settings.disabled = before;
      refreshModels();
    };
    const holder = element("label", "setting");
    holder.append(toggle);
    const controls = element("div", "model-controls");
    if (manageModels) controls.append(verify);
    controls.append(holder);
    row.append(controls);
  }
  if (manageModels && info.state !== "missing") {
    const remove = element("button", "secondary remove-model", "删除");
    remove.type = "button";
    remove.dataset.id = id;
    remove.setAttribute("aria-label", tr("删除") + " " + name);
    remove.onclick = () => removeModel(id, remove);
    const controls = row.querySelector(".model-controls");
    if (controls) controls.prepend(remove);
    else row.append(remove);
  }
  row.append(downloadOptions(id));
  return row;
}
function sourceLink(url, text) {
  const link = element("a", "", text);
  link.href = url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  return link;
}
const researchLicense = "https://huggingface.co/inclusionAI/GroovaMusic/blob/main/LICENSE.txt";
let researchAccepted = false;
function confirmResearch() {
  return researchAccepted ||= confirm(tr("我已阅读 GroovaMusic 许可，仅用于本人非商业学术研究评测，不用于生产、商用或为他人生成音乐。确认继续？"));
}
function canInstall(id) {
  return installable.includes(id) && inventory[id].state !== "ready" &&
    (manageModels || inventory[id].state === "missing");
}
const installFailures = new Map();
function installError(id, reason) {
  if (reason === "storage") return tr(shared
    ? "服务器无法读写模型文件，请联系管理员检查磁盘空间和目录权限。"
    : "无法读写模型文件，请检查磁盘空间和模型目录权限。");
  const problem = tr(reason === "network" ? "无法连接下载源，或下载中断。" :
    reason === "verification" ? "文件校验未通过，未安装该文件。" : "安装未完成。");
  if (id === "groovamusic") return problem + tr("请重试或使用下方官方链接。网盘不提供此模型。");
  if (!inventory[id].archive) return problem + tr("歌曲六轨没有网盘包，请重试或使用下方的原始文件链接。");
  return problem + tr(shared
    ? "请重试，或请管理员从网盘下载下方 ZIP，安装到服务器。"
    : "可在下方打开网盘，按文件名下载 ZIP 安装。");
}
function downloadOptions(id) {
  const box = document.createDocumentFragment();
  const files = Object.entries(sources[id]);
  const main = id.startsWith("seed-") ? "Seed-VC" : id;
  const url = (files.find(([name]) => name.startsWith(main + "/")) || files[0])[1];
  const zenodo = url.startsWith("https://zenodo.org/");
  const research = id === "groovamusic";
  const provider = research ? "Hugging Face + GitHub" + (windowsVersion ? " + PyPI" : "") :
    zenodo ? "Zenodo" : "Hugging Face";
  if (canInstall(id)) {
    const start = element("button", "primary install-model", shared ? "安装到服务器" : "安装到本机");
    start.type = "button";
    start.dataset.id = id;
    start.onclick = () => installModel(id);
    const note = element("small", "install-note");
    note.hidden = true;
    note.setAttribute("role", "status");
    const info = element("small", "auto-source", provider + " · " +
      tr("自动下载并校验 {n} 个文件").replace("{n}", files.length));
    if (id.startsWith("ace-")) info.append(" · ", sourceLink("/ace-license.txt", "查看 ACE 许可与使用政策 ↗"));
    if (id === "roformer") info.append(" · " + tr("歌曲六轨请先核对上游使用授权。"));
    if (research) info.append(" · ", sourceLink(researchLicense, "研究许可 ↗"));
    box.append(start, note, info);
  } else if (inventory[id].state !== "ready") {
    box.append(element("small", "warning", "请联系工作台管理员安装此模型，或选择其他可用模型。"));
  }

  const more = element("details", "model-sources");
  more.append(element("summary", "", "手动下载与来源"));
  const archive = inventory[id].archive;
  if (archive) {
    const drives = element("div", "source-links drive-links");
    for (const drive of document.querySelectorAll(".guide-links .drive")) {
      if ((id.startsWith("seed-") || id === "bandit") && drive.hostname === "pan.quark.cn") continue;
      drives.append(sourceLink(drive.href, drive.textContent));
    }
    more.append(element("code", "", "03_模型 / " + archive), drives, element("small", "", shared
      ? "网盘文件需在服务器上解压。下载到自己的电脑不会更改服务器。"
      : windowsVersion
      ? "把 ZIP 放在「启动.bat」旁，解压到当前文件夹，然后重新扫描。"
      : "把 ZIP 解压到含有 install.py 的项目目录，然后重新扫描。"));
  }
  const home = zenodo ? url.split("/files/")[0] : url.slice(0, url.lastIndexOf("/")).replace("/resolve/", "/tree/");
  const links = element("div", "source-links");
  if (research) {
    links.append(sourceLink("https://huggingface.co/inclusionAI/GroovaMusic", "Hugging Face ↗"),
      sourceLink("https://github.com/inclusionAI/GroovaMusic", "GitHub ↗"), sourceLink(researchLicense, "研究许可 ↗"));
    more.append(element("small", "", "手动安装时按下方路径保存文件。将 GitHub 源码压缩包改名为 groova.zip，保留压缩格式。"));
  } else links.append(sourceLink(home, tr("查看来源") + " · " + provider + " ↗"));
  if (id === "roformer" && !canInstall(id)) links.append(element("small", "", "歌曲六轨请先核对上游使用授权。"));
  const manual = element("details", "manual-files");
  manual.append(element("summary", "", tr("原始文件与路径") + " (" + files.length + ")"));
  manual.append(element("small", "", id === "f5-ja"
    ? "日语原始权重需要转换，请使用一键安装或网盘 ZIP。"
    : "手动安装时，请按下列路径保存所有文件，再重新扫描并校验。"));
  for (const [name, path] of files) {
    const row = element("div", "source-links");
    const label = path.endsWith(".pt") ? path.split("/").pop() : "models/" + name;
    row.append(sourceLink(research ? path : path + "?download=true", label));
    if (!zenodo && !research) row.append(sourceLink(path.replace("huggingface.co/", "hf-mirror.com/") + "?download=true", "国内镜像 ↗"));
    manual.append(row);
  }
  more.append(links, manual);
  const reason = installFailures.get(id);
  if (reason && canInstall(id)) {
    const note = box.querySelector(".install-note");
    note.textContent = installError(id, reason);
    note.hidden = false;
    more.open = reason !== "storage";
    manual.open = more.open && !archive;
  }
  box.append(more);
  return box;
}
let downloading = "";
function displayDownload(id, text) {
  document.querySelectorAll(".remove-model").forEach(button => button.disabled = !!downloading);
  document.querySelectorAll(".install-model").forEach(button => {
    button.disabled = !!downloading;
    if (button.dataset.id === id) {
      button.textContent = downloading ? tr("安装中…") : tr(shared ? "安装到服务器" : "安装到本机");
      const note = button.nextElementSibling;
      note.textContent = text;
      note.hidden = !text;
    }
  });
}
async function installModel(id, resume = false) {
  if (downloading) return;
  if (!resume && id === "groovamusic" && !confirmResearch()) return;
  if (!resume && id.startsWith("ace-") && !settings.aceTerms) {
    if (!confirm(tr("请先阅读 ACE 许可与使用政策。确认同意并下载吗？"))) return;
    settings.aceTerms = true;
    if (!await saveSettings()) {
      settings.aceTerms = false;
      return;
    }
  }
  installFailures.delete(id);
  downloading = id;
  const pending = tr("正在下载并校验，可继续使用其他工具。");
  displayDownload(id, pending);
  let message = "";
  try {
    if (!resume && !await control("install-model", id)) {
      message = tr("已有模型正在下载，请稍后重试。");
      return;
    }
    while (true) {
      const state = await control("install-status");
      if (state.model === id && state.state === "error") {
        installFailures.set(id, state.reason);
        return;
      }
      if (state.model !== id || state.state !== "running") break;
      const percent = state.total ? Math.floor(100 * state.done / state.total) + "% · " : "";
      displayDownload(id, percent + pending);
      await new Promise(resolve => setTimeout(resolve, 750));
    }
    inventory = await control("inventory");
    if (inventory[id].state !== "ready") throw Error();
    $("scan-info").textContent = tr(models[id].name) + " · " + tr("已安装");
    refreshModels(false);
    if ($("model").value === id) {
      selectGroup(group);
      if (settings.remember) saveSettings();
    } else if (group === models[id].group) modelOptions($("model").value);
    else if ((id === "sheetsage2" && group === "music") || (id === "moss" && group === "tts")) selectGroup(group);
  } catch {
    message = tr("未能确认安装状态，请检查工作台连接并重新扫描。");
  } finally {
    downloading = "";
    displayDownload(id, message);
    if (installFailures.has(id)) {
      renderInventory();
      if ($("model").value === id) showInstall(id);
    }
  }
}
function renderInventory() {
  const ids = Object.keys(models);
  const missing = ids.filter(id => inventory[id].state !== "ready");
  for (const id of installFailures.keys()) if (!missing.includes(id)) installFailures.delete(id);
  const filter = $("missing-only");
  filter.parentElement.hidden = !missing.length;
  if (!missing.length) filter.checked = false;
  $("library-count").textContent = tr(shared ? "服务器已安装" : "本机已安装") +
    " " + (ids.length - missing.length) + " / " + ids.length;
  $("library-hint").textContent = tr(shared && manageModels
    ? "开关只影响当前账号。删除会影响所有用户，删除后可在原处重新安装。"
    : !missing.length
    ? "模型已全部安装。可直接在工具页选用，关闭开关会保留文件。"
    : !missing.some(canInstall) ? "缺少的模型请联系管理员安装。手动下载的文件可用于自己的电脑。"
    : shared ? "安装到服务器后，所有用户都能使用。无需逐个下载文件。"
    : "点「安装到本机」即可自动下载全部文件，安装期间请保留启动窗口。");
  $("inventory").replaceChildren(...(filter.checked ? missing : ids).map(inventoryRow));
  if (downloading) displayDownload(downloading, tr("正在下载并校验，可继续使用其他工具。"));
}
$("missing-only").onchange = renderInventory;
function refreshModels(updateForm = true) {
  renderInventory();
  if (updateForm) selectGroup(group);
}
async function scan(id) {
  const message = $("library").open ? $("scan-info") : $("rescan-note");
  message.textContent = tr(id ? "正在校验，请稍候…" : "正在扫描…");
  const buttons = document.querySelectorAll("#library .model-row button, #rescan, #save-models, #model-rescan");
  buttons.forEach(b => b.disabled = true);
  try {
    inventory = await control(id ? "verify" : "inventory", id);
    refreshModels();
    message.textContent = tr(!id ? "扫描完成" : inventory[id].state === "ready" ? "校验通过" : "请重新解压该模型。");
  } catch {
    message.textContent = tr("操作失败，请稍后重试。");
  } finally {
    buttons.forEach(b => b.disabled = false);
  }
}
document.querySelectorAll(".manage").forEach(btn => btn.onclick = () => {
  if (dialog.open) dialog.close();
  $("missing-only").checked = false;
  renderInventory();
  $("library").showModal();
  $("library").scrollTop = 0;
  scan();
});
$("library-close").onclick = () => $("library").close();
$("model-rescan").onclick = $("rescan").onclick = () => scan();
$("folder").onclick = async () => {
  try {
    if (await control("folder")) return;
  } catch {}
  $("scan-info").textContent = tr("请打开工作台目录下的 models 文件夹。");
};
$("accept").onclick = async () => {
  settings.aceTerms = true;
  if (!(await saveSettings())) settings.aceTerms = false;
  selectGroup(group);
};

function modelOptions(preferred) {
  const picker = $("model");
  picker.replaceChildren();
  const ids = Object.keys(models).filter(k => models[k].group === group);
  ids.sort((a, b) => Number(enabled(b)) - Number(enabled(a)));
  for (const id of ids) {
    const name = tr(models[id].name);
    const opt = element("option", "", enabled(id) ? name : tr(modelStatus(id)) + " · " + name);
    opt.value = id;
    picker.append(opt);
  }
  if (ids.includes(preferred)) picker.value = preferred;
}

function showInstall(id) {
  const info = inventory[id];
  const disabled = info.state === "ready";
  const local = !disabled && !shared;
  $("model-state").textContent = tr(modelStatus(id)) + " · " + info.size + " GB · " + tr("建议显存") + " " + info.vram + " GB";
  $("download-offer").replaceChildren(...(disabled ? [] : [downloadOptions(id)]));
  if (downloading) displayDownload(downloading, tr("正在下载并校验，可继续使用其他工具。"));
  $("model-help").textContent = disabled ? tr("在「模型管理」里打开这个模型的开关即可。") : "";
  $("model-rescan").hidden = disabled;
  $("install-guide").hidden = !local || id === "groovamusic";
  $("rescan-note").textContent = "";
}

function changeModel(next) {
  remember();
  clip?.stop();
  document.querySelectorAll(".preview").forEach((audio) => audio.pause());
  const available = enabled(next);
  const consent = next.startsWith("ace-") && available && !settings.aceTerms;
  $("music-credit").hidden = !next.startsWith("ace-");
  $("research-note").hidden = next !== "groovamusic";
  if (next === "groovamusic") {
    $("research-note").replaceChildren(sourceLink(researchLicense, "研究许可 ↗"), " · ",
      tr("仅限非商业学术研究，从官方来源按需安装。"));
  }
  $("subtitle").textContent = tr(next === "groovamusic" ? "输入风格和中英文歌词，对比不同生成参数的效果。" : groups[group][1]);
  model = available && !consent ? next : "";
  $("consent").hidden = !consent;
  $("no-model").hidden = available;
  $("example").hidden = $("generate").hidden = $("load-status").hidden = !model;
  $("design-options").hidden = !model || group !== "design";
  $("advanced").hidden = !model || group === "asr" || group === "separate" || group === "repair";
  $("meta").textContent = tr(models[next].meta);
  $("intro").textContent = tr(models[next].intro);
  $("inputs").replaceChildren();
  $("advanced-inputs").replaceChildren();
  $("advanced").open = false;
  $("error").textContent = "";
  score.refresh();
  if (!model) {
    clip = null;
    if (!available) showInstall(next);
    return;
  }
  if ((group === "separate" || group === "repair") && tasks[group] && tasks[group].model !== model) clearTask(group);
  selected[group] = model;
  const draft = drafts[draftKey()];
  for (const f of models[model].fields)
    $(f.advanced ? "advanced-inputs" : "inputs").append(field(f, draft?.[f.key]));
  clip = (model === "f5" || model === "f5-ja") ? mountClip() : null;
  paintModel();
}
function selectGroup(next) {
  const preferred = group === next && $("model").value ? $("model").value :
    enabled(selected[next]) ? selected[next] :
    next === "music" && gpu.memory >= 12 && enabled("ace-q8") ? "ace-q8" : "";
  group = next;
  $("clone-link").hidden = next !== "voice";
  const speech = next === "asr", split = next === "separate";
  $("workspace").classList.toggle("asr", speech || split);
  $("audio-scope").hidden = speech || split || next === "design";
  $("form-heading").textContent = tr(speech ? "转录设置" : split ? "分离设置" : next === "repair" ? "修复设置" : "生成设置");
  $("result-heading").textContent = tr(speech ? "转录结果" : split ? "分轨试听" : "试听结果");
  $("example").disabled = speech && !!working.asr;
  $("title").textContent = tr(groups[next][0]);
  modelOptions(preferred);
  changeModel($("model").value);
  renderResult();
}
const loadStatus = $("load-status");
let resident = {}, checking = false;

function currentTask() {
  return group === "music" && working.score ? tasks.score : tasks[group];
}
function paintModel() {
  const task = group === "tts" && working.reference ? tasks.reference : currentTask();
  const active = task && ["loading", "running"].includes(task.state);
  const ready = resident.model === model && resident.state === "ready";
  let label = score.needsSong() ? tr("上传歌曲后开始扒谱，首次加载可能较慢。") : tr("提交任务后加载，首次加载可能较慢。");
  if (active) {
    label = tr(task.state === "loading" ? "正在加载模型" : "正在推理") + " · " + tr(models[task.model].name);
  } else if (ready && !score.needsSong()) label = tr("模型已就绪，可直接复用。");
  loadStatus.dataset.state = active ? task.state : ready && !score.needsSong() ? "ready" : "empty";
  loadStatus.textContent = label;
}
async function control(action, target) {
  const headers = {"X-Workbench": action};
  if (target) headers["X-Model"] = target;
  if (target === "groovamusic" && researchAccepted) headers["X-Groova-Research"] = "accepted";
  if (target && musicKey) headers["X-Music-Key"] = musicKey;
  if (action === "install-model" || action === "remove-model") {
    if (settings.aceTerms) headers["X-ACE-Terms"] = "accepted";
  }
  const res = await workbenchRequest(headers);
  if (!res.ok) throw Error(String(res.status));
  return res.json();
}
async function checkModel() {
  if (checking || releasing || document.hidden) return;
  checking = true;
  try {
    const state = await control("status");
    if (releasing) return;
    resident = state;
    if (activeTask && state.model === activeTask.model && ["loading", "running"].includes(state.state)) {
      activeTask.state = state.state;
      if (activeTask === currentTask()) renderResult();
    }
    updateRelease();
  } catch {
    resident = {};
    updateRelease();
  } finally {
    checking = false;
  }
}
document.addEventListener("visibilitychange", checkModel);
setInterval(checkModel, 4000);

const release = $("release");
let releasing = false, noteTimer;
function updateRelease() {
  paintModel();
  transcript.refreshButton();
  release.disabled = ["loading", "running"].includes(resident.state) || releasing || Object.values(working).some(Boolean) || Boolean(gpu.error);
}
release.onclick = async () => {
  releasing = true;
  updateRelease();
  release.textContent = tr("释放中…");
  const note = $("release-note");
  clearTimeout(noteTimer);
  note.textContent = "";
  try {
    const state = await control("release");
    if (state !== "busy") {
      resident = {};
    }
    note.textContent = {
      released: tr("已卸载模型，显存已释放。"),
      empty: tr("工作台当前没有加载模型。"),
      busy: tr("有任务正在处理，请完成后再释放。"),
    }[state];
  } catch {
    note.textContent = tr("释放失败，请检查工作台连接。");
  } finally {
    releasing = false;
    release.textContent = tr("释放显存");
    updateRelease();
    noteTimer = setTimeout(() => { note.textContent = ""; }, 3500);
  }
};

const trackLabels = {speech: "对白", music: "配乐", sfx: "音效", vocals: "人声", drums: "鼓",
                     bass: "贝斯", guitar: "吉他", piano: "钢琴", other: "其他"};
function clearTask(key) {
  const task = tasks[key];
  if (task?.url) URL.revokeObjectURL(task.url);
  if (task?.candidates) {
    $("candidates").replaceChildren();
    for (const item of task.candidates) URL.revokeObjectURL(item.url);
  }
  if (task?.tracks) {
    URL.revokeObjectURL(task.zip);
    for (const track of task.tracks) URL.revokeObjectURL(track.url);
  }
  delete tasks[key];
}
async function readTracks(res) {
  const data = JSON.parse(res.headers.get("X-Tracks"));
  const blob = await res.blob();
  data.zip = URL.createObjectURL(blob);
  data.tracks = data.tracks.map(([name, start, size]) => ({
    name, url: URL.createObjectURL(blob.slice(start, start + size, "audio/wav"))
  }));
  return data;
}
function savedResult(filename) {
  if (account.guest) return tr("访客结果仅在本页可用，关闭前请下载。");
  return shared ? tr("已保存到「我的作品」") : tr("已保存至") + " output/" + filename;
}
function renderTracks(task, state) {
  const panel = $("tracks");
  panel.replaceChildren();
  panel.hidden = state !== "done";
  $("model").disabled = $("example").disabled = $("in-source").disabled = !!working.separate;
  if (state === "idle" || state === "error") {
    $("result-title").textContent = tr(state === "idle" ? "等待分离" : "分离未完成");
    if (state === "idle") {
      $("status").textContent = tr("待分离");
      $("result-note").textContent = tr("选择模型，上传音频后点「开始分离」。");
    }
  } else if (state === "running") {
    $("result-note").textContent = tr("正在分离音轨，长音频需要更多时间。");
  }
  if (panel.hidden) return;
  $("result-note").textContent = "WAV · " + task.sample_rate / 1000 + " kHz · " + task.duration + " " + tr("秒") +
    " · " + tr("耗时") + " " + task.elapsed + " " + tr("秒") + " · " +
    savedResult(task.filename);
  const all = element("a", "secondary", "下载全部音轨 ZIP");
  all.href = task.zip;
  all.download = task.filename;
  panel.append(all);
  for (const {name, url} of task.tracks) {
    const row = element("div", "track"), title = tr(trackLabels[name]);
    const audio = element("audio"), link = element("a", "", "下载 WAV");
    audio.controls = true;
    audio.preload = "metadata";
    audio.src = link.href = url;
    audio.setAttribute("aria-label", title);
    audio.onplay = () => {
      for (const other of document.querySelectorAll("audio")) if (other !== audio) other.pause();
    };
    link.download = name + ".wav";
    link.setAttribute("aria-label", title + " · WAV");
    row.append(element("strong", "", title), audio, link);
    panel.append(row);
  }
}

function renderDesign(task, state) {
  const list = $("candidates");
  $("design-count").disabled = !!working.design;
  if (!task) return;
  const {candidates, count, text} = task;
  const canDub = Object.keys(models).some(id => models[id].group === "tts" && enabled(id));
  if (list.dataset.canDub !== String(canDub)) {
    list.dataset.canDub = canDub;
    list.replaceChildren();
  }
  for (let i = list.childElementCount; i < candidates.length; i++)
    list.append(profile.candidate(candidates[i], i + 1, text, canDub));
  $("status").append(" · " + candidates.length + "/" + count);
  if (state === "done") {
    $("result-title").textContent = tr("候选音色");
    $("result-note").textContent = tr(account.guest ? "访客结果仅在本页可用，关闭前请下载。" :
      "喜欢的音色可以保存到音色库，方便以后配音。");
    $("generate").textContent = tr("重新生成");
  }
}
function renderResult() {
  updateRelease();
  const t = currentTask(),
    state = t?.state || "idle";
  const scoreTask = group === "music" && working.score;
  $("model").disabled = Boolean(scoreTask);
  $("tracks").hidden = true;
  $("candidates").hidden = group !== "design";
  if (group !== "separate" || !model) $("tracks").replaceChildren();
  const transcribing = scoreTask && t.model === "sheetsage2";
  const progress = {
    preparing: tr("准备中"),
    loading: tr("加载中"),
    queued: tr("等待 GPU"),
    running: tr("推理中"),
    done: tr("已完成"),
    error: tr("失败"),
    idle: tr("待生成"),
  }[state];
  $("status").textContent = progress;
  if (scoreTask) score.progress(progress, state);
  $("generate").disabled = Boolean(!model || working[group] || (group === "tts" && working.reference) || gpu.error || score.blocked());
  $("generate").textContent = working[group] ? progress + "…" : tr(groups[group][2]);
  const title =
    state === "done"
      ? tr(models[t.model]?.name) || tr("生成结果")
      : {
          queued: tr("已加入队列"),
          preparing: tr("正在准备素材"),
          loading: tr("正在加载模型"),
          running: tr(scoreTask ? (transcribing ? "正在扒谱" : "正在写谱") : "正在推理"),
          error: tr("生成未完成"),
          idle: tr("等待生成"),
        }[state];
  $("result-title").textContent = title;
  const rate = t?.sample_rate ? (t.sample_rate / 1000).toFixed(2).replace(/\.?0+$/, "") + " kHz" : "";
  $("result-note").textContent = {
    queued: tr("任务将依序使用 GPU。"),
    preparing: tr("正在校验素材和参数。"),
    loading: tr("首次加载或切换模型可能较慢，请稍候。"),
    running: tr(scoreTask ? (transcribing ? "正在分析旋律与和弦…" : "正在根据描述写谱。") : "已加载模型，正在生成音频。"),
    done: t?.url
      ? `WAV · ${rate} · ${t.duration} ${tr("秒")}${t.elapsed != null ? " · " + tr("耗时") + " " + t.elapsed + " " + tr("秒") : ""}`
      : "",
    error: message(t?.error) || tr("请重试。"),
    idle: tr(account.guest ? "访客结果仅在本页可用，关闭前请下载。" : shared ? "生成后可以试听，也可以在「我的作品」中找到。" : "生成后可在这里试听，WAV 会自动保存在 output 文件夹。"),
  }[state];
  document.querySelector(".monitor").hidden = !model && (state === "idle" || group === "separate" || group === "asr" || group === "repair");
  if (group === "repair" && model) {
    $("model").disabled = $("example").disabled = $("in-source").disabled = !!working.repair;
    if (state === "idle") {
      $("status").textContent = tr("待修复");
      $("result-title").textContent = tr("等待修复");
      $("result-note").textContent = tr("上传录音或载入示例，点「开始修复」后可对比原声。");
    } else if (state === "running") $("result-note").textContent = tr("正在修复人声，长录音需要更多时间。");
  }
  if (group === "separate" && model) renderTracks(t, state);
  if (group === "design") renderDesign(t, state);
  if (group === "asr" && model) transcript.render(t, state);
  else $("transcript").hidden = true;
  if (t?.reused) $("result-note").append(" · " + tr("已复用模型"));
  if (t?.seed != null) $("result-note").append(" · Seed " + t.seed);
  if (state === "done" && t.url) $("result-note").append(" · " +
    savedResult(t.filename));
  const url = t?.url || "";
  if (player.dataset.url !== url) {
    player.pause();
    player.removeAttribute("src");
    player.load();
    player.dataset.url = url;
    peaks = null;
    waveVersion++;
    paint();
    if (url) {
      player.src = url;
      waveform(url);
    }
  }
  $("compare").hidden = group !== "repair" || !url;
  $("compare").textContent = tr(document.querySelector("#inputs .preview")?.paused === false ? "听修复后" : "对比原声");
  player.hidden = !url;
  $("download").hidden = !url;
  if (url) {
    $("download").href = url;
    $("download").download = t.filename;
  }
  $("right-time").textContent = url ? timeLabel(t.duration) : "--:--";
}
let queue = Promise.resolve();
let activeTask;
async function submit(task, body, headers = {}) {
  activeTask = task;
  task.state = "preparing";
  if (task === currentTask()) renderResult();
  const timer = setInterval(checkModel, 500);
  try {
    if (musicKey) headers["X-Music-Key"] = musicKey;
    if (shared && settings.aceTerms) headers["X-ACE-Terms"] = "accepted";
    if (task.model === "groovamusic" && researchAccepted) headers["X-Groova-Research"] = "accepted";
    return await workbenchRequest(headers, body);
  } finally {
    clearInterval(timer);
    activeTask = null;
  }
}
async function generateCandidates(task, body) {
  const seed = body.get("seed");
  for (let i = 0; i < task.count; i++) {
    if (seed !== "") body.set("seed", (Number(seed) + i) % 2147483648);
    const res = await submit(task, body);
    if (!res.ok) throw Error(await res.text());
    const file = new File([await res.blob()], res.headers.get("X-Wav"), {type: "audio/wav"});
    task.candidates.push({
      file, url: URL.createObjectURL(file), seed: Number(res.headers.get("X-Seed")),
      duration: Number(res.headers.get("X-Duration")),
    });
  }
  task.state = "done";
}
$("form").onsubmit = async (e) => {
  e.preventDefault();
  const g = group, m = model;
  if (!m || $("generate").disabled) return;
  if (m === "groovamusic" && !confirmResearch()) return;
  clip?.stop();
  const body = new FormData(e.currentTarget);
  body.set("model", m);
  if (score.blocked()) return;
  score.apply(body);
  working[g] = true;
  if (g === "music") score.refresh();
  clearTask(g);
  tasks[g] = {state: "queued", model: m};
  if (g === "design") {
    tasks[g].count = Number($("design-count").value);
    tasks[g].text = body.get("text").trim();
    tasks[g].candidates = [];
  }
  $("error").textContent = "";
  renderResult();
  queue = queue.then(async () => {
    try {
      if (g === "design") {
        await generateCandidates(tasks[g], body);
        return;
      }
      const res = await submit(tasks[g], body);
      if (!res.ok) throw Error(await res.text());
      if (g === "separate") {
        tasks[g] = {state: "done", model: m, ...await readTracks(res)};
        return;
      }
      if (g === "asr") {
        tasks[g] = {state: "done", model: m, filename: body.get("source").name, ...await res.json()};
        return;
      }
      const seed = res.headers.get("X-Seed");
      tasks[g] = {
        state: "done", model: m, url: URL.createObjectURL(await res.blob()),
        filename: res.headers.get("X-Wav"), sample_rate: Number(res.headers.get("X-Rate")),
        duration: Number(res.headers.get("X-Duration")), elapsed: Number(res.headers.get("X-Elapsed")),
        seed: seed ? Number(seed) : null, reused: res.headers.get("X-Reused") === "1",
      };
    } catch (err) {
      tasks[g] = {...tasks[g], state: "error", model: m, error: err instanceof TypeError ? tr("请确认启动窗口仍在运行。") : err.message};
    } finally {
      working[g] = false;
      if (group === g && g === "music") score.refresh();
      checkModel();
      updateRelease();
      if (group === g) {
        renderResult();
        if (!$("tool").hidden && matchMedia("(max-width: 660px)").matches)
          document.querySelector(".monitor").scrollIntoView({block: "start"});
      }
    }
  });
};
$("example").onclick = async () => {
  const m = model,
    btn = $("example");
  btn.disabled = true;
  try {
    for (const f of models[m].fields.filter((f) => f.type === "audio")) {
      const englishClip = group === "asr" && settings.language === "en";
      const lang = englishClip || (f.key === "reference" && group === "voice") ? "en" : "zh";
      const mixed = group === "separate" || (group === "repair" && m !== "restore");
      const r = await fetch(m === "restore" ? "/phone.wav" : mixed ? "/sample.mp3" : "/basic_ref_" + lang + ".wav");
      if (!r.ok) throw Error(tr("示例素材暂不可用。"));
      const file = new File([await r.blob()], m === "restore" ? "Phone.wav" : mixed ? "Orange.mp3" : tr("示例对白-") + lang + ".wav",
                            { type: mixed ? "audio/mpeg" : "audio/wav" });
      if (model !== m) return;
      assignFile($("in-" + f.key), file);
    }
    const demo = group === "design" ? {
      instruct: tr("成年女声，音调偏低，带一点沙哑，语速舒缓，像在深夜电台里轻声讲故事。"),
      text: tr("窗外的雨刚停，街灯在积水里一闪一闪。今晚，想和你分享一个关于夏天的故事。"),
      language: "Auto",
    } : {
      caption: "Warm jazz trio, clear piano melody, upright bass and soft brushed drums, relaxed mood, 85 BPM.",
      lyrics: "", duration_sec: "30",
      after: m === "f5-ja" ? "こんにちは、今日はいい天気ですね。" : "对，这就是我，万人敬仰的太白金星。",
      start: "4.26",
      end: "6.26",
      text: settings.language === "en" ? "Let’s meet in the conference room at three this afternoon." : "今天是周四，我们下午三点在会议室见。",
      ref_text: "对，这就是我，万人敬仰的太乙真人。",
    };
    for (const [key, value] of Object.entries(demo)) {
      if ($("in-" + key)) $("in-" + key).value = value;
    }
  } catch (e) {
    $("error").textContent = message(e.message);
  } finally {
    btn.disabled = false;
  }
};
$("model").onchange = (e) => {
  changeModel(e.target.value);
  renderResult();
  if (model && settings.remember) saveSettings();
};
function openLinkedGroup() {
  const hash = location.hash === "#model-guide" ? "about" : location.hash.slice(1);
  const next = hash === "about" || Object.hasOwn(groups, hash) ? hash : "speak";
  for (const link of document.querySelectorAll("nav a"))
    link.setAttribute("aria-current", String(link.hash === "#" + next));
  $("tool").hidden = next === "about";
  $("about").hidden = next !== "about";
  if (next === "about") {
    clip?.stop();
    score.stop();
    document.querySelectorAll("audio").forEach(audio => audio.pause());
  } else selectGroup(next);
  if (location.hash === "#model-guide") {
    $("model-guide").open = true;
    $("model-guide").scrollIntoView();
  } else window.scrollTo(0, 0);
}
window.addEventListener("hashchange", () => {
  openLinkedGroup();
});
$("compare").onclick = () => {
  const original = document.querySelector("#inputs .preview");
  const toOriginal = original.paused;
  const [from, to] = toOriginal ? [player, original] : [original, player];
  from.pause();
  to.currentTime = from.ended ? 0 : from.currentTime;
  to.play().catch(() => { $("error").textContent = tr("浏览器无法试听该格式，请换用 WAV。"); });
};
player.onplay = () => {
  clip?.stop();
  score.stop();
  if (group === "repair") document.querySelector("#inputs .preview")?.pause();
};
player.ontimeupdate = () => {
  $("left-time").textContent = timeLabel(player.currentTime || 0);
  paint();
};
$("wave").onclick = (e) => {
  if (player.duration) player.currentTime = (player.duration * e.offsetX) / e.currentTarget.clientWidth;
};
window.addEventListener("resize", paint);
if (gpu.error) document.querySelector(".host").classList.add("offline");
if (gpu.memory && gpu.memory <= 8) {
  if (gpu.memory < 6) selected.voice = "seed-v1";
  selected.speak = "qwen-0.6B-custom";
  selected.tts = "qwen-0.6B";
}
const profile = createProfile();
restoreModels();
translatePage();
openLinkedGroup();
checkModel();
if (installable.length) control("install-status").then(state => {
  if (state.state === "running") installModel(state.model, true);
}).catch(() => {});
