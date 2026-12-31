"use strict";

function createProfile() {
  const modal = $("profile"), body = $("profile-body"), error = modal.querySelector('[role="alert"]');
  let preview;
  const call = async (action, data = {}) => {
    const res = await workbenchRequest({"X-Workbench": action}, data instanceof FormData ? data : JSON.stringify(data));
    if (!res.ok) throw Error(message(await res.text()));
    return action === "read-item" ? res.blob() : res.json();
  };
  function guard(button, fn) {
    return async event => {
      event.preventDefault();
      error.textContent = "";
      button.disabled = true;
      try { await fn(); }
      catch (err) {
        const reason = err instanceof TypeError ? tr("请确认启动窗口仍在运行。") : err.message;
        if (modal.open) {
          error.textContent = reason;
          modal.scrollTop = 0;
        } else alert(reason);
      } finally { button.disabled = false; }
    };
  }
  function action(label, fn) {
    const button = element("button", "secondary", label);
    button.type = "button";
    button.onclick = guard(button, fn);
    return button;
  }
  function clearPreview() {
    if (preview) {
      preview.pause();
      URL.revokeObjectURL(preview.src);
      preview.remove();
      preview = null;
    }
  }
  $("profile-close").onclick = () => modal.close();
  modal.onclose = () => {
    clearPreview();
    body.replaceChildren();
  };
  function open(title, hint) {
    error.textContent = "";
    clearPreview();
    $("profile-title").textContent = tr(title);
    body.replaceChildren();
    if (hint) body.append(element("p", "hint", hint));
    if (!modal.open) modal.showModal();
    modal.scrollTop = 0;
  }
  function form(label, inputs, save) {
    const form = element("form");
    form.method = "post";
    const values = {};
    for (const [key, text, type, max] of inputs) {
      const field = element("label", "label", text);
      const input = element("input");
      input.type = type || "password";
      input.required = true;
      input.maxLength = max || 128;
      input.autocomplete = type ? "off" : key === "current" ? "current-password" : "new-password";
      input.id = "profile-" + key;
      input.autocapitalize = "none";
      if (!type && key !== "current") input.minLength = 10;
      field.append(input);
      form.append(field);
      values[key] = input;
    }
    const submit = element("button", "primary", label);
    submit.type = "submit";
    form.append(submit);
    form.onsubmit = guard(submit, () => {
      const data = Object.fromEntries(Object.entries(values).map(([k, input]) => [k, input.value]));
      if (data.confirm !== undefined && data.confirm !== data.password) throw Error(tr("两次密码不一致。"));
      return save(data);
    });
    body.append(form);
    return values;
  }
  const password = ["password", "新密码（10–128 个字符）"];
  const confirmPassword = ["confirm", "确认密码"];
  function showSettings() {
    $("settings-title").textContent = tr(account.admin ? "系统设置" : "个人设置");
    const sharing = account.forced || account.nextShared;
    $("identity").textContent = shared ? account.name + " · " + tr(account.admin ? "管理员" : "普通用户") : tr("个人模式");
    $("sharing").hidden = !account.admin || account.forced;
    $("sharing").textContent = tr(sharing ? "关闭共享" : "开启共享");
    $("users").hidden = !account.admin || !sharing;
    $("logout").hidden = !shared;
    $("change-password").hidden = !account.hasPassword;
    $("mode-hint").textContent = tr(sharing !== shared ? "启动模式已保存，请重启工作台生效。" :
      shared ? "共享模式 · 每个人使用自己的账号。" : "仅本机使用。开启共享后可为朋友创建账号。");
  }
  $("sharing").onclick = () => {
    const enabled = !account.nextShared;
    const first = enabled && !account.hasPassword;
    open(enabled ? "开启共享" : "关闭共享", !enabled ? "重启后仅限本机使用，已有账号和作品会保留。" :
      first ? "请先设置 admin 密码。重启后将允许网络访问，所有人都需要登录。请只在可信网络内共享。" :
      "重启后允许网络访问，请使用已有的 admin 密码登录。");
    form("保存并在重启后生效", first ? [password, confirmPassword] : [], async data => {
      await call("sharing", {enabled, password: data.password});
      account.nextShared = enabled;
      if (first) account.hasPassword = true;
      showSettings();
      modal.close();
    });
  };
  $("logout").onclick = guard($("logout"), async () => {
    await call("logout");
    try { sessionStorage.removeItem(musicStorage); } catch {}
    location.reload();
  });
  $("change-password").onclick = () => {
    open("修改密码", "修改后所有设备都需要重新登录。");
    form("修改密码", [["current", "当前密码"], password, confirmPassword], async data => {
      await call("change-password", data);
      location.reload();
    });
  };
  function listUsers(rows) {
    open("用户管理", "仅管理员可以创建账号。请分别告知用户初始密码，并提醒他们登录后修改。");
    body.append(action("创建账号", () => {
      open("创建账号", "用户名可使用汉字、字母、数字、点、横线或下划线，最多 32 个字符。");
      form("创建账号", [["name", "用户名", "text", 32], ["password", "初始密码（10–128 个字符）"], confirmPassword],
        async data => listUsers(await call("create-user", data)));
    }));
    for (const {id, name, enabled} of rows) {
      const row = element("div", "profile-row");
      const who = element("strong");
      who.textContent = name;
      row.append(who, element("span", "hint", enabled ? "正常" : "已停用"));
      const buttons = element("div", "profile-actions");
      buttons.append(action("重置密码", () => {
        open("重置密码", "重置后该用户需要重新登录。");
        const label = element("strong");
        label.textContent = name;
        body.append(label);
        form("重置密码", [password, confirmPassword], async data =>
          listUsers(await call("reset-password", {id, password: data.password})));
      }), action(enabled ? "停用" : "启用", async () =>
        listUsers(await call("enable-user", {id, enabled: !enabled}))),
      action("删除", async () => {
        if (confirm(tr("永久删除此账号及其全部音色和作品？") + "\n" + name))
          listUsers(await call("delete-user", {id}));
      }));
      row.append(buttons);
      body.append(row);
    }
  }
  $("users").onclick = guard($("users"), async () => listUsers(await call("users")));

  async function media(voices, input) {
    const rows = await call(voices ? "voices" : "outputs");
    open(voices ? "音色库" : "我的作品", !rows.length ?
      (voices ? "在音色克隆或转换中上传参考录音，点「保存音色」。" : "生成后，音频、分轨、乐谱和转录原稿会出现在这里。") :
      voices ? "个人音色仅自己可见。公开音色可供这台主机的所有用户试听和使用。" :
        "保存的是原始结果。修改过的文字和乐谱请在工具页另行导出。");
    for (const item of rows) {
      const {id, name, filename, owner, created} = item;
      const row = element("div", "profile-row");
      const title = element("strong");
      title.textContent = voices ? name : tr(models[name]?.name || name);
      const meta = voices ? tr(item.public ? "公开" : "个人") : filename.split(".").pop().toUpperCase();
      row.append(title, element("span", "hint", meta + " · " + new Date(created * 1000).toLocaleString(document.documentElement.lang)));
      const buttons = element("div", "profile-actions");
      row.append(buttons);
      const read = () => call("read-item", {id});
      if (filename.endsWith(".wav")) buttons.append(action("试听", async () => {
        const data = await read();
        if (!modal.open || !row.isConnected) return;
        clearPreview();
        preview = element("audio", "preview");
        preview.src = URL.createObjectURL(data);
        preview.controls = true;
        row.append(preview);
        await preview.play();
      }));
      if (voices) {
        const use = async dest => {
          const data = await read();
          if (!modal.open || !row.isConnected) return;
          if (group !== dest || $("tool").hidden) {
            history.pushState(null, "", "#" + dest);
            openLinkedGroup();
          }
          const target = $("in-reference");
          if (!target || target.disabled || (input && input !== target)) throw Error(tr("请先选择已启用的模型。"));
          assignFile(target, new File([data], name + ".wav", {type: "audio/wav"}));
          if (dest === "tts") {
            $("in-ref_text").value = item.transcript;
          }
          modal.close();
        };
        if (input) buttons.append(action("使用", () => use(group)));
        else buttons.append(action("音色克隆", () => use("tts")), action("音色转换", () => use("voice")));
        if (account.admin) buttons.append(action(item.public ? "设为个人" : "设为公开", async () => {
          if (!item.public && !confirm(tr("共享参考录音和逐字稿？请确认已获得授权。"))) return;
          await call("publish-voice", {id, public: !item.public});
          await media(true, input);
        }));
      } else buttons.append(action("下载", async () => {
        const link = element("a");
        link.href = URL.createObjectURL(await read());
        link.download = filename;
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 30000);
      }));
      if (owner === account.id) buttons.append(action("删除", async () => {
        if (!confirm(tr("删除后无法恢复，确定删除文件？") + "\n" + (voices ? name : filename))) return;
        await call("delete-item", {id});
        await media(voices, input);
      }));
      body.append(row);
    }
  }
  $("history").onclick = guard($("history"), () => media(false));
  $("voices").onclick = guard($("voices"), () => media(true));
  function reference(box, input) {
    const buttons = element("div", "profile-actions");
    buttons.append(action("从音色库选择", () => media(true, input)), action("保存音色", () => {
      const file = input.files[0];
      if (!file) {
        $("error").textContent = tr("请先上传角色参考音频。");
        return;
      }
      open("保存音色", "保存参考录音及当前逐字稿。默认仅自己可见，请确保有使用授权。");
      form("保存音色", [["name", "音色名称", "text", 48]], async data => {
        const info = new FormData();
        info.set("reference", file);
        info.set("name", data.name);
        info.set("transcript", $("in-ref_text")?.value || "");
        await call("save-voice", info);
        if (modal.open) await media(true, input);
      });
    }));
    box.append(buttons);
  }
  return {settings: showSettings, reference};
}
