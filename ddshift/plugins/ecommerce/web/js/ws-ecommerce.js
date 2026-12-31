/* DDShift Cross-Border E-Commerce Workbench — Store Hub renderer, store/credential forms & page hooks. */
(function () {
  "use strict";

  const E = window.__ddshiftEcom;

  function renderEcommerceHub() {
    if (!E.dash) return;
    E.ensureEcomTotpTicker();
    const s = E.dash.summary || {};
    const allStores = E.dash.stores || [];

    // Sidebar badge
    setNavBadge("navEcomCount", s.total_stores || allStores.length || 0);

    // 1. Quick-Create Brand Strip
    const catalog = E.dash.catalog || [
      { key: "amazon", label: "Amazon", platform: "Amazon", count: 0 },
      { key: "tiktok_shop", label: "TikTok Shop", platform: "TikTok Shop", count: 0 },
      { key: "shopify", label: "Shopify", platform: "Shopify", count: 0 },
      { key: "temu", label: "Temu", platform: "Temu", count: 0 },
      { key: "shopee", label: "Shopee", platform: "Shopee", count: 0 },
      { key: "walmart", label: "Walmart", platform: "Walmart", count: 0 },
      { key: "ebay", label: "eBay", platform: "eBay", count: 0 },
      { key: "etsy", label: "Etsy", platform: "Etsy", count: 0 },
    ];
    const catGrid = $("ecomCatalogGrid");
    if (catGrid) {
      catGrid.innerHTML = catalog.map((c) => {
        return `<button class="aiw-plat-btn" type="button" data-ec-quick-create="${esc(c.platform || c.label)}" title="一键新建 ${esc(c.label)} 店铺窗口（默认打开前先测 IP 并内置卖家书签栏）">
          ${typeof window.bareBrandMarkHtml === "function" ? window.bareBrandMarkHtml(c.key || c.label, "aiw-plat-ico aiw-bare-mark") : ""}
          <span>${esc(c.label)}</span>
          ${c.count > 0 ? `<span class="aiw-plat-cnt">${c.count}</span>` : ""}
          <svg class="i aiw-plat-plus" aria-hidden="true"><use href="#i-plus"/></svg>
        </button>`;
      }).join("");
    }

    // 1.5 Live Anti-Association Security Posture Strip & sub-pages
    E.renderEcomSecurityStrip(allStores);
    E.renderEcommercePreflightPage();
    E.renderEcommerceMigrationPage();

    // 2. Store Isolation Table
    const hFilter = $("ecomHealthFilter")?.value || "all";
    let stores = allStores;
    if (hFilter === "locked_safe") {
      stores = stores.filter((x) => x.isolation_state === "locked_safe");
    } else if (hFilter === "no_proxy") {
      stores = stores.filter((x) => x.isolation_state === "no_proxy");
    } else if (hFilter === "ip_conflict") {
      stores = stores.filter((x) => x.isolation_state === "ip_conflict" || x.isolation_state === "ip_drift");
    }
    if ($("ecomStoresCount")) $("ecomStoresCount").textContent = `共 ${stores.length} 家店铺`;
    if ($("ecomExportCsvBtn")) $("ecomExportCsvBtn").hidden = allStores.length === 0;

    if ($("ecomStoresRows")) {
      if (!stores.length) {
        $("ecomStoresRows").innerHTML = `<tr><td colspan="4">
          <div class="panel-empty-clean" style="padding:36px 20px">
            <span class="empty-badge"><svg class="i"><use href="#i-shield"/></svg></span>
            <strong>当前暂无纳管的跨境店铺</strong>
            <span>点击上方平台按钮一键创建防关联卖家后台窗口，或点击右上角「新建 / 绑定店铺」</span>
          </div>
        </td></tr>`;
      } else {
        $("ecomStoresRows").innerHTML = stores.map((st) => {
          const slug = st.platform_slug || "amazon";
          const seq = profileSeq(st.profile_id);
          const isRunning = st.profile_status === "running";
          const isBusy = state.busy.has(st.profile_id);
          const runBadge = isRunning
            ? '<span class="ops-badge ok">运行中</span>'
            : (st.hibernated ? '<span class="ops-badge">已休眠</span>' : "");
          const roleBadge = st.account_role === "master"
            ? '<span class="ops-badge warn" title="法人主账号：打开前将二次确认防误触">主号</span>'
            : "";
          const tzShort = E.shortTzName(st.browser_timezone);
          const gateTxt = st.preflight_gate !== false ? " · 打开先测IP" : "";
          const ckTxt = st.cookie_count > 0 ? ` · ${st.cookie_count} Cookie` : "";
          const nameHasPlat = String(st.store_name || "").toLowerCase().includes(String(st.platform || "").toLowerCase());
          const subLine = `${nameHasPlat ? "" : st.platform + " · "}${st.region || "US"}站 · ${tzShort}${gateTxt}${ckTxt}`;

          // Column 2: Seller Credentials & Live 6-Digit 2FA Ticker + Autofill
          const hasCred = Boolean(st.cred_username || st.has_password || st.has_totp);
          let credHtml = "";
          if (st.has_totp && st.totp_code) {
            const rem = Number(st.totp_remaining || 30);
            credHtml = `<div class="aiw-proxy-row">
              <button type="button" class="ecom-totp-pill${rem <= 5 ? " is-expiring" : ""}" data-ec-copy-totp="${esc(st.profile_id)}" data-plat="${esc(slug)}" data-code="${esc(st.totp_code)}" data-remain="${rem}" title="点击复制实时 6 位 2FA 验证码${st.cred_username ? "（账号：" + esc(st.cred_username) + "）" : ""}">
                <span class="ecom-totp-val">${esc(E.formatTotpSpaced(st.totp_code))}</span>
                <span class="ecom-totp-sec">${rem}s</span>
              </button>
              ${isRunning ? `<button type="button" class="ops-badge accent ai-quota-btn" data-ec-autofill="${esc(st.profile_id)}" data-plat="${esc(slug)}" title="向运行中的卖家登录页自动填入账号、密码与实时 2FA">填入</button>` : ""}
              <button type="button" class="icon-btn" style="width:24px;height:24px" data-ec-cred="${esc(st.profile_id)}" data-plat="${esc(slug)}" title="编辑卖家账号与 2FA 密钥" aria-label="编辑卖家账号与 2FA">${icon("edit")}</button>
            </div>`;
          } else if (hasCred) {
            credHtml = `<div class="aiw-proxy-row">
              <button type="button" class="aiw-proxy-pill" data-ec-cred="${esc(st.profile_id)}" data-plat="${esc(slug)}" title="点击补充 2FA 密钥或修改卖家密码">
                <span>${esc(st.cred_username || "已存卖家密码")}</span>
                <svg class="i" aria-hidden="true"><use href="#i-edit"/></svg>
              </button>
              ${isRunning ? `<button type="button" class="ops-badge accent ai-quota-btn" data-ec-autofill="${esc(st.profile_id)}" data-plat="${esc(slug)}" title="向运行中的卖家登录页自动填入账号密码">填入</button>` : ""}
            </div>`;
          } else {
            credHtml = `<button type="button" class="aiw-bind-proxy" data-ec-cred="${esc(st.profile_id)}" data-plat="${esc(slug)}" title="保存卖家后台账号密码与 2FA 密钥（支持行内自动刷新 6 位验证码与一键填入）">
              <svg class="i" style="width:12px;height:12px" aria-hidden="true"><use href="#i-plus"/></svg><span>配置账号 / 2FA</span>
            </button>`;
          }

          // Column 3: Dedicated Proxy, ISP Type & Anti-Association Protection
          const note = (st.guard_notes && st.guard_notes[0]) || "";
          const guardOn = Boolean(st.store_guard_enabled);
          const lpf = st.last_preflight || {};
          const probeBtn = `<button type="button" class="ops-badge ai-quota-btn" data-ec-preflight="${esc(st.profile_id)}" title="测试当前店铺代理 IP 通不通、是不是机房 IP、有没有与其他店铺撞 IP"><svg class="i" style="width:10.5px;height:10.5px" aria-hidden="true"><use href="#i-bolt"/></svg><span>测 IP</span></button>`;
          let proxyCellHtml = "";
          if (!st.proxy_id) {
            const gateChip = guardOn
              ? `<button type="button" class="ops-badge warn ai-quota-btn" data-ec-guard="${esc(st.profile_id)}" data-enabled="1" title="防关联保护已开启：未绑定代理 IP 时禁止用本机网络直接打开，点击可关闭">未绑代理禁开</button>`
              : `<button type="button" class="ops-badge ai-quota-btn" data-ec-guard="${esc(st.profile_id)}" data-enabled="0" title="点击开启未绑代理禁开保护">开启保护</button>`;
            proxyCellHtml = `<div class="aiw-proxy-row">
              <button type="button" class="aiw-bind-proxy" data-ec-proxy="${esc(st.profile_id)}" data-seq="${seq}" ${isRunning ? "disabled" : ""} title="为该店铺绑定独立的静态住宅或本土宽带代理 IP">
                <svg class="i" style="width:12px;height:12px" aria-hidden="true"><use href="#i-plus"/></svg><span>绑定代理 IP</span>
              </button>
              ${gateChip}${probeBtn}
            </div>`;
          } else {
            const fl = flagOf(st.proxy_country);
            const cn = countryNameZh(st.proxy_country);
            const ipPart = st.proxy_exit_ip || (st.proxy_host ? `${st.proxy_host}:${st.proxy_port}` : st.proxy_name);
            const msPart = st.proxy_latency_ms != null ? `${st.proxy_latency_ms}ms` : "";
            const proxyLabel = [fl, cn, ipPart, msPart].filter(Boolean).join(" · ") || st.proxy_name || "独立代理";
            let gatePill = "";
            if (st.isolation_state === "ip_conflict") {
              gatePill = `<span class="ops-badge danger" title="${esc(note || "检测到与同平台其他店铺共用同一个代理 IP，已禁止打开")}">撞 IP 已拦截</span>`;
            } else if (st.isolation_state === "ip_drift") {
              gatePill = `<button type="button" class="ops-badge danger ai-quota-btn" data-ec-guard="${esc(st.profile_id)}" data-enabled="1" title="${esc(note || "当前出口 IP 与锁定的固定 IP 不一致，点击解除重新校准")}">IP 变动已拦</button>`;
            } else if (guardOn) {
              gatePill = `<button type="button" class="ops-badge ok ai-quota-btn" data-ec-guard="${esc(st.profile_id)}" data-enabled="1" title="已锁定固定出口 IP ${esc(st.bound_exit_ip || st.proxy_exit_ip || "")}，点击解除"><svg class="i" style="width:10.5px;height:10.5px" aria-hidden="true"><use href="#i-lock"/></svg><span>已锁固定 IP</span></button>`;
            } else {
              gatePill = `<button type="button" class="ops-badge ai-quota-btn" data-ec-guard="${esc(st.profile_id)}" data-enabled="0" title="点击开启防关联保护并锁定当前固定 IP"><svg class="i" style="width:10.5px;height:10.5px" aria-hidden="true"><use href="#i-lock"/></svg><span>锁固定 IP</span></button>`;
            }
            const dcWarn = lpf.ip_type === "datacenter"
              ? `<span class="ops-badge warn" title="上次检测识别为云服务器机房 IP (${esc(lpf.isp_org || "")})，高风控平台建议使用静态住宅宽带">机房IP</span>`
              : "";
            proxyCellHtml = `<div class="aiw-proxy-row">
              <button type="button" class="aiw-proxy-pill" data-ec-proxy="${esc(st.profile_id)}" data-seq="${seq}" ${isRunning ? "disabled" : ""} title="点击更换代理：${esc(proxyLabel)}"><span>${esc(proxyLabel)}</span><svg class="i" aria-hidden="true"><use href="#i-edit"/></svg></button>
              ${gatePill}${dcWarn}${probeBtn}
            </div>`;
          }

          return `<tr>
            <td>
              <div class="vault-site-cell">
                ${typeof window.bareBrandMarkHtml === "function" ? window.bareBrandMarkHtml(st.platform_slug || st.platform || st.store_name, "vault-brand-ico aiw-bare-mark") : ""}
                <div class="vault-site-meta">
                  <div style="display:flex;align-items:center;gap:5px;min-width:0">
                    ${seq ? `<span class="home-seq">#${seq}</span>` : ""}
                    <span class="vault-site-title" title="${esc(st.store_name)}">${esc(st.store_name)}</span>
                    ${roleBadge}${runBadge}
                  </div>
                  <div class="vault-site-sub" title="${esc(subLine)}">${esc(subLine)}</div>
                </div>
              </div>
            </td>
            <td>${credHtml}</td>
            <td>${proxyCellHtml}</td>
            <td style="text-align:right"><div class="action-cell" style="justify-content:flex-end;gap:4px">
              ${isRunning
                ? `<button class="btn small" type="button" data-ec-stop="${esc(st.profile_id)}" ${isBusy ? "disabled" : ""}>关闭</button>`
                : `<button class="btn small primary" type="button" data-ec-open="${esc(st.profile_id)}" ${isBusy ? "disabled" : ""}>打开</button>`}
              <button class="icon-btn" type="button" data-ec-edit="${esc(st.profile_id)}" title="编辑店铺站点、主子账号与打开前测 IP 开关" aria-label="编辑店铺配置">${icon("sliders")}</button>
              <button class="icon-btn danger" type="button" data-ec-del="${esc(st.id)}" title="从店铺列表移出（保留原浏览器窗口）" aria-label="移出店铺">${icon("trash")}</button>
            </div></td>
          </tr>`;
        }).join("");
      }
    }
  }
  E.renderEcommerceHub = renderEcommerceHub;

  window.loadEcommerceHub = async function loadEcommerceHub() {
    try {
      if (!state.profiles?.length && typeof refresh === "function") {
        await refresh({ silent: true }).catch(() => {});
      }
      const plat = $("ecomPlatFilter")?.value || "all";
      E.dash = await api(`/ecommerce-ops/dashboard?platform=${encodeURIComponent(plat)}`);
      renderEcommerceHub();
    } catch (err) {
      toast(err.message, true);
    }
  };

  // Store Hub Listeners
  $("ecomPlatFilter")?.addEventListener("change", () => window.loadEcommerceHub());
  $("ecomHealthFilter")?.addEventListener("change", renderEcommerceHub);
  $("ecomRefreshBtn")?.addEventListener("click", () => window.loadEcommerceHub());
  $("ecomPreflightAllBtn")?.addEventListener("click", async () => {
    const btn = $("ecomPreflightAllBtn");
    if (btn) btn.disabled = true;
    try {
      toast("正在逐个测试所有店铺的代理 IP 与防关联状态…");
      const res = await api("/ecommerce-ops/stores/preflight-all", { method: "POST", body: "{}" });
      await refresh({ silent: true });
      await window.loadEcommerceHub();
      toast(`已检测 ${res.checked_count} 家店铺 IP：${res.pass_count} 正常 · ${res.warn_count} 提示 · ${res.block_count} 未绑/异常`, res.block_count > 0);
    } catch (err) {
      toast(err.message, true);
    } finally {
      if (btn) btn.disabled = false;
    }
  });
  $("ecomExportCsvBtn")?.addEventListener("click", () => {
    downloadAuthedFile("/api/v1/ecommerce-ops/stores/export.csv", `ddshift-ecommerce-stores-${new Date().toISOString().slice(0, 10)}.csv`, "已导出防关联店铺台账 CSV");
  });

  function openEcomStoreEditor(prefillPid = "", presetPlat = "Amazon") {
    $("esProfile").innerHTML = profileOptionsHtml("新建独立防关联店铺窗口（推荐）");
    $("esProfile").value = prefillPid || "";
    const curPid = $("esProfile").value;
    const existing = curPid ? (E.dash?.stores || []).find((x) => x.profile_id === curPid) : null;
    const prof = curPid ? (state.profiles || []).find((x) => x.id === curPid) : null;
    const plat = existing?.platform || presetPlat || "Amazon";
    $("esPlatform").value = plat;
    $("esName").value = existing?.store_name || (prof ? prof.name : "");
    const reg = existing?.region || prof?.proxy?.country || "US";
    $("esRegion").value = Array.from($("esRegion").options).some((o) => o.value === reg) ? reg : "US";
    if ($("esAccountRole")) $("esAccountRole").value = existing?.account_role === "master" ? "master" : "sub";
    $("esSellerUrl").value = existing?.seller_url || "";
    $("esSellerUrl").placeholder = E.ECOM_SELLER_URLS[plat] || "https://sellercentral.amazon.com/";
    if ($("esProxy")) {
      const opts = [["", "暂不绑定（可在列表行内一键绑定独享代理）"], ...(state.proxies || []).map((px) => [
        px.id,
        `${px.name} · ${(px.protocol || "http").toUpperCase()}://${px.host}:${px.port}${px.exit_ip ? " (" + px.exit_ip + ")" : ""}`,
      ])];
      $("esProxy").innerHTML = opts.map(([v, l]) => `<option value="${esc(v)}">${esc(l)}</option>`).join("");
      $("esProxy").value = existing?.proxy_id || prof?.proxy_id || "";
    }
    if ($("esGuardEnabled")) $("esGuardEnabled").checked = existing ? Boolean(existing.store_guard_enabled) : true;
    if ($("esPreflightGate")) $("esPreflightGate").checked = existing ? Boolean(existing.preflight_gate !== false) : true;
    if ($("ecomStoreModalTitle")) $("ecomStoreModalTitle").textContent = existing ? "编辑跨境店铺配置" : "新建 / 绑定跨境店铺";
    if ($("esSaveBtn")) $("esSaveBtn").textContent = existing ? "保存店铺配置" : (curPid ? "绑定并开启防关联保护" : "创建店铺窗口");
    openModal("ecomStoreMask");
  }
  E.openEcomStoreEditor = openEcomStoreEditor;

  $("ecomUpsertStoreBtn")?.addEventListener("click", () => openEcomStoreEditor(""));
  $("esPlatform")?.addEventListener("change", () => {
    $("esSellerUrl").placeholder = E.ECOM_SELLER_URLS[$("esPlatform").value] || "https://sellercentral.amazon.com/";
  });
  $("esProfile")?.addEventListener("change", () => {
    const curPid = $("esProfile").value;
    const p = (state.profiles || []).find((x) => x.id === curPid);
    if (p && !$("esName").value) $("esName").value = p.name;
    if (p?.proxy_id && $("esProxy")) $("esProxy").value = p.proxy_id;
    if ($("esSaveBtn")) $("esSaveBtn").textContent = curPid ? "绑定并开启防关联保护" : "创建店铺窗口";
  });

  $("ecomStoreForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const saveBtn = $("esSaveBtn");
    if (saveBtn) saveBtn.disabled = true;
    try {
      const created = await api("/ecommerce-ops/stores", {
        method: "POST",
        body: JSON.stringify({
          profile_id: $("esProfile").value,
          platform: $("esPlatform").value,
          store_name: $("esName").value.trim(),
          region: $("esRegion").value || "US",
          account_role: $("esAccountRole")?.value || "sub",
          proxy_id: $("esProxy")?.value || "",
          seller_url: $("esSellerUrl").value.trim(),
          store_guard_enabled: Boolean($("esGuardEnabled")?.checked),
          preflight_gate: Boolean($("esPreflightGate")?.checked),
        }),
      });
      closeModal("ecomStoreMask");
      await refresh({ silent: true });
      await window.loadEcommerceHub();
      toast(`已就绪防关联跨境店铺：${created.store_name || $("esPlatform").value}`);
    } catch (err) {
      toast(err.message, true);
    } finally {
      if (saveBtn) saveBtn.disabled = false;
    }
  });

  $("page-ecommerce-hub")?.addEventListener("click", async (e) => {
    const quickBtn = e.target.closest("[data-ec-quick-create]");
    if (quickBtn) {
      const plat = quickBtn.dataset.ecQuickCreate;
      quickBtn.disabled = true;
      try {
        const created = await api("/ecommerce-ops/stores", {
          method: "POST",
          body: JSON.stringify({ platform: plat, region: "US", store_guard_enabled: true, preflight_gate: true }),
        });
        await refresh({ silent: true });
        await window.loadEcommerceHub();
        toast(`已创建防关联店铺窗口：${created.store_name || plat}`);
      } catch (err) {
        toast(err.message, true);
      } finally {
        quickBtn.disabled = false;
      }
      return;
    }

    const copyTotpBtn = e.target.closest("[data-ec-copy-totp]");
    if (copyTotpBtn) {
      const code = copyTotpBtn.dataset.code || "";
      if (code) {
        await navigator.clipboard.writeText(code).catch(() => {});
        toast(`已复制 6 位 2FA 验证码：${code}`);
      }
      return;
    }

    const autofillBtn = e.target.closest("[data-ec-autofill]");
    if (autofillBtn) {
      autofillBtn.disabled = true;
      try {
        const res = await api(`/profiles/${encodeURIComponent(autofillBtn.dataset.ecAutofill)}/autofill`, {
          method: "POST",
          body: JSON.stringify({ platform: autofillBtn.dataset.plat || "", submit: false }),
        });
        toast(`已自动填入卖家登录框（${(res.filled_fields || []).join(" / ") || "账密/2FA"}）`);
      } catch (err) {
        toast(err.message, true);
      } finally {
        autofillBtn.disabled = false;
      }
      return;
    }

    const pfBtn = e.target.closest("[data-ec-preflight]");
    if (pfBtn) {
      pfBtn.disabled = true;
      try {
        const rep = await api(`/ecommerce-ops/stores/${encodeURIComponent(pfBtn.dataset.ecPreflight)}/preflight`, {
          method: "POST",
          body: "{}",
        });
        E.openEcomPreflightReport(rep);
        await refresh({ silent: true });
        await window.loadEcommerceHub();
      } catch (err) {
        toast(err.message, true);
      } finally {
        pfBtn.disabled = false;
      }
      return;
    }

    const gotoBtn = e.target.closest("[data-ec-goto]");
    if (gotoBtn) {
      go(gotoBtn.dataset.ecGoto);
      return;
    }

    const prevGateBtn = e.target.closest("[data-ec-preview-gate]");
    if (prevGateBtn) {
      E.openGatePreviewModal();
      return;
    }

    const credBtn = e.target.closest("[data-ec-cred]");
    if (credBtn) {
      E.openEcomCredQuickModal(credBtn.dataset.ecCred, credBtn.dataset.plat || "");
      setTimeout(() => ($("ecCredUser")?.value ? $("ecCredTotp") : $("ecCredUser"))?.focus(), 60);
      return;
    }

    const proxyBtn = e.target.closest("[data-ec-proxy]");
    if (proxyBtn) {
      openQuickProxyModal(proxyBtn.dataset.ecProxy, proxyBtn.dataset.seq || "");
      return;
    }

    const guardBtn = e.target.closest("[data-ec-guard]");
    if (guardBtn) {
      const nextOn = guardBtn.dataset.enabled !== "1";
      try {
        const res = await api(`/ecommerce-ops/profiles/${guardBtn.dataset.ecGuard}/store-guard`, {
          method: "POST",
          body: JSON.stringify({ store_guard_enabled: nextOn, lock_current_ip: true }),
        });
        toast(nextOn
          ? `已开启防关联保护${res.bound_exit_ip ? `（已锁定固定 IP ${res.bound_exit_ip}）` : ""}`
          : "已关闭防关联保护");
        await refresh({ silent: true });
        await window.loadEcommerceHub();
      } catch (err) { toast(err.message, true); }
      return;
    }

    const openBtn = e.target.closest("[data-ec-open]");
    if (openBtn) {
      await E.launchStoreWithRoleGuard(openBtn.dataset.ecOpen);
      return;
    }

    const stopBtn = e.target.closest("[data-ec-stop]");
    if (stopBtn) {
      await stopProfile(stopBtn.dataset.ecStop);
      window.loadEcommerceHub();
      return;
    }

    const editBtn = e.target.closest("[data-ec-edit]");
    if (editBtn) {
      openEcomStoreEditor(editBtn.dataset.ecEdit);
      return;
    }

    const delBtn = e.target.closest("[data-ec-del]");
    if (delBtn) {
      try {
        await api(`/ecommerce-ops/stores/${delBtn.dataset.ecDel}`, { method: "DELETE" });
        await refresh({ silent: true });
        await window.loadEcommerceHub();
        toast("已从防关联店铺台账移出（原指纹窗口已保留）");
      } catch (err) { toast(err.message, true); }
    }
  });

  // Seller Credentials & Live 2FA Quick Modal Handlers
  $("ecCredTotp")?.addEventListener("input", async () => {
    const raw = $("ecCredTotp").value.trim();
    const box = $("ecCredTotpPreviewBox");
    if (!raw || !box) { if (box) box.hidden = true; return; }
    try {
      const gen = await api("/totp/generate", { method: "POST", body: JSON.stringify({ secret: raw }) });
      box.hidden = false;
      $("ecCredTotpLiveCode").textContent = `${E.formatTotpSpaced(gen.code)} · ${gen.remaining_seconds}s`;
    } catch {
      box.hidden = true;
    }
  });
  $("ecCredClearTotpBtn")?.addEventListener("click", async () => {
    if (!E.editingCredPid) return;
    try {
      await api(`/profiles/${encodeURIComponent(E.editingCredPid)}`, { method: "PATCH", body: JSON.stringify({ totp_secret: "" }) });
      $("ecCredTotp").value = "";
      $("ecCredTotp").placeholder = "粘贴 Base32 密钥或 otpauth:// 链接";
      $("ecCredClearTotpBtn").hidden = true;
      if ($("ecCredTotpPreviewBox")) $("ecCredTotpPreviewBox").hidden = true;
      await refresh({ silent: true });
      await window.loadEcommerceHub();
      toast("已解绑该店铺的 2FA 密钥");
    } catch (err) { toast(err.message, true); }
  });
  $("ecomCredForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!E.editingCredPid) return;
    const saveBtn = $("ecCredSaveBtn");
    if (saveBtn) saveBtn.disabled = true;
    try {
      const patchBody = { account_username: $("ecCredUser").value.trim() };
      const pw = $("ecCredPass").value;
      if (pw) patchBody.account_password = pw;
      const totp = $("ecCredTotp").value.trim();
      if (totp) patchBody.totp_secret = totp;
      await api(`/profiles/${encodeURIComponent(E.editingCredPid)}`, {
        method: "PATCH",
        body: JSON.stringify(patchBody),
      });
      await api("/ecommerce-ops/stores", {
        method: "POST",
        body: JSON.stringify({
          profile_id: E.editingCredPid,
          account_role: $("ecCredRole")?.value || "sub",
        }),
      });
      closeModal("ecomCredMask");
      await refresh({ silent: true });
      await window.loadEcommerceHub();
      toast("已保存卖家账密与 2FA 配置");
    } catch (err) {
      toast(err.message, true);
    } finally {
      if (saveBtn) saveBtn.disabled = false;
    }
  });

  if (typeof window.registerPageHooks === "function") {
    const ecomPages = ["ecommerce-hub", "ecommerce-preflight", "ecommerce-migration"];
    const ecomHook = {
      open() {
        window.loadEcommerceHub?.();
      },
      leave() {
        if (!ecomPages.includes(state.page)) E.stopEcomTotpTicker();
      },
      onRefresh() {
        window.loadEcommerceHub?.();
      },
    };
    for (const pg of ecomPages) {
      window.registerPageHooks(pg, ecomHook);
    }
    const activePage = ecomPages.find((pg) => $(`page-${pg}`)?.classList.contains("active"));
    if (activePage) {
      window.syncWorkspaceModeForPage?.(activePage);
      window.loadEcommerceHub?.();
    }
  }
})();
