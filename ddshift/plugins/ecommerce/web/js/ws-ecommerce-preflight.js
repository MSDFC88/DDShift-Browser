/* DDShift Cross-Border E-Commerce Workbench — Security strip, Pre-Flight IP Matrix & Cookie Migration. */
(function () {
  "use strict";

  const E = window.__ddshiftEcom;

  function renderEcomSecurityStrip(allStores) {
    const strip = $("ecomSecurityStrip");
    if (!strip) return;
    const total = allStores.length;
    const lockedSafe = allStores.filter((x) => x.isolation_state === "locked_safe").length;
    const noProxy = allStores.filter((x) => !x.proxy_id).length;
    const conflicts = allStores.filter((x) => x.isolation_state === "ip_conflict" || x.isolation_state === "ip_drift").length;
    const gated = allStores.filter((x) => x.preflight_gate !== false).length;
    const totpReady = allStores.filter((x) => x.has_totp).length;
    const totalCookies = allStores.reduce((acc, x) => acc + Number(x.cookie_count || 0), 0);

    const ipSub = conflicts > 0
      ? `⛔ ${conflicts} 家店铺撞 IP 或 IP 变动`
      : (noProxy > 0 ? `${noProxy} 家未绑代理（禁止本机直连打开）` : "全部店铺已绑定独立固定 IP");
    strip.innerHTML = `
      <div class="ecom-posture-card">
        <div class="ecom-posture-top">
          <span class="ecom-posture-k"><svg class="i" style="width:13px;height:13px;flex:none" aria-hidden="true"><use href="#i-lock"/></svg><span>固定代理 IP</span></span>
          <button class="ecom-posture-act" type="button" data-ec-goto="ecommerce-preflight">测 IP 绑定 →</button>
        </div>
        <div class="ecom-posture-v">${lockedSafe} / ${total} 家已绑代理 IP</div>
        <div class="ecom-posture-sub" title="${esc(ipSub)}">${esc(ipSub)}</div>
      </div>
      <div class="ecom-posture-card">
        <div class="ecom-posture-top">
          <span class="ecom-posture-k"><svg class="i" style="width:13px;height:13px;flex:none" aria-hidden="true"><use href="#i-shield"/></svg><span>打开前先测 IP</span></span>
          <button class="ecom-posture-act" type="button" data-ec-preview-gate="1">查看效果</button>
        </div>
        <div class="ecom-posture-v">${gated} / ${total} 家开启安全起始页</div>
        <div class="ecom-posture-sub">先看 IP 通不通，再进卖家后台</div>
      </div>
      <div class="ecom-posture-card">
        <div class="ecom-posture-top">
          <span class="ecom-posture-k"><svg class="i" style="width:13px;height:13px;flex:none" aria-hidden="true"><use href="#i-cookie"/></svg><span>2FA 与老店免登录</span></span>
          <button class="ecom-posture-act" type="button" data-ec-goto="ecommerce-migration">导入 Cookie →</button>
        </div>
        <div class="ecom-posture-v">${totpReady} 家 2FA · ${totalCookies} 条 Cookie</div>
        <div class="ecom-posture-sub">自动刷新验证码 · 导入 Cookie 免密</div>
      </div>`;
  }

  function renderEcommercePreflightPage() {
    if (!E.dash) return;
    const stores = E.dash.stores || [];
    if ($("epPickExistingProxy")) {
      const curVal = $("epPickExistingProxy").value;
      const opts = [["", "不选（使用下方粘贴的新代理串测试）"], ...(state.proxies || []).map((px) => [
        px.id,
        `${px.name} · ${(px.protocol || "http").toUpperCase()}://${px.host}:${px.port}${px.exit_ip ? " (" + px.exit_ip + ")" : ""}`,
      ])];
      $("epPickExistingProxy").innerHTML = opts.map(([v, l]) => `<option value="${esc(v)}">${esc(l)}</option>`).join("");
      if (curVal && opts.some(([v]) => v === curVal)) $("epPickExistingProxy").value = curVal;
    }
    if ($("epMatrixCount")) $("epMatrixCount").textContent = `共 ${stores.length} 家店铺`;
    const listEl = $("epStoreMatrixList");
    if (!listEl) return;
    if (!stores.length) {
      listEl.innerHTML = `<div class="panel-empty-clean" style="padding:28px 16px"><strong>暂无跨境店铺</strong><span>先在「我的跨境店铺」创建店铺窗口，即可在此测试和查看各店代理状态</span></div>`;
      return;
    }
    listEl.innerHTML = stores.map((st) => {
      const slug = st.platform_slug || "amazon";
      const seq = profileSeq(st.profile_id);
      const lpf = st.last_preflight || {};
      const checks = Array.isArray(lpf.checks) && lpf.checks.length ? lpf.checks : [
        { label: "代理连通", status: st.proxy_id ? "pass" : "block" },
        { label: "多店防撞 IP", status: st.isolation_state === "ip_conflict" ? "block" : "pass" },
        { label: "固定 IP 锁", status: st.bound_exit_ip ? "pass" : "warn" },
        { label: "宽带 / 机房", status: lpf.ip_type === "datacenter" ? "warn" : (st.proxy_id ? "pass" : "warn") },
        { label: "时区/WebRTC", status: st.webrtc_policy === "proxy" ? "pass" : "warn" },
      ];
      const pillsHtml = checks.map((c) => {
        const cls = c.status === "pass" ? "ok" : (c.status === "warn" ? "warn" : "danger");
        const sym = c.status === "pass" ? "✓" : (c.status === "warn" ? "!" : "✕");
        return `<span class="ops-badge ${cls}" title="${esc(c.detail || c.label)}">${sym} ${esc(c.label)}</span>`;
      }).join("");
      return `<div class="ecom-matrix-row">
        <div class="ecom-matrix-top">
          <div style="display:flex;align-items:center;gap:8px;min-width:0">
            ${typeof window.bareBrandMarkHtml === "function" ? window.bareBrandMarkHtml(slug || st.platform, "vault-brand-ico aiw-bare-mark") : ""}
            <strong style="font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${seq ? `#${seq} ` : ""}${esc(st.store_name)}</strong>
            <span class="muted" style="font-size:11.5px;white-space:nowrap">${esc(st.platform)} · ${esc(st.region || "US")}站</span>
          </div>
          <div style="display:flex;align-items:center;gap:6px;flex:none">
            <label style="display:inline-flex;align-items:center;gap:5px;font-size:11.5px;color:var(--muted);cursor:pointer" title="打开店铺窗口前先显示本地代理 IP 检测页">
              <span>打开前先测 IP</span>
              <input class="mem-switch" type="checkbox" data-ep-toggle-gate="${esc(st.profile_id)}" ${st.preflight_gate !== false ? "checked" : ""}>
            </label>
            <button class="btn small" type="button" data-ep-single-probe="${esc(st.profile_id)}">测 IP 详情</button>
          </div>
        </div>
        <div class="ecom-matrix-pills">${pillsHtml}</div>
      </div>`;
    }).join("");
  }

  function renderEcommerceMigrationPage() {
    if (!E.dash) return;
    const stores = E.dash.stores || [];
    if ($("emTargetStore")) {
      const prev = $("emTargetStore").value;
      $("emTargetStore").innerHTML = stores.length
        ? stores.map((st) => {
            const seq = profileSeq(st.profile_id);
            return `<option value="${esc(st.profile_id)}">${seq ? `#${seq} ` : ""}${esc(st.store_name)}（当前 ${st.cookie_count || 0} 条 Cookie）</option>`;
          }).join("")
        : `<option value="">请先创建跨境店铺窗口</option>`;
      if (prev && stores.some((s) => s.profile_id === prev)) $("emTargetStore").value = prev;
    }

    if ($("emStoreCount")) $("emStoreCount").textContent = `共 ${stores.length} 家店铺`;
    const patrolEl = $("emPatrolStoreList");
    if (!patrolEl) return;
    if (!stores.length) {
      patrolEl.innerHTML = `<div class="panel-empty-clean" style="padding:28px 16px"><strong>暂无跨境店铺</strong><span>创建店铺窗口后，可在此查看各店已存 Cookie 数量与卖家后台书签</span></div>`;
      return;
    }
    patrolEl.innerHTML = stores.map((st) => {
      const slug = st.platform_slug || "amazon";
      const seq = profileSeq(st.profile_id);
      const ckCount = Number(st.cookie_count || 0);
      const bms = (st.seller_bookmarks || []).slice(0, 4);
      const bmPills = bms.map((b) => `<span class="ops-badge" title="${esc(b.url)}">${esc(b.title)}</span>`).join("");
      return `<div class="ecom-matrix-row">
        <div class="ecom-matrix-top">
          <div style="display:flex;align-items:center;gap:8px;min-width:0">
            ${typeof window.bareBrandMarkHtml === "function" ? window.bareBrandMarkHtml(slug || st.platform, "vault-brand-ico aiw-bare-mark") : ""}
            <div style="min-width:0">
              <div style="font-size:13px;font-weight:600;color:var(--text)">${seq ? `#${seq} ` : ""}${esc(st.store_name)}</div>
              <div class="muted" style="font-size:11px">已存 ${ckCount} 条 Cookie · 内置 ${bms.length} 个卖家后台书签</div>
            </div>
          </div>
          <div style="display:flex;align-items:center;gap:6px;flex:none">
            ${ckCount > 0
              ? `<button class="btn small" type="button" data-em-export-one="${esc(st.profile_id)}">导出备份</button>`
              : `<button class="btn small" type="button" data-em-pick-store="${esc(st.profile_id)}">填入导入</button>`}
            <button class="btn small primary" type="button" data-em-open-store="${esc(st.profile_id)}">打开店铺</button>
          </div>
        </div>
        <div class="ecom-matrix-pills">${bmPills}</div>
      </div>`;
    }).join("");
  }

  // Preflight Report Modal Handlers
  $("epfRecheckBtn")?.addEventListener("click", async () => {
    if (!E.activePreflightPid) return;
    const btn = $("epfRecheckBtn");
    btn.disabled = true;
    try {
      const rep = await api(`/ecommerce-ops/stores/${encodeURIComponent(E.activePreflightPid)}/preflight`, { method: "POST", body: "{}" });
      E.openEcomPreflightReport(rep);
      await refresh({ silent: true });
      await window.loadEcommerceHub();
    } catch (err) {
      toast(err.message, true);
    } finally {
      btn.disabled = false;
    }
  });
  $("epfOpenStoreBtn")?.addEventListener("click", async () => {
    if (!E.activePreflightPid) return;
    closeModal("ecomPreflightMask");
    await E.launchStoreWithRoleGuard(E.activePreflightPid);
  });

  // Security Gate Preview Modal Handlers
  $("egpStoreSelect")?.addEventListener("change", () => E.renderGatePreviewContent());
  $("egpGoBindProxyBtn")?.addEventListener("click", () => {
    closeModal("ecomGatePreviewMask");
    go("ecommerce-preflight");
  });

  // Page 2: Proxy Purity Probe & Pre-Flight Gate Matrix Handlers
  $("epPreviewGateTopBtn")?.addEventListener("click", () => E.openGatePreviewModal());
  $("epRunAllMatrixBtn")?.addEventListener("click", async () => {
    const btn = $("epRunAllMatrixBtn");
    if (btn) btn.disabled = true;
    try {
      toast("正在逐个测试所有店铺的代理 IP 与防关联状态…");
      const res = await api("/ecommerce-ops/stores/preflight-all", { method: "POST", body: "{}" });
      await refresh({ silent: true });
      await window.loadEcommerceHub();
      toast(`全部店铺 IP 检测完成：${res.pass_count} 正常 · ${res.warn_count} 提示 · ${res.block_count} 未绑/异常`, res.block_count > 0);
    } catch (err) { toast(err.message, true); }
    finally { if (btn) btn.disabled = false; }
  });

  $("epRunProbeBtn")?.addEventListener("click", async () => {
    const btn = $("epRunProbeBtn");
    const proxyId = $("epPickExistingProxy")?.value || "";
    const text = $("epProbeInput")?.value.trim() || "";
    if (!proxyId && !text) return toast("请先选择代理池节点，或在输入框粘贴代理串", true);
    btn.disabled = true;
    try {
      const reqPayload = text ? { text } : { proxy_id: proxyId };
      const res = await api("/ecommerce-ops/proxy-probe", { method: "POST", body: JSON.stringify(reqPayload) });
      E.lastProbedProxyPayload = reqPayload;
      const pr = res.probe || {};
      const ok = pr.status === "ok" || pr.status === "slow";
      const stores = E.dash?.stores || [];
      const storeOpts = stores.map((st) => `<option value="${esc(st.profile_id)}">#${profileSeq(st.profile_id)} ${esc(st.store_name)} (${esc(st.platform)})</option>`).join("");
      const ispCls = pr.ip_type === "datacenter" ? "warn" : (ok ? "ok" : "danger");
      const colBadge = res.has_collision
        ? `<span class="ops-badge danger">⛔ 与现有店铺撞 IP：${esc(res.colliding_stores.map((c) => c.store_name).join("、"))}</span>`
        : `<span class="ops-badge ok">✓ 未与现有店铺撞 IP</span>`;
      const wrap = $("epProbeResultWrap");
      if (wrap) {
        wrap.hidden = false;
        wrap.innerHTML = `<div class="ecom-probe-box">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
            <strong style="font-size:13.5px;font-variant-numeric:tabular-nums">${ok ? `实测出口：${esc(pr.exit_ip)}` : `探测失败：${esc(pr.error || "连接超时")}`}</strong>
            <div style="display:flex;gap:5px;flex-wrap:wrap">
              ${ok ? `<span class="ops-badge ${ispCls}">${esc(pr.ip_type_label || "网络正常")}${pr.isp_org ? " · " + esc(pr.isp_org.slice(0, 26)) : ""}</span>` : `<span class="ops-badge danger">连接不可用</span>`}
              ${ok ? colBadge : ""}
            </div>
          </div>
          ${ok ? `<div class="muted" style="font-size:12px">地区：${esc([pr.country, pr.region, pr.city].filter(Boolean).join(" · ") || "未知")} · 时区：${esc(pr.timezone || "自动")} · 延迟：${pr.latency_ms ?? "—"} ms</div>` : ""}
          ${stores.length && ok ? `<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding-top:6px;border-top:1px solid var(--border)">
            <select class="select" id="epBindTargetStore" style="flex:1;min-width:170px;height:31px;font-size:12px">${storeOpts}</select>
            <button class="btn small primary" type="button" id="epBindNowBtn" ${res.has_collision ? "disabled" : ""}>一键入库并绑定锁死 IP</button>
          </div>` : ""}
        </div>`;
      }
    } catch (err) {
      toast(err.message, true);
    } finally {
      btn.disabled = false;
    }
  });

  $("page-ecommerce-preflight")?.addEventListener("click", async (e) => {
    if (e.target.closest("#epBindNowBtn")) {
      const btn = e.target.closest("#epBindNowBtn");
      const targetPid = $("epBindTargetStore")?.value || "";
      if (!targetPid || !E.lastProbedProxyPayload) return;
      btn.disabled = true;
      try {
        const rep = await api(`/ecommerce-ops/stores/${encodeURIComponent(targetPid)}/bind-proxy`, {
          method: "POST",
          body: JSON.stringify(E.lastProbedProxyPayload),
        });
        await refresh({ silent: true });
        await window.loadEcommerceHub();
        toast(`已成功绑定独享代理并锁定白名单 IP：${rep.exit_ip || ""}`);
      } catch (err) { toast(err.message, true); }
      finally { btn.disabled = false; }
      return;
    }
    const singleBtn = e.target.closest("[data-ep-single-probe]");
    if (singleBtn) {
      singleBtn.disabled = true;
      try {
        const rep = await api(`/ecommerce-ops/stores/${encodeURIComponent(singleBtn.dataset.epSingleProbe)}/preflight`, { method: "POST", body: "{}" });
        E.openEcomPreflightReport(rep);
        await refresh({ silent: true });
        await window.loadEcommerceHub();
      } catch (err) { toast(err.message, true); }
      finally { singleBtn.disabled = false; }
    }
  });

  $("page-ecommerce-preflight")?.addEventListener("change", async (e) => {
    const sw = e.target.closest("[data-ep-toggle-gate]");
    if (!sw) return;
    try {
      await api("/ecommerce-ops/stores", {
        method: "POST",
        body: JSON.stringify({ profile_id: sw.dataset.epToggleGate, preflight_gate: Boolean(sw.checked) }),
      });
      await window.loadEcommerceHub();
      toast(sw.checked ? "已开启「打开前先测 IP」保护" : "已关闭「打开前先测 IP」（点打开将直达卖家后台）");
    } catch (err) { toast(err.message, true); }
  });

  // Page 3: Old Store Cookie Migration & Read-Only AI Patrol Handlers
  $("emBackHubBtn")?.addEventListener("click", () => go("ecommerce-hub"));
  $("emImportCookieBtn")?.addEventListener("click", async () => {
    const pid = $("emTargetStore")?.value || "";
    const text = $("emCookieText")?.value.trim() || "";
    const mode = $("emCookieMode")?.value || "merge";
    if (!pid) return toast("请先选择目标跨境店铺窗口", true);
    if (!text) return toast("请先粘贴 JSON 或 Netscape 格式的店铺 Cookie", true);
    const btn = $("emImportCookieBtn");
    btn.disabled = true;
    try {
      const res = await api(`/profiles/${encodeURIComponent(pid)}/cookies`, {
        method: "PUT",
        body: JSON.stringify({ text, mode }),
      });
      $("emCookieText").value = "";
      await refresh({ silent: true });
      await window.loadEcommerceHub();
      toast(`已成功免重登写入 ${res.applied ?? res.parsed ?? 0} 条卖家 Cookie`);
    } catch (err) { toast(err.message, true); }
    finally { btn.disabled = false; }
  });
  $("emExportJsonBtn")?.addEventListener("click", () => {
    const pid = $("emTargetStore")?.value || "";
    if (!pid) return toast("请先选择要导出备份的店铺", true);
    downloadAuthedFile(`/api/v1/profiles/${encodeURIComponent(pid)}/cookies/export?format=json`, `store-cookies-${pid}.json`, "已导出店铺登录态 Cookie JSON 备份");
  });
  $("emClearCookieBtn")?.addEventListener("click", async () => {
    const pid = $("emTargetStore")?.value || "";
    if (!pid) return toast("请先选择目标店铺", true);
    const ok = await askConfirm({ title: "清空店铺沙箱 Cookie", text: "确定清空该店铺窗口内的全部登录 Cookie 吗？清空后需重新登录或导入备份。", okText: "确认清空", danger: true });
    if (!ok) return;
    try {
      await api(`/profiles/${encodeURIComponent(pid)}/cookies`, { method: "DELETE" });
      await refresh({ silent: true });
      await window.loadEcommerceHub();
      toast("已清空该店铺沙箱 Cookie");
    } catch (err) { toast(err.message, true); }
  });

  $("page-ecommerce-migration")?.addEventListener("click", async (e) => {
    const pickBtn = e.target.closest("[data-em-pick-store]");
    if (pickBtn) {
      if ($("emTargetStore")) $("emTargetStore").value = pickBtn.dataset.emPickStore;
      $("emCookieText")?.focus();
      return;
    }
    const expBtn = e.target.closest("[data-em-export-one]");
    if (expBtn) {
      const pid = expBtn.dataset.emExportOne;
      downloadAuthedFile(`/api/v1/profiles/${encodeURIComponent(pid)}/cookies/export?format=json`, `store-cookies-${pid}.json`, "已导出店铺 Cookie JSON 备份");
      return;
    }
    const openBtn = e.target.closest("[data-em-open-store]");
    if (openBtn) {
      await E.launchStoreWithRoleGuard(openBtn.dataset.emOpenStore);
    }
  });

  Object.assign(E, {
    renderEcomSecurityStrip,
    renderEcommercePreflightPage,
    renderEcommerceMigrationPage,
  });
})();
