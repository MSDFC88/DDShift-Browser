/* DD Shift account menu, license page and about page. */
(function () {
  "use strict";
  const el = (id) => document.getElementById(id);

  /* ---------------- 左下角头像菜单 ---------------- */
  function closeUserMenu() {
    const chip = el("uchip");
    const menu = el("umenu");
    if (!chip || !menu) return;
    menu.hidden = true;
    chip.setAttribute("aria-expanded", "false");
  }
  function toggleUserMenu() {
    const chip = el("uchip");
    const menu = el("umenu");
    if (!chip || !menu) return;
    const open = menu.hidden;
    menu.hidden = !open;
    chip.setAttribute("aria-expanded", open ? "true" : "false");
  }
  const chip = el("uchip");
  if (chip) {
    chip.addEventListener("click", (e) => { e.stopPropagation(); toggleUserMenu(); });
    chip.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggleUserMenu(); }
    });
  }
  document.addEventListener("click", (e) => {
    const menu = el("umenu");
    if (menu && !menu.hidden && !e.target.closest("#umenu") && !e.target.closest("#uchip")) closeUserMenu();
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeUserMenu(); });

  function gotoSetting(cat) {
    if (typeof go === "function") go("settings");
    window.openSettingsSection?.(cat);
  }
  const UACTIONS = {
    user: () => { if (typeof go === "function") go("user-settings"); window.loadUserAccount?.(); },
    settings: () => gotoSetting("general"),
    auth: () => { if (typeof go === "function") go("license"); },
    about: () => { if (typeof go === "function") go("about"); },
  };
  document.querySelectorAll("[data-umenu]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      closeUserMenu();
      UACTIONS[btn.dataset.umenu]?.();
    });
  });

  /* ---------------- 授权页 ---------------- */
  let _licState = { valid: false, reason: "" };
  function renderLicense(info) {
    if (!info) return;
    _licState = info;
    const ok = !!info.valid;
    if (el("licMachine") && info.machine_id) el("licMachine").value = info.machine_id;
    const plan = info.plan_label || info.plan || "已授权";
    const state = el("licState");
    if (state) {
      state.classList.toggle("ok", ok);
      if (ok) {
        state.textContent = info.expires_at ? `已授权 · ${plan} · 到期 ${String(info.expires_at).slice(0, 10)}` : `已授权 · ${plan}`;
      } else {
        state.textContent = info.reason || "未授权";
      }
    }
    const abv = el("abLicVal");
    if (abv) abv.textContent = ok ? `已授权 · ${plan}` : "未授权";
    const act = el("licActivate");
    if (act) act.textContent = ok ? "更新激活码" : "激活";
    const code = el("licCode");
    if (code) code.placeholder = ok ? "粘贴新的激活码" : "把卖家发给你的激活码粘贴到这里";
  }
  function licMsg(text, isErr) {
    const m = el("licMsg");
    if (!m) return;
    m.hidden = !text;
    m.textContent = text || "";
    m.classList.toggle("err", !!isErr);
    m.classList.toggle("ok", !isErr && !!text);
  }
  async function refreshLicense() {
    try {
      const info = await api("/license");
      renderLicense(info);
      return info;
    } catch (_) {
      return null;
    }
  }
  window.refreshLicense = refreshLicense;
  window.loadLicensePage = function () {
    licMsg("");
    refreshLicense();
  };

  el("licCopyMachine")?.addEventListener("click", async () => {
    const v = el("licMachine")?.value || "";
    if (!v) return;
    try { await navigator.clipboard.writeText(v); toast("机器码已复制"); }
    catch (_) { el("licMachine").select(); document.execCommand?.("copy"); toast("机器码已复制"); }
  });
  el("licActivate")?.addEventListener("click", async () => {
    const code = (el("licCode")?.value || "").trim();
    if (!code) { licMsg("请先粘贴激活码", true); return; }
    const btn = el("licActivate");
    btn.disabled = true;
    licMsg("正在验证…", false);
    try {
      const r = await api("/license/activate", { method: "POST", body: JSON.stringify({ code }) });
      if (r && r.valid) {
        renderLicense(r);
        licMsg("激活成功", false);
        toast("激活成功");
        setTimeout(() => { window.location.reload(); }, 700);
      } else {
        renderLicense(r || { valid: false, reason: "激活码无效" });
        licMsg(r?.reason || "激活码无效", true);
      }
    } catch (err) {
      renderLicense({ valid: false, reason: err.code === "LICENSE_EXPIRED" ? err.message : (err.message || "激活失败") });
      licMsg(err.message || "激活失败", true);
    } finally {
      btn.disabled = false;
    }
  });

  /* ---------------- 关于 DD Shift 页 ---------------- */
  const AB_POLL_MS = 1000;
  const AB_BUSY_STATES = ["checking", "downloading", "verifying", "applying"];
  let _abTimer = null;
  let _abStatus = null;
  let _abCheck = null;
  let _abCheckErr = "";
  let _abChecking = false;
  let _abAbout = null;

  function abVer() {
    return (typeof PAGE_VERSION === "string" && PAGE_VERSION) || document.querySelector('meta[name="ddshift-version"]')?.content || "";
  }
  function abAgo(iso) {
    const t = Date.parse(iso || "");
    if (!t) return "";
    const s = Math.max(0, Math.round((Date.now() - t) / 1000));
    if (s < 60) return "刚刚检查";
    if (s < 3600) return Math.floor(s / 60) + " 分钟前检查";
    const d = new Date(t);
    return `${d.getMonth() + 1}月${d.getDate()}日检查`;
  }
  function abDraw() {
    const ic = el("abIc"), l1 = el("abL1"), l2 = el("abL2"), goBtn = el("abGo"), sep = el("abSep");
    if (!ic || !l1 || !l2 || !goBtn) return;
    const ver = abVer();
    const job = (_abStatus && _abStatus.job) || null;
    const check = _abCheck;
    let cls = "", icon = "", text = "", sub = "版本 v" + ver, btn = "", disabled = false, act = "check";

    if (_abChecking || (job && job.state === "checking")) {
      cls = "spin"; text = "正在检查更新…"; btn = "再查一次"; disabled = true;
    } else if (job && ["downloading", "verifying", "applying"].includes(job.state)) {
      cls = "spin";
      text = `正在下载新版本 ${job.target_version || ""}… ${Math.round(Number(job.percent || 0))}%`;
    } else if (job && job.state === "ready_manual") {
      cls = "ok"; icon = "✓";
      text = "离新版本只差一步了！按安装程序提示完成更新即可。";
      sub = `版本 v${ver}　→　v${job.target_version || ""}`;
    } else if (job && job.state === "error") {
      cls = "warn"; icon = "!";
      text = "更新失败，请稍后再试";
      sub = job.error || ("版本 v" + ver);
      btn = "再查一次";
    } else if (_abCheckErr) {
      cls = "warn"; icon = "!";
      text = "检查更新失败，稍后再试";
      sub = `版本 v${ver}　·　可能是网络没连上`;
      btn = "再查一次";
    } else if (!check) {
      cls = "spin"; text = "正在检查更新…"; btn = "再查一次"; disabled = true;
    } else if (check.channel_isolated) {
      cls = "warn"; icon = "!";
      text = check.message || "当前为独立更新通道";
      btn = "再查一次";
    } else if (check.has_update) {
      cls = "acc"; icon = "↓";
      text = `发现新版本 v${check.latest_version}`;
      sub = `版本 v${ver}　→　v${check.latest_version}`;
      btn = "下载并更新"; act = "install";
    } else {
      cls = "ok"; icon = "✓";
      text = "DD Shift 已是最新版本";
      sub = `版本 v${ver}　·　${abAgo(check.checked_at) || "刚刚检查"}`;
      btn = "再查一次";
    }

    ic.className = "ab-ic" + (cls ? " " + cls : "");
    ic.textContent = icon;
    l1.textContent = text;
    l2.textContent = sub;
    goBtn.textContent = btn;
    goBtn.hidden = !btn;
    goBtn.disabled = disabled;
    goBtn.dataset.act = act;
    if (sep) sep.hidden = !btn;
  }
  async function abPoll() {
    try {
      const st = await api("/system/update/status");
      if (st) {
        _abStatus = st;
        if (st.last_check) _abCheck = st.last_check;
        if (typeof syncServerVersion === "function" && st.current_version) syncServerVersion(st.current_version);
      }
    } catch (_) {}
    abDraw();
  }
  async function abCheckNow() {
    _abChecking = true;
    _abCheckErr = "";
    abDraw();
    try {
      const r = await api("/system/update/check", { method: "POST" });
      _abCheck = r || null;
    } catch (err) {
      _abCheckErr = err.message || "检查更新失败";
    } finally {
      _abChecking = false;
    }
    await abPoll();
  }
  function aboutStop() {
    if (_abTimer) { clearInterval(_abTimer); _abTimer = null; }
  }
  function aboutShowMain() {
    if (el("abMain")) el("abMain").hidden = false;
    if (el("abView")) el("abView").hidden = true;
  }
  function aboutShowView(title, body) {
    if (el("abMain")) el("abMain").hidden = true;
    if (el("abView")) el("abView").hidden = false;
    if (el("abVt")) el("abVt").textContent = title;
    const vb = el("abVb");
    if (vb) { vb.textContent = body; vb.scrollTop = 0; }
  }
  window.loadAboutPage = function () {
    aboutShowMain();
    _abStatus = null;
    _abCheck = null;
    _abCheckErr = "";
    refreshLicense();
    abCheckNow();
    aboutStop();
    _abTimer = setInterval(() => {
      const page = el("page-about");
      if (!page || !page.classList.contains("active")) { aboutStop(); return; }
      const job = _abStatus && _abStatus.job;
      if (_abChecking || (job && AB_BUSY_STATES.includes(job.state))) abPoll();
    }, AB_POLL_MS);
  };

  el("abGo")?.addEventListener("click", async () => {
    const btn = el("abGo");
    if (btn.dataset.act === "install") {
      btn.disabled = true;
      try {
        await api("/system/update/install", { method: "POST" });
        toast("已开始下载新版本，请稍候…");
      } catch (err) {
        btn.disabled = false;
        toast(err.message || "启动更新失败", true);
      }
      await abPoll();
      return;
    }
    abCheckNow();
  });
  el("abNotes")?.addEventListener("click", async () => {
    if (!_abAbout) {
      try { _abAbout = await api("/about"); } catch (_) { _abAbout = null; }
    }
    const notes = _abAbout && Array.isArray(_abAbout.notes) ? _abAbout.notes.join("\n") : "";
    aboutShowView("本次更新了什么", notes ? `v${_abAbout.version || abVer()}（当前版本）\n\n${notes}` : "没有找到这一版的更新说明");
  });
  el("abUsage")?.addEventListener("click", () => { if (typeof go === "function") go("help"); });
  el("abLic")?.addEventListener("click", () => { if (typeof go === "function") go("license"); });
  el("abBack")?.addEventListener("click", aboutShowMain);

  /* 启动时检查授权；未授权跳到授权页 */
  async function bootLicense() {
    const info = await refreshLicense();
    if (info && !info.valid && typeof go === "function") go("license");
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", bootLicense);
  else bootLicense();
})();
