"use strict";
function createScore() {
  const editor = $("score-editor"), text = $("abc-text"), audio = $("song-player");
  const cache = new Map();
  let cover = false, current = null, file = null, busy = "", ticket = "", cancelled = false;
  let playing, timer, draft, lastTempo;
  const demo = 'X:1\nT:Orange\nM:4/4\nL:1/4\nQ:1/4=100\nK:C\n"C"C E G A | "Am7"G2 E2 | "Fmaj7"F A G E | "G7"D2 "C"C2 |';
  const manual = () => group === "music" && cover;
  const blocked = () => group === "music" && (!!busy || (cover && !current));
  const usable = () => enabled("sheetsage2") && !gpu.error;
  const notice = (value = "") => { $("error").textContent = message(value); };
  function stop() {
    if (playing) {
      playing.onended = null;
      playing.stop();
      playing = null;
    }
    document.querySelectorAll(".play-score").forEach(b => b.textContent = tr("试听乐谱"));
  }
  function parse(raw) {
    if (!/^K:.+\n/m.test(raw) || raw.length > 65536 || /<\/?[a-z][^\n>]*>|\x00/i.test(raw) ||
        /^%%(?:begin|include)|^I:|^w:.*<script/im.test(raw) || (raw.match(/^X:/gm) || []).length > 1)
      throw Error(tr("请提供一首有效的 ABC 乐谱，包含 K: 调号和音符。"));
    const tune = ABCJS.parseOnly(raw)[0];
    if (!tune?.lines.some(line => line.staff?.some(staff =>
        staff.voices.some(voice => voice.some(n => n.pitches?.length)))))
      throw Error(tr("没有读到音符，请检查乐谱。"));
    return tune;
  }
  const clean = raw => raw.replace(/\r\n?/g, "\n").trim();
  function refresh() {
    stop();
    const visible = group === "music" && !!model;
    $("music-mode").hidden = !visible;
    $("free-mode").setAttribute("aria-pressed", String(!cover));
    $("cover-mode").setAttribute("aria-pressed", String(cover));
    $("cover").hidden = !visible || !cover;
    $("compose").hidden = !visible || cover;
    if (!busy) $("compose").textContent = tr("先生成乐谱");
    const locked = !!busy || !!working.music;
    for (const id of ["free-mode", "cover-mode", "import-score","edit-score","retry-score"])
      $(id).disabled = locked;
    $("compose").disabled = locked || !!gpu.error;
    $("score-drop").hidden = !usable();
    $("song-file").disabled = locked || !usable();
    $("score-help").hidden = usable() === false;
    $("sheet-missing").hidden = usable();
    $("sheet-missing").textContent = tr(gpu.error ? "显卡不可用，可以导入 ABC 乐谱。" :
      "自动扒谱需要安装并启用 SheetSage2.zip。已有乐谱可直接导入。");
    $("song-name").textContent = file?.name || tr("上传歌曲，自动扒谱");
    $("song-player").hidden = !file;
    $("score-progress").hidden = busy !== "transcribe";
    $("cancel-score").disabled = cancelled;
    $("retry-score").hidden = !file || !usable() || locked;
    $("edit-score").textContent = tr(current ? "编辑乐谱" : "粘贴 ABC");
    $("export-score").hidden = $("cover").querySelector(".play-score").hidden = !current;
    $("score-summary").textContent = current ? tr(current.label) + " · " + current.info : "";
    if (!visible || !cover) audio.pause();
  }
  function setMode(next) {
    cover = next;
    if (group !== "music" || !model) return;
    notice();
    refresh();
    renderResult();
  }
  $("free-mode").onclick = () => setMode(false);
  $("cover-mode").onclick = () => setMode(true);
  function clearFile() {
    audio.pause();
    if (audio.src) URL.revokeObjectURL(audio.src);
    audio.removeAttribute("src");
    file = null;
  }
  function accept(raw, label, duration, key) {
    const abc = clean(raw), tune = parse(abc);
    const k = tune.getKeySignature();
    const info = [k.root + k.acc + k.mode, Math.round(tune.getBpm()) + " BPM"].join(" · ");
    const original = label === "已应用修改" && current ? current.original : abc;
    current = {abc, original, key, info, label, duration: duration ?? current?.duration};
    if (key) {
      cache.set(key, current);
      if (cache.size > 10) cache.delete(cache.keys().next().value);
    }
    if (duration) {
      if (group === "music" && $("in-duration_sec")) $("in-duration_sec").value = duration;
      else (drafts.music ??= {}).duration_sec = duration;
    }
    setMode(true);
  }
  function request(body, transcribe, force = false) {
    if (busy || working.music) return;
    cancelled = false;
    ticket = Array.from(crypto.getRandomValues(new Uint32Array(4))).join("-");
    busy = transcribe ? "transcribe" : "compose";
    working.score = true;
    tasks.score = {state: "queued", model: body.get("model")};
    notice();
    refresh();
    renderResult();
    queue = queue.then(async () => {
      try {
        let key;
        if (transcribe && crypto.subtle) {
          key = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", await file.arrayBuffer()))).join(".");
          if (!force && cache.has(key)) {
            current = cache.get(key);
            if ($("in-duration_sec")) $("in-duration_sec").value = current.duration;
            else (drafts.music ??= {}).duration_sec = current.duration;
            return;
          }
        }
        if (cancelled) return;
        const res = await submit(tasks.score, body, {"X-Score": ticket});
        if (cancelled) return;
        if (!res.ok) throw Error(await res.text());
        const result = await res.json();
        if (cancelled) return;
        if (!transcribe) {
          clearFile();
          if (group === "music" && $("in-seed")) $("in-seed").value = result.seed;
          else (drafts.music ??= {}).seed = result.seed;
        }
        accept(result.abc, transcribe ? "扒谱完成" : "写谱完成", result.duration, key);
      } catch (e) {
        if (!cancelled && group === "music") notice(e.message);
      } finally {
        busy = "";
        working.score = false;
        if (group === "music") {
          if (cancelled) notice("已取消扒谱。");
          refresh();
          renderResult();
        }
        checkModel();
      }
    });
  }
  $("compose").onclick = () => {
    if (!$("form").reportValidity()) return;
    const body = new FormData($("form"));
    body.set("model", model);
    body.set("music_mode", "compose");
    request(body, false);
  };
  function transcribe(force) {
    const body = new FormData();
    body.set("model", "sheetsage2");
    body.set("source", file);
    request(body, true, force);
  }
  $("song-file").onchange = e => {
    const next = e.target.files[0];
    e.target.value = "";
    if (!next || !usable() || busy) return;
    if (next.size > 48 * 1024**2 - 4096) return notice("每次音频总计最多 48 MB。");
    clearFile();
    file = next;
    current = null;
    audio.src = URL.createObjectURL(file);
    transcribe(false);
  };
  $("retry-score").onclick = () => transcribe(true);
  $("cancel-score").onclick = async () => {
    cancelled = true;
    $("cancel-score").disabled = true;
    $("score-state").textContent = tr("正在取消…");
    const id = ticket;
    for (let i = 0; i < 12 && busy && id === ticket; i++) {
      const r = await fetch("/", {method:"POST", headers:{"X-Workbench":"cancel-score","X-Score":id,"X-Music-Key":musicKey},body:""}).catch(() => null);
      if (r?.ok && await r.json()) break;
      await new Promise(f => setTimeout(f, 300));
    }
  };
  $("import-score").onclick = () => $("abc-file").click();
  $("abc-file").onchange = async e => {
    const f = e.target.files[0];
    e.target.value = "";
    if (!f) return;
    if (f.size > 262144) return notice("ABC 文件过大，请选用单首乐谱。");
    try {
      const raw = clean(await f.text());
      parse(raw);
      clearFile();
      accept(raw, "已导入乐谱");
    } catch (err) { notice(err.message); }
  };
  $("export-score").onclick = () => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([current.abc + "\n"], {type:"text/plain;charset=utf-8"}));
    link.download = "Orange_" + Date.now() + ".abc";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  };
  function preview() {
    clearTimeout(timer);
    stop();
    draft = null;
    const hint = $("editor-hint");
    const scroll = $("notation").scrollTop;
    $("notation").replaceChildren();
    try {
      const raw = clean(text.value);
      if (!raw) {
        hint.textContent = tr("粘贴一首 ABC 乐谱，或先载入示例。");
        return;
      }
      const t = parse(raw);
      const sheet = $("notation").appendChild(document.createElement("div"));
      ABCJS.renderAbc(sheet, raw, {staffwidth:650, responsive:"resize", add_classes:true});
      $("notation").scrollTop = scroll;
      lastTempo = Math.round(t.getBpm());
      $("score-tempo").value = lastTempo;
      hint.textContent = tr(t.warnings?.length ? "部分记号无法识别，请试听并检查乐谱。" : '在音符前标注和弦（如 "Am"A2）即可试听伴奏。ACE 生成音乐时会重新编曲。');
      draft = raw;
    } catch (e) { hint.textContent = message(e.message); }
    finally {
      for (const el of editor.querySelectorAll("#save-score, #lower, #raise, .play-score, #score-tempo")) el.disabled = !draft;
    }
  }
  $("edit-score").onclick = () => {
    audio.pause();
    player.pause();
    text.value = current?.abc || "";
    $("reset-score").disabled = !current;
    editor.showModal();
    $("notation").scrollTop = 0;
    preview();
  };
  editor.onclose = () => { clearTimeout(timer); stop(); };
  $("close-score").onclick = () => editor.close();
  $("save-score").onclick = () => {
    preview();
    if (draft) {
      accept(draft, "已应用修改", null, current?.key);
      editor.close();
    }
  };
  $("score-demo").onclick = () => { text.value = demo; preview(); };
  $("reset-score").onclick = () => { text.value = current.original; preview(); };
  text.oninput = () => {
    stop();
    clearTimeout(timer);
    timer = setTimeout(preview, 275);
  };
  $("score-tempo").onchange = e => {
    const bpm = e.target.valueAsNumber;
    if (!e.target.checkValidity() || !bpm) { e.target.value = lastTempo; return; }
    const line = "Q:1/4=" + bpm;
    text.value = /^Q:/m.test(text.value) ? text.value.replace(/^Q:.*$/m, line) : text.value.replace(/^K:/m, line+"\nK:");
    preview();
  };
  function shift(step) {
    try {
      const raw = clean(text.value);
      text.value = ABCJS.strTranspose(raw,[parse(raw)],step);
      preview();
    } catch { $("editor-hint").textContent = tr("移调失败，请检查乐谱。"); }
  }
  $("lower").onclick = () => shift(-1);
  $("raise").onclick = () => shift(1);
  audio.onplay = () => { player.pause(); stop(); };
  // Synthesize the score locally. No network soundfont downloads or GPU inference.
  function listen(button) {
    if (playing) return stop();
    audio.pause();
    player.pause();
    const tune = parse(editor.open ? clean(text.value) : current.abc);
    const seq = tune.setUpAudio({chordsOff: false});
    const scale = 60 / seq.tempo / tune.getBeatLength();
    const seconds = Math.min(240, seq.totalDuration * scale);
    if (!Number.isFinite(seconds) || seconds <= 0) throw Error();
    audioContext ??= new AudioContext();
    audioContext.resume();
    const rate = 22050;
    const buffer = audioContext.createBuffer(1, Math.ceil(seconds * rate), rate);
    const samples = buffer.getChannelData(0);
    for (const track of seq.tracks) for (const note of track) {
      if (note.cmd !== "note") continue;
      const begin = Math.round(note.start * scale * rate);
      const len = Math.min(samples.length - begin, Math.ceil(note.duration * scale * rate));
      const freq = 440 * 2 ** ((note.pitch - 69) / 12) * 2 * Math.PI / rate;
      // abcjs assigns lower velocities to the bass and chord accompaniment.
      const gain = 0.16 * (note.volume ?? 100) / 100;
      for (let i = 0; i < len; i++) {
        const envelope = Math.min(1, i/140, (len-i)/900) * Math.exp(-2*i/rate);
        samples[begin+i] += gain * envelope * Math.sin(i*freq);
      }
    }
    playing = audioContext.createBufferSource();
    playing.buffer = buffer;
    playing.connect(audioContext.destination);
    playing.onended = stop;
    playing.start();
    button.textContent = tr("停止试听");
  }
  for (const btn of document.querySelectorAll(".play-score")) btn.onclick = () => {
    try { listen(btn); }
    catch { stop(); $(editor.open ? "editor-hint" : "error").textContent = tr("无法试听，请检查乐谱。"); }
  };
  function progress(label, state) {
    if (cancelled) return;
    if (busy === "compose") $("compose").textContent = label + "…";
    else $("score-state").textContent = state === "running" ? tr("正在分析旋律与和弦…") : label + "…";
  }
  const needsSong = () => manual() && !current && usable();
  return {needsSong, progress, blocked, refresh, stop, apply(body) {
    if (manual() && current) {
      body.set("music_mode", "score");
      body.set("abc", current.abc);
      stop();
      audio.pause();
    }
  }};
}
