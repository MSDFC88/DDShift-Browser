/* DDShift Cross-Border E-Commerce Workbench — shared state, badges, TOTP ticker & modals. */
(function () {
  "use strict";

  const E = (window.__ddshiftEcom = window.__ddshiftEcom || {});

  E.dash = null;
  E.vocTab = "voc";
  E.activeWarningListingId = "";
  E.activePreflightPid = "";
  E.editingCredPid = "";
  E.editingCredPlat = "";
  E.lastProbedProxyPayload = null;

  E.LOCAL_FEE_PRESETS = {
    "Amazon": { platform_fee_pct: 15.0, fulfillment_fee: 5.40, affiliate_or_ad_pct: 12.0, return_rate_pct: 4.5, note: "含 15% 类目佣金 + FBA 尾程派送费 + 12% PPC 广告 TACoS" },
    "TikTok Shop": { platform_fee_pct: 6.0, fulfillment_fee: 4.80, affiliate_or_ad_pct: 18.0, return_rate_pct: 5.0, note: "含 6% 小店佣金 + FBT 尾程 + 15% 达人佣金 + 3% 投流" },
    "Shopify": { platform_fee_pct: 3.4, fulfillment_fee: 7.50, affiliate_or_ad_pct: 25.0, return_rate_pct: 3.0, note: "含 Stripe/PayPal 费率 + 国际专线运费 + Meta/Google CPA" },
    "Temu": { platform_fee_pct: 0.0, fulfillment_fee: 3.90, affiliate_or_ad_pct: 5.0, return_rate_pct: 4.0, note: "半托管核价模型：本土仓尾程 + 活动促销预留" },
    "Shopee": { platform_fee_pct: 8.0, fulfillment_fee: 2.20, affiliate_or_ad_pct: 10.0, return_rate_pct: 3.5, note: "含佣金 + 免运活动服务费 + 站内搜索广告预留" },
    "Walmart": { platform_fee_pct: 15.0, fulfillment_fee: 5.10, affiliate_or_ad_pct: 10.0, return_rate_pct: 4.0, note: "含 15% 类目佣金 + WFS 仓配费 + 站内广告预留" },
  };

  E.ECOM_SELLER_URLS = {
    "Amazon": "https://sellercentral.amazon.com/",
    "TikTok Shop": "https://seller-us.tiktok.com/",
    "Shopify": "https://admin.shopify.com/",
    "Temu": "https://seller.temu.com/",
    "Shopee": "https://seller.shopee.com/",
    "Walmart": "https://seller.walmart.com/",
    "eBay": "https://www.ebay.com/sh/ovw",
    "Etsy": "https://www.etsy.com/your/shops/me/dashboard",
  };

  function storeHealthBadge(st, guarded) {
    if (st === "ip_conflict") return `<span class="ops-badge danger">防关联拦截 / IP 风险</span>`;
    if (st === "urgent_action") return `<span class="ops-badge danger">紧急履约 / 绩效告警</span>`;
    if (st === "risk_warning") return `<span class="ops-badge warn">库存 / 差评预警</span>`;
    return guarded
      ? `<span class="ops-badge ok">已锁固定 IP</span>`
      : `<span class="ops-badge warn">未开启保护</span>`;
  }

  function profitStageBadge(stage) {
    const map = {
      evaluating: ["测算评估中", ""],
      sampling: ["立项打样中", "accent"],
      launched: ["已上架在售", "ok"],
      dropped: ["已淘汰", "warn"],
    };
    const [label, cls] = map[stage] || [stage, ""];
    return `<span class="ops-badge ${cls}">${esc(label)}</span>`;
  }

  function affStageBadge(stage) {
    const map = {
      outreach: ["建联洽谈中", ""],
      shipped: ["样品在途", "warn"],
      delivered: ["已签收催片", "accent"],
      posted: ["已发片挂车", "ok"],
      converting: ["持续爆单", "ok"],
    };
    const [label, cls] = map[stage] || [stage, ""];
    return `<span class="ops-badge ${cls}">${esc(label)}</span>`;
  }

  function shortTzName(tz) {
    const s = String(tz || "").trim();
    if (!s) return "跟随代理";
    return s.includes("/") ? s.split("/").pop().replace(/_/g, " ") : s;
  }

  let ecomTotpTimer = null;
  let ecomTotpBusy = false;

  function stopEcomTotpTicker() {
    if (ecomTotpTimer) {
      clearInterval(ecomTotpTimer);
      ecomTotpTimer = null;
    }
  }

  function formatTotpSpaced(code) {
    const s = String(code || "").trim();
    return s.length === 6 ? `${s.slice(0, 3)} ${s.slice(3)}` : s;
  }

  function ensureEcomTotpTicker() {
    if (ecomTotpTimer) return;
    ecomTotpTimer = setInterval(async () => {
      if (state.page !== "ecommerce-hub" || ecomTotpBusy) return;
      const pills = document.querySelectorAll("#ecomStoresRows [data-ec-copy-totp]");
      if (!pills.length) return;
      ecomTotpBusy = true;
      try {
        for (const el of pills) {
          let rem = Number(el.dataset.remain || 0) - 1;
          if (rem <= 0) {
            const pid = el.dataset.ecCopyTotp;
            const plat = el.dataset.plat || "";
            el.dataset.remain = "30";
            try {
              const fresh = await api(`/profiles/${encodeURIComponent(pid)}/totp?platform=${encodeURIComponent(plat)}`);
              if (fresh?.code) {
                el.dataset.code = fresh.code;
                rem = Number(fresh.remaining_seconds || 30);
                const codeSpan = el.querySelector(".ecom-totp-val");
                if (codeSpan) codeSpan.textContent = formatTotpSpaced(fresh.code);
              }
            } catch { /* ignore transient error */ }
          }
          el.dataset.remain = String(Math.max(0, rem));
          el.classList.toggle("is-expiring", rem <= 5);
          const secSpan = el.querySelector(".ecom-totp-sec");
          if (secSpan) secSpan.textContent = `${Math.max(0, rem)}s`;
        }
      } finally {
        ecomTotpBusy = false;
      }
    }, 1000);
  }

  function openEcomPreflightReport(report) {
    if (!report) return;
    E.activePreflightPid = report.profile_id || "";
    const meta = SOCIAL_META[report.platform_slug || "amazon"] || SOCIAL_META.amazon;
    const ico = $("epfBrandIco");
    if (ico) {
      ico.style.background = meta.color;
      ico.innerHTML = brandIcon(meta.icon);
    }
    if ($("ecomPreflightTitle")) $("ecomPreflightTitle").textContent = `${report.store_name || report.platform} · 代理 IP 检测报告`;
    if ($("epfSubMeta")) $("epfSubMeta").textContent = `${report.platform} · ${report.region || "US"} 站 · 检测时间 ${String(report.checked_at || "").slice(11, 19) || "刚刚"}`;

    const vBadge = $("epfVerdictBadge");
    if (vBadge) {
      if (report.verdict === "pass") { vBadge.className = "ops-badge ok"; vBadge.textContent = "五项检测全部正常"; }
      else if (report.verdict === "warn") { vBadge.className = "ops-badge warn"; vBadge.textContent = "检测通过（含风险提示）"; }
      else { vBadge.className = "ops-badge danger"; vBadge.textContent = "未绑代理或 IP 异常 · 禁止打开"; }
    }

    if ($("epfExitIp")) $("epfExitIp").textContent = report.exit_ip || "未连通";
    if ($("epfIspType")) {
      $("epfIspType").textContent = report.isp_org ? `${report.ip_type_label} · ${report.isp_org}` : (report.ip_type_label || "未识别");
      $("epfIspType").title = $("epfIspType").textContent;
    }
    if ($("epfGeoLatency")) {
      const geoPart = [report.country, report.timezone].filter(Boolean).join(" · ") || "—";
      const msPart = report.latency_ms != null ? `${report.latency_ms}ms` : "";
      $("epfGeoLatency").textContent = [geoPart, msPart].filter(Boolean).join(" · ");
    }

    const listEl = $("epfChecksList");
    if (listEl) {
      listEl.innerHTML = (report.checks || []).map((c) => {
        const cls = c.status === "pass" ? "ok" : (c.status === "warn" ? "warn" : "danger");
        const txt = c.status === "pass" ? "通过" : (c.status === "warn" ? "提示" : "阻断");
        return `<div class="pf-check-row">
          <div style="min-width:0">
            <div class="pf-check-title">${esc(c.label)}</div>
            <div class="pf-check-sub">${esc(c.detail)}</div>
          </div>
          <span class="ops-badge ${cls}" style="flex:none">${txt}</span>
        </div>`;
      }).join("");
    }

    const openBtn = $("epfOpenStoreBtn");
    if (openBtn) {
      openBtn.disabled = !report.can_open;
      openBtn.textContent = report.can_open ? "安全打开店铺" : "请先修复阻断项";
    }
    openModal("ecomPreflightMask");
  }

  async function launchStoreWithRoleGuard(profileId) {
    const st = (E.dash?.stores || []).find((x) => x.profile_id === profileId);
    if (st && st.account_role === "master") {
      const ok = await askConfirm({
        title: "法人主账号防误触确认",
        text: `店铺「<b>${esc(st.store_name)}</b>」已标记为法人主账号。<br>确认当前独享代理环境无误并继续打开窗口吗？`,
        okText: "确认安全打开",
      });
      if (!ok) return;
    }
    await startProfile(profileId);
    window.loadEcommerceHub();
  }

  function openGatePreviewModal(preferPid = "") {
    const stores = E.dash?.stores || [];
    const sel = $("egpStoreSelect");
    if (sel) {
      sel.innerHTML = stores.length
        ? stores.map((st) => `<option value="${esc(st.profile_id)}">#${profileSeq(st.profile_id)} ${esc(st.store_name)}</option>`).join("")
        : `<option value="">示例：Amazon · US 北美旗舰店</option>`;
      if (preferPid && stores.some((x) => x.profile_id === preferPid)) sel.value = preferPid;
    }
    renderGatePreviewContent();
    openModal("ecomGatePreviewMask");
  }

  function renderGatePreviewContent() {
    const stores = E.dash?.stores || [];
    const pid = $("egpStoreSelect")?.value || "";
    const st = stores.find((x) => x.profile_id === pid) || {
      store_name: "Amazon · US 店",
      platform: "Amazon",
      platform_slug: "amazon",
      region: "US",
      proxy_id: "",
      proxy_exit_ip: "",
      bound_exit_ip: "",
      browser_timezone: "America/New_York",
      seller_bookmarks: [{ title: "Seller Central 卖家后台" }, { title: "Brand Registry 品牌备案" }, { title: "Amazon Ads 广告中心" }, { title: "17TRACK 国际物流查询" }],
    };
    const hasPx = Boolean(st.proxy_id);
    const ipShow = st.proxy_exit_ip || st.bound_exit_ip || (hasPx ? "已绑独立代理" : "尚未绑定代理 IP（已禁止直接打开）");
    const box = $("egpMockBody");
    if (!box) return;
    box.innerHTML = `
      <div class="ecom-gate-mock-top">
        <span>DDShift Browser · 开店前代理 IP 安全起始页</span>
        <span style="opacity:.85">确认 IP 正常再进卖家后台</span>
      </div>
      <div class="ecom-gate-mock-body">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">
          <div style="display:flex;align-items:center;gap:9px">
            ${typeof window.bareBrandMarkHtml === "function" ? window.bareBrandMarkHtml(st.platform_slug || st.platform || "amazon", "vault-brand-ico aiw-bare-mark") : ""}
            <div>
              <div style="font-size:13.5px;font-weight:640;color:#0f172a">${esc(st.store_name)} · 打开前代理 IP 检测</div>
              <div style="font-size:11.5px;color:#64748b">${esc(st.platform)} · ${esc(st.region || "US")} 站 · 检测通过前不会连接卖家后台，防止代理掉线暴露本机 IP</div>
            </div>
          </div>
          <span class="ops-badge ${hasPx ? "ok" : "danger"}">${hasPx ? "✓ 代理 IP 检测正常" : "⛔ 未绑代理 IP · 已禁止跳转"}</span>
        </div>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px">
          <div class="pf-check-row" style="padding:8px 10px"><div><div class="pf-check-title">固定代理 IP 核对</div><div class="pf-check-sub">${esc(ipShow)}</div></div><span class="ops-badge ${hasPx ? "ok" : "danger"}">${hasPx ? "一致" : "未绑"}</span></div>
          <div class="pf-check-row" style="padding:8px 10px"><div><div class="pf-check-title">代理国家与站点对齐</div><div class="pf-check-sub">目标站点 ${esc(st.region || "US")} 站</div></div><span class="ops-badge ${hasPx ? "ok" : "warn"}">${hasPx ? "一致" : "待检"}</span></div>
          <div class="pf-check-row" style="padding:8px 10px"><div><div class="pf-check-title">宽带 / 机房 IP 识别</div><div class="pf-check-sub">自动提示 AWS / Vultr 等机房 IP</div></div><span class="ops-badge ok">实时识别</span></div>
          <div class="pf-check-row" style="padding:8px 10px"><div><div class="pf-check-title">时区 · 语言 · WebRTC</div><div class="pf-check-sub">WebRTC 锁代理 · ${esc(st.browser_timezone || "America/New_York")}</div></div><span class="ops-badge ok">已保护</span></div>
        </div>
        <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;padding-top:4px;border-top:1px solid #e2e8f0">
          <div style="display:flex;gap:5px;flex-wrap:wrap">${(st.seller_bookmarks || []).slice(0, 3).map((b) => `<span class="ops-badge">${esc(b.title)}</span>`).join("")}</div>
          <span class="ops-badge ${hasPx ? "ok" : "danger"}" style="height:26px;padding:0 10px">${hasPx ? `检测正常 · 进入 ${esc(st.platform)} 卖家后台 ↗` : "⛔ 代理异常已拦截，保护店铺安全"}</span>
        </div>
      </div>`;
  }

  function openEcomCredQuickModal(pid, platSlug = "amazon") {
    const st = (E.dash?.stores || []).find((x) => x.profile_id === pid);
    if (!st) return;
    E.editingCredPid = pid;
    E.editingCredPlat = platSlug || st.platform_slug || "amazon";
    const meta = SOCIAL_META[E.editingCredPlat] || SOCIAL_META.amazon;
    if ($("ecCredBrandIco")) {
      $("ecCredBrandIco").style.background = meta.color;
      $("ecCredBrandIco").innerHTML = brandIcon(meta.icon);
    }
    if ($("ecomCredTitle")) $("ecomCredTitle").textContent = `${st.store_name} · 卖家账密与 2FA`;
    if ($("ecCredRole")) $("ecCredRole").value = st.account_role === "master" ? "master" : "sub";
    if ($("ecCredUser")) $("ecCredUser").value = st.cred_username || "";
    if ($("ecCredPass")) {
      $("ecCredPass").value = "";
      $("ecCredPass").placeholder = st.has_password ? "已加密保存卖家密码（留空保持不变）" : "输入卖家后台登录密码";
    }
    if ($("ecCredTotp")) {
      $("ecCredTotp").value = "";
      $("ecCredTotp").placeholder = st.has_totp ? "已绑定 2FA 密钥（留空保持不变，可右侧解绑）" : "粘贴 Base32 密钥或 otpauth:// 链接";
    }
    if ($("ecCredClearTotpBtn")) $("ecCredClearTotpBtn").hidden = !st.has_totp;
    const prevBox = $("ecCredTotpPreviewBox");
    if (prevBox) {
      if (st.has_totp && st.totp_code) {
        prevBox.hidden = false;
        $("ecCredTotpLiveCode").textContent = `${formatTotpSpaced(st.totp_code)} · ${st.totp_remaining || 30}s`;
      } else {
        prevBox.hidden = true;
      }
    }
    openModal("ecomCredMask");
  }

  Object.assign(E, {
    storeHealthBadge,
    profitStageBadge,
    affStageBadge,
    shortTzName,
    stopEcomTotpTicker,
    formatTotpSpaced,
    ensureEcomTotpTicker,
    openEcomPreflightReport,
    launchStoreWithRoleGuard,
    openGatePreviewModal,
    renderGatePreviewContent,
    openEcomCredQuickModal,
  });
})();
