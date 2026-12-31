"use strict";
const $ = id => document.getElementById(id);
const setup = document.body.dataset.setup === "yes";
const error = document.querySelector('[role="alert"]');
let en = false;
$("back-to-guest").hidden = document.body.dataset.optional !== "yes";
$("back-to-guest").href = "/" + location.hash;
if (setup) {
  $("name").value = "admin";
  $("name").readOnly = true;
  $("password").minLength = 10;
  $("password").autocomplete = "new-password";
  for (const id of ["code", "confirm"]) {
    $(id).parentElement.hidden = false;
    $(id).required = true;
  }
}
function language() {
  document.documentElement.lang = en ? "en" : "zh-CN";
  const label = (id, zh, english) => $(id).textContent = en ? english : zh;
  error.textContent = "";
  label("back-to-guest", "返回工作台", "Back to workbench");
  label("switch-language", "English", "简体中文");
  label("name-label", "用户名", "Username");
  if (setup) {
    label("welcome", "设置管理员", "Set up admin");
    label("instruction", "请在运行工作台的主机上打开 data/setup-code.txt。输入一次性设置码，为 admin 创建密码。", "Open data/setup-code.txt on the host. Enter the one-time code and set a password for admin.");
    label("code-label", "一次性设置码", "One-time setup code");
    label("password-label", "管理员密码（10–128 个字符）", "Admin password (10–128 characters)");
    label("confirm-label", "确认密码", "Confirm password");
    label("login", "创建密码并登录", "Set password and sign in");
  } else {
    label("welcome", "登录工作台", "Sign in");
    label("instruction", "请使用管理员为你创建的账号。", "Use the account your administrator created for you.");
    label("password-label", "密码", "Password");
    label("login", "登录", "Sign in");
  }
}
$("switch-language").onclick = () => { en = !en; language(); };
language();
document.querySelector("form").onsubmit = async event => {
  event.preventDefault();
  const password = $("password").value;
  if (setup && $("confirm").value !== password) {
    error.textContent = en ? "Passwords do not match." : "两次密码不一致。";
    return;
  }
  $("login").disabled = true;
  error.textContent = "";
  try {
    const res = await fetch("/", {method: "POST", headers: {"X-Workbench": "login"},
      body: JSON.stringify({name: $("name").value, password, code: $("code").value.trim()})});
    if (res.ok) {
      if (location.pathname === "/") location.reload();
      else location.replace("/" + location.hash);
      return;
    }
    const reason = await res.text();
    error.textContent = !en ? reason : reason.includes("频繁") ? "Too many attempts. Try again shortly." :
      setup ? "Check the setup code and password. Reload if setup is already complete." : "Check your username and password or contact the administrator.";
  } catch {
    error.textContent = en ? "Could not reach the workbench." : "无法连接工作台，请稍后重试。";
  }
  $("login").disabled = false;
};
