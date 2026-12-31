/* DD Shift account menu, license activation and about dialog. */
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
  function openAbout() {
    const ver = document.querySelector('meta[name="ddshift-version"]')?.content || "";
    if (el("aboutVer")) el("aboutVer").textContent = "版本 " + ver;
    openModal("aboutMask");
  }
  const UACTIONS = {
    user: () => { if (typeof go === "function") go("user-settings"); window.loadUserAccount?.(); },
    settings: () => gotoSetting("general"),
    auth: () => openLicenseDialog(),
    about: () => openAbout(),
  };
  document.querySelectorAll("[data-umenu]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      closeUserMenu();
      UACTIONS[btn.dataset.umenu]?.();
    });
  });
  el("aboutUpdateBtn")?.addEventListener("click", () => {
    closeModal("aboutMask");
    gotoSetting("general");
    setTimeout(() => el("updCheckBtn")?.click(), 350);
  });
  el("aboutHelpBtn")?.addEventListener("click", () => {
    closeModal("aboutMask");
    if (typeof go === "function") go("help");
  });

  /* ---------------- 授权 ---------------- */
  let _licState = { valid: false, reason: "" };
  function renderLicense(info) {
    if (!info) return;
    _licState = info;
    const ok = !!info.valid;
    if (el("licMachine") && info.machine_id) el("licMachine").value = info.machine_id;
    const state = el("licState");
    if (state) {
      state.classList.toggle("ok", ok);
      if (ok) {
        const plan = info.plan_label || info.plan || "已授权";
        state.textContent = info.expires_at ? `已授权 · ${plan} · 到期 ${String(info.expires_at).slice(0, 10)}` : `已授权 · ${plan}`;
      } else {
        state.textContent = info.reason || "未授权";
      }
    }
    const label = el("licCodeLabel");
    if (label) label.textContent = ok ? "更新激活码（续费后粘贴新的激活码）" : "粘贴激活码";
    const act = el("licActivate");
    if (act) act.textContent = ok ? "更新" : "激活";
    const code = el("licCode");
    if (ok && code) { code.value = ""; code.placeholder = "续费后把新的激活码粘贴到这里"; }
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
  function openLicenseDialog() {
    licMsg("");
    openModal("licenseMask");
    refreshLicense();
  }
  window.openLicenseDialog = openLicenseDialog;
  window.refreshLicense = refreshLicense;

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
        setTimeout(() => { closeModal("licenseMask"); window.location.reload(); }, 700);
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

  /* 启动时检查授权；未授权弹出激活窗口 */
  async function bootLicense() {
    const info = await refreshLicense();
    if (info && !info.valid) openLicenseDialog();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", bootLicense);
  else bootLicense();
})();
