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
    $("identity").textContent = account.guest ? tr("访客") :
      shared ? account.name + " · " + tr(account.admin ? "管理员" : "普通用户") : tr("本机管理员");
    $("access-controls").hidden = !account.admin;
    $("sharing").disabled = account.forced;
    $("sharing").checked = account.forced || account.nextShared;
    $("require-login").checked = account.requireLogin;
    $("network-note").textContent = tr(account.forced ? "已通过启动参数开启。" :
      account.network !== account.nextShared ? "已保存，请重启工作台生效。" : "更改后需要重启工作台。");
    $("sign-in").hidden = !account.guest;
    $("sign-in").textContent = tr(account.setup ? "设置管理员密码" : "登录");
    $("users").hidden = !account.admin || !account.hasPassword;
    $("logout").hidden = account.guest || !shared;
    $("change-password").hidden = account.guest;
    $("change-password").textContent = tr(account.hasPassword ? "修改密码" : "设置管理员密码");
    $("mode-hint").textContent = tr(account.guest ? "可以直接使用工具和公开音色。结果仅在当前页面保留。" :
      account.requireLogin ? "已要求账号登录。" : account.network ?
      "其他设备可以免登录使用工具，无法管理模型或查看私人作品。" : "仅本机使用。无需登录。");
    $("preference-note").textContent = tr(account.guest ? "访客偏好只保存在此浏览器中。" : "偏好随账号保存在工作台主机上。");
  }
  $("sign-in").onclick = () => location.assign("/login" + location.hash);
  $("sharing").onchange = () => {
    const enabled = $("sharing").checked;
    $("sharing").checked = !enabled;
    open(enabled ? "允许局域网访问" : "关闭局域网访问", !enabled ?
      "重启后仅限本机使用，已有账号和作品会保留。" : account.requireLogin ?
      "重启后其他设备可通过主机 IP 和端口登录。" :
      "重启后，能访问此端口的人都能使用显卡。仅在可信网络中开启。");
    form("保存并在重启后生效", [], async () => {
      await call("sharing", {enabled});
      account.nextShared = enabled;
      showSettings();
      modal.close();
    });
  };
  $("require-login").onchange = () => {
    const required = $("require-login").checked;
    $("require-login").checked = !required;
    const first = required && !account.hasPassword;
    open(required ? "要求账号登录" : "允许免登录访问", required ?
      first ? "为 admin 设置密码。保存后立即生效，请重新登录。" :
      "立即要求登录，未登录的页面会刷新。请先保存作品。" :
      "立即允许免登录使用。本机直接访问拥有管理权限，网络访客只能使用工具和公开音色。");
    form("确认更改", first ? [password, confirmPassword] : [], async data => {
      await call("login-policy", {required, password: data.password});
      location.reload();
    });
  };
  $("logout").onclick = guard($("logout"), async () => {
    await call("logout");
    try { sessionStorage.removeItem(musicStorage); } catch {}
    location.reload();
  });
  $("change-password").onclick = () => {
    if (!account.hasPassword) {
      open("设置管理员密码", "设置密码后可管理用户。是否要求登录由单独的开关控制。");
      form("设置管理员密码", [password, confirmPassword], async data => {
        await call("admin-password", {password: data.password});
        account.hasPassword = true;
        showSettings();
        modal.close();
      });
      return;
    }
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

  function useVoice(dest, file, transcript, input) {
    if (group !== dest || $("tool").hidden) {
      history.pushState(null, "", "#" + dest);
      openLinkedGroup();
    }
    const target = $("in-reference");
    if (!target || target.disabled || (input && input !== target)) throw Error(tr("请先选择已启用的模型。"));
    assignFile(target, file);
    if (dest === "tts") $("in-ref_text").value = transcript;
    if (modal.open) modal.close();
  }
  function saveVoice(file, transcript, input) {
    open("保存音色", "保存参考录音及当前逐字稿。默认仅自己可见，请确保有使用授权。");
    form("保存音色", [["name", "音色名称", "text", 48]], async data => {
      const info = new FormData();
      info.set("reference", file);
      info.set("name", data.name);
      info.set("transcript", transcript);
      await call("save-voice", info);
      if (modal.open) await media(true, input);
    });
  }
  function candidate({file, url, seed, duration}, number, text, canDub) {
    const row = element("div", "profile-row");
    const title = tr("候选音色") + " " + number;
    const audio = element("audio", "preview");
    audio.controls = true;
    audio.src = url;
    audio.setAttribute("aria-label", title);
    audio.onplay = () => {
      for (const other of $("candidates").querySelectorAll("audio")) if (other !== audio) other.pause();
    };
    const buttons = element("div", "profile-actions");
    if (duration >= 0.2 && duration <= 25) {
      if (canDub) buttons.append(action("用此音色配音", () => useVoice("tts", file, text)));
      else {
        const setup = element("a", "secondary", "配音前请安装或启用音色克隆 →");
        setup.href = "#tts";
        buttons.append(setup);
      }
      if (!account.guest) buttons.append(action("保存音色", () => saveVoice(file, text)));
    } else {
      buttons.append(element("span", "hint", "请调整试听台词长度，生成 0.2–25 秒的录音后再保存或配音。"));
    }
    const link = element("a", "secondary", "另存 WAV");
    link.href = url;
    link.download = file.name;
    buttons.append(link);
    row.append(element("strong", "", title), element("span", "hint", "Seed " + seed), audio, buttons);
    return row;
  }
  async function media(voices, input) {
    const rows = await call(voices ? "voices" : "outputs");
    open(voices ? "音色库" : "我的作品", account.guest ?
      (rows.length ? "访客可以试听和使用公开音色。" : "暂时没有公开音色，仍可上传自己的参考录音。") : !rows.length ?
      (voices ? "在音色克隆或转换中上传参考录音，点「保存音色」。" : "生成后，音频、分轨、乐谱和转录原稿会出现在这里。") :
      voices ? "个人音色仅自己可见。公开音色可供这台主机的所有用户试听和使用。" :
        "保存的是原始结果。修改过的文字和乐谱请在工具页另行导出。");
    if (voices && !input) body.append(action("设计新音色", () => {
      modal.close();
      location.hash = "design";
    }));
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
          useVoice(dest, new File([data], name + ".wav", {type: "audio/wav"}), item.transcript, input);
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
    buttons.append(action("从音色库选择", () => media(true, input)));
    if (!account.guest) buttons.append(action("保存音色", () => {
      const file = input.files[0];
      if (!file) {
        $("error").textContent = tr("请先上传角色参考音频。");
        return;
      }
      saveVoice(file, $("in-ref_text")?.value || "", input);
    }));
    box.append(buttons);
  }
  return {settings: showSettings, reference, candidate};
}
