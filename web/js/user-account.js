/* 用户设置（用户名 / 软件密码 / 两步验证）与锁屏解锁。 */
(function () {
  "use strict";
  const el = (id) => document.getElementById(id);
  let uaPw = { enabled: false, tf: false, unlocked: true, onStart: true, onRelock: true };

  function setMsg(id, text, kind) {
    const node = el(id);
    if (!node) return;
    node.textContent = text || "";
    node.className = "ua-msg" + (kind ? " ua-" + kind : "");
  }

  /* ---------------- 左下角名字 ---------------- */
  function applyUserName(name) {
    const label = el("unameLabel");
    const avatar = document.querySelector("#uchip .uavatar");
    const shown = String(name || "").trim() || "DD 管理员";
    if (label) label.textContent = shown;
    if (avatar) avatar.textContent = shown.charAt(0).toUpperCase() || "D";
  }

  /* ---------------- 页面渲染 ---------------- */
  function renderPw() {
    const st = uaPw;
    if (el("uaPwStatus")) el("uaPwStatus").textContent = st.enabled ? "已启用" : "未启用";
    if (el("uaPwOff")) el("uaPwOff").hidden = !st.enabled;
    if (el("uaPwOpts")) el("uaPwOpts").hidden = !st.enabled;
    if (el("uaOptStart")) el("uaOptStart").textContent = "启动软件时要输密码：" + (st.onStart ? "开" : "关");
    if (el("uaOptRelock")) el("uaOptRelock").textContent = "收到托盘后再打开要输密码：" + (st.onRelock ? "开" : "关");
    if (el("uaTfStatus")) el("uaTfStatus").textContent = st.tf ? "已启用" : "未启用";
    if (el("uaTfStart")) el("uaTfStart").hidden = !!st.tf;
    if (el("uaTfOff")) el("uaTfOff").hidden = !st.tf;
  }

  window.loadUserAccount = async function loadUserAccount() {
    try {
      const data = await api("/user-account");
      if (el("uaName")) el("uaName").value = data.username || "";
      uaPw = data.pw || uaPw;
      renderPw();
      applyUserName(data.username);
    } catch (err) {
      if (err?.code !== "APP_LOCKED") toast(err.message || "读取用户设置失败", true);
    }
  };

  /* ---------------- 用户名 ---------------- */
  el("uaNameSave")?.addEventListener("click", async () => {
    const name = (el("uaName")?.value || "").trim();
    if (!name) { setMsg("uaNameMsg", "名字不能为空", "err"); return; }
    try {
      const data = await api("/user-account/username", { method: "POST", body: JSON.stringify({ username: name }) });
      applyUserName(data.username);
      setMsg("uaNameMsg", "已保存", "ok");
    } catch (err) {
      setMsg("uaNameMsg", err.message || "保存失败", "err");
    }
  });
  el("uaName")?.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); el("uaNameSave")?.click(); }
  });

  /* ---------------- 软件密码 ---------------- */
  function pwForm() {
    return {
      cur: el("uaPwCur")?.value || "",
      tf: (el("uaPwTf")?.value || "").trim(),
    };
  }
  el("uaPwSave")?.addEventListener("click", async () => {
    const p1 = el("uaPwNew")?.value || "";
    const p2 = el("uaPwNew2")?.value || "";
    if (p1 !== p2) { setMsg("uaPwMsg", "两次密码不一样", "err"); return; }
    if (p1.length < 4) { setMsg("uaPwMsg", "密码至少 4 位", "err"); return; }
    const f = pwForm();
    try {
      uaPw = await api("/user-account/pw/set", { method: "POST", body: JSON.stringify({ pw: p1, cur: f.cur, tf: f.tf }) });
      ["uaPwCur", "uaPwNew", "uaPwNew2", "uaPwTf"].forEach((id) => { if (el(id)) el(id).value = ""; });
      renderPw();
      setMsg("uaPwMsg", "已保存", "ok");
    } catch (err) {
      setMsg("uaPwMsg", err.message || "保存失败", "err");
    }
  });
  el("uaPwOff")?.addEventListener("click", async () => {
    const f = pwForm();
    try {
      uaPw = await api("/user-account/pw/off", { method: "POST", body: JSON.stringify({ cur: f.cur, tf: f.tf }) });
      ["uaPwCur", "uaPwTf"].forEach((id) => { if (el(id)) el(id).value = ""; });
      renderPw();
      setMsg("uaPwMsg", "已关闭", "ok");
    } catch (err) {
      setMsg("uaPwMsg", err.message || "请先在「当前密码」里输入密码", "err");
    }
  });
  async function saveOpts(onStart, onRelock) {
    const f = pwForm();
    try {
      uaPw = await api("/user-account/pw/opts", { method: "POST", body: JSON.stringify({ cur: f.cur, onStart, onRelock }) });
      renderPw();
      setMsg("uaPwMsg", "已保存", "ok");
    } catch (err) {
      setMsg("uaPwMsg", err.message || "请先在「当前密码」里输入密码", "err");
    }
  }
  el("uaOptStart")?.addEventListener("click", () => saveOpts(!uaPw.onStart, uaPw.onRelock));
  el("uaOptRelock")?.addEventListener("click", () => saveOpts(uaPw.onStart, !uaPw.onRelock));

  /* ---------------- 两步验证 ---------------- */
  el("uaTfStart")?.addEventListener("click", async () => {
    if (!uaPw.enabled) { setMsg("uaTfMsg", "请先在上面设好软件密码", "err"); return; }
    const cur = el("uaPwCur")?.value || "";
    if (!cur) { setMsg("uaTfMsg", "请先在「当前密码」里输入软件密码", "err"); return; }
    try {
      const data = await api("/user-account/tf/start", { method: "POST", body: JSON.stringify({ cur, name: el("uaName")?.value || "" }) });
      const qr = el("uaTfQr");
      qr.replaceChildren();
      try { new QRCode(qr, { text: data.uri, width: 150, height: 150, correctLevel: QRCode.CorrectLevel.M }); } catch (_) { /* 二维码渲染失败时仍可手动输入密钥 */ }
      if (el("uaTfSec")) el("uaTfSec").textContent = "手动输入密钥：" + data.secret;
      if (el("uaTfBox")) el("uaTfBox").hidden = false;
      if (el("uaTfRec")) el("uaTfRec").hidden = true;
      if (el("uaTfCode")) el("uaTfCode").value = "";
      setMsg("uaTfMsg", "", "");
      el("uaTfCode")?.focus();
    } catch (err) {
      setMsg("uaTfMsg", err.message || "生成二维码失败", "err");
    }
  });
  el("uaTfOn")?.addEventListener("click", async () => {
    const code = (el("uaTfCode")?.value || "").trim();
    try {
      const data = await api("/user-account/tf/on", { method: "POST", body: JSON.stringify({ code }) });
      if (el("uaTfBox")) el("uaTfBox").hidden = true;
      const rec = el("uaTfRec");
      if (rec) {
        rec.replaceChildren();
        const tip = document.createElement("div");
        tip.textContent = "两步验证已开启。下面 8 个恢复码只显示这一次，请抄下来保存；以后手机验证器丢了，可以输恢复码顶替手机口令：";
        rec.appendChild(tip);
        const list = document.createElement("div");
        list.className = "ua-rec-list";
        list.textContent = (data.codes || []).join("    ");
        rec.appendChild(list);
        rec.hidden = false;
      }
      setMsg("uaTfMsg", "已开启", "ok");
      await window.loadUserAccount();
    } catch (err) {
      setMsg("uaTfMsg", err.message || "口令不对", "err");
    }
  });
  el("uaTfOff")?.addEventListener("click", async () => {
    const f = pwForm();
    if (!f.cur) { setMsg("uaTfMsg", "请先在「当前密码」里输入软件密码", "err"); return; }
    if (!f.tf) { setMsg("uaTfMsg", "请在「手机口令」里输入验证器里的 6 位口令（或恢复码）", "err"); return; }
    try {
      uaPw = await api("/user-account/tf/off", { method: "POST", body: JSON.stringify({ cur: f.cur, tf: f.tf }) });
      ["uaPwCur", "uaPwTf"].forEach((id) => { if (el(id)) el(id).value = ""; });
      renderPw();
      if (el("uaTfRec")) el("uaTfRec").hidden = true;
      if (el("uaTfBox")) el("uaTfBox").hidden = true;
      setMsg("uaTfMsg", "已关闭", "ok");
    } catch (err) {
      setMsg("uaTfMsg", err.message || "关闭失败", "err");
    }
  });

  /* ---------------- 锁定层 ---------------- */
  let lockShown = false;
  window.__ddshiftShowLock = function showLock() {
    const box = el("lockScreen");
    if (!box || lockShown) return;
    lockShown = true;
    box.hidden = false;
    document.documentElement.classList.add("lock-active");
    setTimeout(() => el("lockPw")?.focus(), 30);
  };
  async function tryUnlock() {
    const pw = el("lockPw")?.value || "";
    if (!pw) { if (el("lockMsg")) el("lockMsg").textContent = "请输入软件密码"; return; }
    try {
      await api("/user-account/pw/unlock", { method: "POST", body: JSON.stringify({ pw }) });
      location.reload();
    } catch (err) {
      if (el("lockMsg")) el("lockMsg").textContent = err.message || "密码不对";
      el("lockPw")?.select?.();
    }
  }
  el("lockGo")?.addEventListener("click", tryUnlock);
  el("lockPw")?.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); tryUnlock(); }
  });

  /* 关闭面板（收进托盘）时按设置重新上锁 */
  window.addEventListener("pagehide", () => {
    if (!uaPw.enabled) return;
    try {
      fetch("/api/v1/user-account/pw/relock", {
        method: "POST",
        keepalive: true,
        headers: { "Authorization": "Bearer " + (typeof TOKEN !== "undefined" ? TOKEN : ""), "Content-Type": "application/json" },
        body: "{}",
      });
    } catch (_) { /* ignore */ }
  });

  /* ---------------- 启动加载 ---------------- */
  window.loadUserAccount?.();
})();
