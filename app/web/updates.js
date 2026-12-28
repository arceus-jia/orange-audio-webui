"use strict";

// The Windows release is published separately from the source tree.
const updates = (() => {
  const url = "https://api.github.com/repos/arceus-jia/orange-audio-webui/contents/windows-release.json?ref=main";
  const button = $("check-updates"), state = $("update-state"), notes = $("update-notes");
  const about = document.querySelector('nav a[href="#about"]');
  const day = 86400000, key = "orange-windows-release";
  let timer, checked = 0, release = null, failed = false;

  function newer(a, b) {
    const v = a.split(".").map(Number), w = b.split(".").map(Number);
    return (v[0] - w[0] || v[1] - w[1] || (v[2] || 0) - (w[2] || 0)) > 0;
  }
  function valid(r) {
    return r && typeof r.version === "string" && /^\d+\.\d+(\.\d+)?$/.test(r.version)
      && Array.isArray(r.patch_from) && Array.isArray(r.changelog)
      && r.changelog.every(line => typeof line === "string");
  }
  function render() {
    const available = windowsVersion && release && newer(release.version, windowsVersion);
    about.classList.toggle("update-available", Boolean(available));
    notes.replaceChildren();
    notes.hidden = true;
    if (button.disabled) state.textContent = tr("正在检查更新…");
    else if (failed) state.textContent = tr("暂时无法检查更新，可直接打开网盘查看。工作台可照常使用。");
    else if (!release) state.textContent = "";
    else {
      state.textContent = tr("Windows 整合包") + " v" + release.version;
      if (available) {
        state.textContent += " · " + tr(release.patch_from.includes(windowsVersion)
          ? "有新版本，可下载对应补丁升级。" : "有新版本，请查看网盘升级说明。");
      } else if (windowsVersion) state.textContent += " · " + tr("未发现更新版本。");
      if (available || !windowsVersion) {
        for (const line of release.changelog) {
          const item = document.createElement("li");
          item.textContent = line;
          notes.append(item);
        }
        notes.hidden = !notes.childElementCount;
      }
    }
  }
  async function check() {
    if (button.disabled) return;
    button.disabled = true;
    render();
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 5000);
    try {
      const response = await fetch(url, {
        headers: {Accept: "application/vnd.github.raw+json"}, signal: controller.signal,
        credentials: "omit", referrerPolicy: "no-referrer", cache: "no-store", redirect: "error",
      });
      if (!response.ok) throw Error();
      const data = await response.json();
      if (!valid(data)) throw Error();
      release = data;
      failed = false;
    } catch {
      failed = true;
    } finally {
      clearTimeout(timeout);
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
