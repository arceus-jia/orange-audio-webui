"use strict";

function createTranscript() {
  const panel = $("transcript"), list = $("segments");
  const formatTime = ms => new Date(ms).toISOString().slice(11, 23).replace(".", ",");
  function download(type) {
    const include = $("include-speakers").checked;
    const lines = [];
    for (const cue of tasks.asr.segments) {
      const text = cue.text.trim().replace(/\s*\n\s*/g, " ");
      if (!text) continue;
      const label = include && cue.speaker.trim() ? cue.speaker.trim() + ": " : "";
      const timing = type === "srt" ? (lines.length + 1) + "\n" + formatTime(cue.start) +
        " --> " + formatTime(cue.end) + "\n" : "";
      lines.push(timing + label + text);
    }
    if (!lines.length) {
      $("error").textContent = tr("请至少保留一段文字。");
      return;
    }
    $("error").textContent = "";
    const contents = lines.join(type === "srt" ? "\n\n" : "\n") + "\n";
    const link = element("a");
    link.href = URL.createObjectURL(new Blob([contents], {type: "text/plain;charset=utf-8"}));
    link.download = tasks.asr.filename.replace(/\.[^.]+$/, "") + "." + type;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  }
  $("save-txt").onclick = () => download("txt");
  $("save-srt").onclick = () => download("srt");

  function segment(cue) {
    const row = element("div", "segment");
    const jump = element("button", "secondary", "▶ " + formatTime(cue.start).slice(3, 8) +
      " – " + formatTime(cue.end).slice(3, 8));
    jump.type = "button";
    jump.title = tr("从这里试听");
    jump.onclick = () => {
      const audio = $("in-source").closest(".field").querySelector("audio");
      audio.currentTime = cue.start / 1000;
      audio.play().catch(() => { $("error").textContent = tr("浏览器无法播放此音频。"); });
    };
    const speaker = element("input");
    speaker.setAttribute("aria-label", tr("说话人"));
    speaker.value = cue.speaker;
    speaker.maxLength = 40;
    speaker.oninput = () => { cue.speaker = speaker.value; };
    const input = element("textarea");
    input.setAttribute("aria-label", tr("分句文字"));
    input.rows = 2;
    input.value = cue.text;
    input.oninput = () => { cue.text = input.value; };
    row.append(jump, speaker, input);
    return row;
  }

  function render(task, state) {
    const done = state === "done";
    panel.hidden = !done;
    list.replaceChildren(...(done ? task.segments.map(segment) : []));
    $("in-source").disabled = $("example").disabled = !!working.asr;
    $("result-title").textContent = done ? tr("校对与导出") :
      tr(state === "error" ? "转录未完成" : state === "idle" ? "等待转录" : "正在转录");
    if (done) {
      $("result-note").textContent = tr("点击时间试听原声。可直接修改文字和说话人，关闭页面前请导出。");
    } else if (state === "idle") {
      $("status").textContent = tr("待转录");
      $("result-note").textContent = tr("上传录音后点「开始转录」，结果会按时间分段显示。");
    } else if (state === "running") {
      $("result-note").textContent = tr("正在识别语音和说话人…");
    }
  }

  function clearReference(old) {
    if (!old.transcript) return;
    const input = $("in-ref_text");
    if (input?.value === old.transcript) input.value = "";
    for (const [id, draft] of Object.entries(drafts)) {
      if (models[id]?.group === "tts" && draft.ref_text === old.transcript) draft.ref_text = "";
    }
  }

  async function reference() {
    const reference = filesByGroup.tts?.reference;
    const file = reference?.file;
    if (!file) {
      $("error").textContent = tr("请先上传角色参考音频。");
      return;
    }
    const key = draftKey(), before = $("in-ref_text").value;
    if (before.trim() && !confirm(tr("识别成功后替换现有逐字稿？"))) return;
    const body = new FormData();
    body.set("model", "moss");
    body.set("purpose", "reference");
    body.set("source", file);
    const task = tasks.reference = {state: "queued", model: "moss"};
    working.reference = true;
    $("error").textContent = "";
    renderResult();
    queue = queue.then(async () => {
      const here = () => group === "tts" && model === key;
      try {
        const res = await submit(task, body);
        if (!res.ok) throw Error(await res.text());
        const {segments} = await res.json();
        const words = segments.map(cue => cue.text).join(" ").replace(/([\u3400-\u9fff，。！？、]) +(?=[\u3400-\u9fff])/g, "$1");
        if (words.length > 600) throw Error(tr("逐字稿过长，请缩短参考录音。"));
        if (filesByGroup.tts?.reference !== reference) return;
        reference.transcript = words;
        if (here()) {
          if ($("in-ref_text").value === before) $("in-ref_text").value = words;
        } else if (drafts[key]?.ref_text === before) drafts[key].ref_text = words;
      } catch (err) {
        if (here()) $("error").textContent = err instanceof TypeError ? tr("请确认启动窗口仍在运行。") : message(err.message);
      } finally {
        working.reference = false;
        delete tasks.reference;
        checkModel();
        renderResult();
      }
    });
  }

  function refreshButton() {
    const btn = $("recognize");
    if (!btn) return;
    const busy = working.reference;
    btn.disabled = !!(busy || working.tts || gpu.error || !enabled("moss"));
    btn.textContent = tr(busy ? ({loading: "正在加载模型", running: "正在识别语音和说话人…", queued: "等待 GPU"}[tasks.reference.state] || "准备中") : "识别逐字稿");
  }

  function mount(buttonRow) {
    const btn = element("button", "secondary", "识别逐字稿");
    btn.id = "recognize";
    btn.type = "button";
    btn.onclick = reference;
    buttonRow.append(btn);
    if (!enabled("moss")) buttonRow.append(element("small", "hint", "需安装并启用 MOSS，仍可手填。"));
    refreshButton();
  }
  return {render, mount, refreshButton, clearReference};
}
