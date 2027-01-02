"use strict";

// The Windows release is published separately from the source tree.
const updates = (() => {
  const news = $("whats-new");
  const showResearch = Boolean(models.groovamusic);
  function showNews() {
    $("news-owner").hidden = !account.admin;
    if (showResearch) {
      $("news-research").hidden = false;
      $("news-research").replaceChildren(element("dt", "", "GroovaMusic · 研究评测"),
        element("dd", "", "仅限本人非商业学术研究。在「音乐创作」确认许可后从官方来源安装。服务模式仅 admin 可用。"));
    }
    news.showModal();
    news.scrollTop = 0;
  }
  $("show-news").onclick = showNews;
  // The installed version's notes work offline and never depend on a remote announcement.
  const seen = "orange-news-" + news.dataset.version;
  try {
    if (!localStorage.getItem(seen)) {
      localStorage.setItem(seen, "1");
      showNews();
    }
  } catch {} // Browser storage disabled. The notes remain available from About.

  const url = "https://api.github.com/repos/arceus-jia/orange-audio-webui/contents/windows-release.json?ref=main";
  const button = $("check-updates"), state = $("update-state"), notes = $("update-notes");
  const about = document.querySelector('nav a[href="#about"]');
  const day = 86400000, key = "orange-windows-release";
  let timer, checked = 0, release = null, failed = false;

  function newer(a, b) {
    const v = a.split(".").map(Number), w = b.split(".").map(Number);
    return (v[0] - w[0] || v[1] - w[1] || (v[2] || 0) - (w[2] || 0)) > 0;
  }
  function version(value) {
    return typeof value === "string" && /^\d+\.\d+(\.\d+)?$/.test(value);
  }
  function valid(r) {
    return r && version(r.version) && Array.isArray(r.patch_from)
      && r.patch_from.every(version) && Array.isArray(r.changelog)
      && r.changelog.every(line => typeof line === "string");
  }
  function render() {
    const available = !failed && windowsVersion && release && newer(release.version, windowsVersion);
    about.classList.toggle("update-available", Boolean(available));
    notes.replaceChildren();
    notes.hidden = true;
    if (button.disabled) state.textContent = tr("正在检查更新…");
    else if (failed) state.textContent = tr("暂时无法检查更新，可直接打开网盘查看。工作台可照常使用。");
    else if (!release) state.textContent = "";
    else {
      const displayVersion = windowsVersion && !available ? windowsVersion : release.version;
      state.textContent = tr("Windows 整合包") + " v" + displayVersion;
      if (available) {
        state.textContent += " · " + tr(release.patch_from.includes(windowsVersion)
          ? "有新版本，可下载对应补丁升级。" : "有新版本，请查看网盘升级说明。");
      } else if (windowsVersion) state.textContent += " · " + tr("未发现更新版本。");
      if (available || !windowsVersion) {
        for (const line of release.changelog) {
          if (!showResearch && line.includes("GroovaMusic")) continue;
          const item = document.createElement("li");
          item.textContent = line;
          notes.append(item);
        }
        notes.hidden = !notes.childElementCount;
      }
    }
  }
  async function read(source) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), source === url ? 5000 : 3000);
    try {
      const response = await fetch(source, {
        headers: {Accept: source === url ? "application/vnd.github.raw+json" : "application/json"},
        signal: controller.signal, credentials: "omit", referrerPolicy: "no-referrer",
        cache: "no-store", redirect: "error",
      });
      if (!response.ok) throw Error();
      const data = await response.json();
      if (!valid(data)) throw Error();
      return data;
    } finally { clearTimeout(timeout); }
  }
  async function check() {
    if (button.disabled) return;
    button.disabled = true;
    render();
    try {
      release = updateSource ? await read(updateSource).catch(() => read(url)) : await read(url);
      failed = false;
    } catch {
      failed = true;
    } finally {
      button.disabled = false;
      checked = Date.now();
      try { localStorage.setItem(key, JSON.stringify({checked, release, failed})); } catch {}
      refresh();
    }
  }
  function refresh() {
    clearTimeout(timer);
    render();
    if (windowsVersion && settings.autoUpdates && !button.disabled) {
      timer = setTimeout(check, Math.min(day, Math.max(0, checked + day - Date.now())));
    }
  }
  $("auto-updates").closest("label").hidden = !windowsVersion;
  button.onclick = check;
  try {
    const saved = JSON.parse(localStorage.getItem(key));
    if (saved && Number.isFinite(saved.checked) && saved.checked <= Date.now() && Date.now() - saved.checked < day) {
      checked = saved.checked;
      if (valid(saved.release)) release = saved.release;
      failed = saved.failed;
    }
  } catch {}
  refresh();
  return {refresh};
})();
