/* Profiles batch maintenance modals: batch proxy, tags, startup URLs, noise tier & cache cleanup. */
let batchProxyState = { ids: [], mode: "one_to_one", selectedPoolIds: [] };

function _countBatchPastedProxyLines(raw) {
  const lines = String(raw || "").split(/\r?\n/).map((s) => s.trim()).filter((s) => s && !s.startsWith("#"));
  let count = 0;
  for (const ln of lines) {
    if (!ln.includes(":") && !ln.includes(" ") && ln.length <= 24) continue;
    count++;
  }
  return count;
}

function _eligibleBatchProxyCounts(ids) {
  const idSet = new Set(ids);
  let running = 0;
  for (const p of (state.profiles || [])) {
    if (idSet.has(p.id) && (p.status === "running" || p.status === "starting")) running++;
  }
  return { total: ids.length, running, eligible: Math.max(0, ids.length - running) };
}

function renderBatchProxyPoolList() {
  const box = $("bpPoolList");
  if (!box) return;
  const proxies = state.proxies || [];
  if (!proxies.length) {
    box.innerHTML = '<div class="muted" style="padding:10px;text-align:center">代理库暂无已保存代理，请切换到「粘贴多行新代理」直接粘贴。</div>';
    return;
  }
  const picked = new Set(batchProxyState.selectedPoolIds);
  box.innerHTML = proxies.map((px) => {
    const idx = batchProxyState.selectedPoolIds.indexOf(px.id);
    const orderBadge = idx >= 0 ? `<span class="tag" style="background:var(--accent-soft);color:var(--accent-strong);font-weight:600">#${idx + 1}</span>` : "";
    const geo = px.exit_ip ? `${px.exit_ip}${px.country ? " · " + countryNameZh(px.country) : ""}` : `${px.host}:${px.port}`;
    return `<label style="display:flex;align-items:center;justify-content:space-between;gap:8px;padding:5px 6px;border-radius:6px;cursor:pointer;font-size:12.5px">
      <span style="display:inline-flex;align-items:center;gap:7px;min-width:0">
        <input type="checkbox" data-bp-pool-id="${esc(px.id)}" ${picked.has(px.id) ? "checked" : ""}>
        ${orderBadge}
        <strong class="ellipsis">${esc(px.name || `${px.host}:${px.port}`)}</strong>
      </span>
      <span class="muted mono" style="font-size:11.5px;white-space:nowrap">${esc((px.protocol || "http").toUpperCase())} · ${esc(geo)}</span>
    </label>`;
  }).join("");
}

function syncBatchProxyModalUi() {
  const mode = batchProxyState.mode;
  for (const btn of ($("bpModeBar")?.querySelectorAll("[data-bp-mode]") || [])) {
    const active = btn.dataset.bpMode === mode;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", active ? "true" : "false");
  }
  if ($("bpOneToOnePane")) $("bpOneToOnePane").hidden = mode !== "one_to_one";
  if ($("bpSharedPane")) $("bpSharedPane").hidden = mode !== "shared";
  if ($("bpDirectPane")) $("bpDirectPane").hidden = mode !== "direct";

  const isPaste = $("bpSourcePaste")?.checked !== false;
  if ($("bpPasteBox")) $("bpPasteBox").hidden = !isPaste;
  if ($("bpProtoWrap")) $("bpProtoWrap").hidden = !isPaste;
  if ($("bpPoolBox")) $("bpPoolBox").hidden = isPaste;

  const { total, running, eligible } = _eligibleBatchProxyCounts(batchProxyState.ids);
  if ($("bpTargetSummary")) {
    $("bpTargetSummary").textContent = running > 0
      ? `已选 ${total} 个环境（其中 ${running} 个正在运行将自动跳过，实际待更新 ${eligible} 个）`
      : `已选 ${total} 个环境（全部处于关闭状态，可安全更新代理）`;
  }

  const hint = $("bpMatchHint");
  if (hint && mode === "one_to_one") {
    const supplied = isPaste ? _countBatchPastedProxyLines($("bpPasteLines")?.value || "") : batchProxyState.selectedPoolIds.length;
    hint.hidden = false;
    if (eligible === 0) {
      hint.className = "proxy-check-pill err";
      hint.textContent = "所选环境均在运行中，请先关闭窗口后再更换代理。";
    } else if (supplied === 0) {
      hint.className = "proxy-check-pill";
      hint.textContent = isPaste
        ? `待配对 ${eligible} 个窗口：请在上方粘贴代理（每行 1 条，严格一对一分配，绝不重复混用 IP）。`
        : `待配对 ${eligible} 个窗口：请从上方勾选要分配的代理。`;
    } else if (supplied < eligible) {
      hint.className = "proxy-check-pill";
      hint.textContent = `⚠ 防关联保护：当前待更新 ${eligible} 个窗口，提供了 ${supplied} 条代理 —— 将只为前 ${supplied} 个窗口一对一更换，后 ${eligible - supplied} 个保持原样（绝不重复共用同一 IP）。`;
    } else if (supplied === eligible) {
      hint.className = "proxy-check-pill ok";
      hint.textContent = `✓ 数量刚好匹配：${supplied} 条代理将与 ${eligible} 个窗口按顺序一对一独立绑定。`;
    } else {
      hint.className = "proxy-check-pill ok";
      hint.textContent = `✓ 已提供 ${supplied} 条代理：前 ${eligible} 条将与所选窗口一对一绑定${isPaste ? `（其余 ${supplied - eligible} 条也会同步存入代理库备用）` : ""}。`;
    }
  }
}

function openBatchProxyModal(ids) {
  batchProxyState = { ids: [...ids], mode: "one_to_one", selectedPoolIds: [] };
  if ($("bpSourcePaste")) $("bpSourcePaste").checked = true;
  if ($("bpPasteLines")) $("bpPasteLines").value = "";
  if ($("bpSharedPaste")) $("bpSharedPaste").value = "";
  if ($("bpSharedSelect")) {
    const opts = (state.proxies || []).map((px) => {
      const geo = px.exit_ip ? ` · ${px.exit_ip}` : ` · ${px.host}:${px.port}`;
      return `<option value="${esc(px.id)}">${esc(px.name || px.host)}${esc(geo)}</option>`;
    });
    $("bpSharedSelect").innerHTML = opts.length
      ? opts.join("")
      : '<option value="">代理库暂无记录（请在下方直接粘贴）</option>';
  }
  renderBatchProxyPoolList();
  syncBatchProxyModalUi();
  openModal("batchProxyMask", $("bpPasteLines"));
}

$("bpModeBar")?.addEventListener("click", (e) => {
  const btn = e.target.closest("[data-bp-mode]");
  if (!btn) return;
  batchProxyState.mode = btn.dataset.bpMode;
  syncBatchProxyModalUi();
});
$("bpSourcePaste")?.addEventListener("change", syncBatchProxyModalUi);
$("bpSourcePool")?.addEventListener("change", () => {
  renderBatchProxyPoolList();
  syncBatchProxyModalUi();
});
$("bpPasteLines")?.addEventListener("input", syncBatchProxyModalUi);
$("bpPoolList")?.addEventListener("change", (e) => {
  const cb = e.target.closest("[data-bp-pool-id]");
  if (!cb) return;
  const pid = cb.dataset.bpPoolId;
  if (cb.checked) {
    if (!batchProxyState.selectedPoolIds.includes(pid)) batchProxyState.selectedPoolIds.push(pid);
  } else {
    batchProxyState.selectedPoolIds = batchProxyState.selectedPoolIds.filter((x) => x !== pid);
  }
  renderBatchProxyPoolList();
  syncBatchProxyModalUi();
});
$("bpPoolPickAvail")?.addEventListener("click", () => {
  const avail = (state.proxies || []).filter((p) => p.status !== "failed").map((p) => p.id);
  batchProxyState.selectedPoolIds = avail.length ? avail : (state.proxies || []).map((p) => p.id);
  renderBatchProxyPoolList();
  syncBatchProxyModalUi();
});
$("bpPoolClear")?.addEventListener("click", () => {
  batchProxyState.selectedPoolIds = [];
  renderBatchProxyPoolList();
  syncBatchProxyModalUi();
});
$("bpConfirmBtn")?.addEventListener("click", async (e) => {
  const btn = e.currentTarget;
  const { ids, mode, selectedPoolIds } = batchProxyState;
  const payload = {
    profile_ids: ids,
    mode,
    default_protocol: $("bpDefaultProto")?.value || "http",
  };
  if (mode === "one_to_one") {
    const isPaste = $("bpSourcePaste")?.checked !== false;
    if (isPaste) {
      const text = ($("bpPasteLines")?.value || "").trim();
      if (!text) return toast("请先粘贴至少一条代理", true);
      payload.proxy_text = text;
    } else {
      if (!selectedPoolIds.length) return toast("请从代理库勾选至少一条代理", true);
      payload.proxy_ids = selectedPoolIds;
    }
  } else if (mode === "shared") {
    const pasted = ($("bpSharedPaste")?.value || "").trim();
    const picked = $("bpSharedSelect")?.value || "";
    if (pasted) payload.proxy_text = pasted;
    else if (picked) payload.proxy_id = picked;
    else return toast("请选择或粘贴要共用的代理", true);
  }
  btn.disabled = true;
  try {
    const res = await api("/profiles/batch-proxy", { method: "POST", body: JSON.stringify(payload) });
    closeModal("batchProxyMask");
    await refreshProxies();
    await refresh({ silent: true });
    const parts = [
      mode === "direct" ? `已解绑 ${res.updated} 个环境代理` : `已更新 ${res.updated} 个环境代理`,
    ];
    if (res.skipped_running) parts.push(`跳过 ${res.skipped_running} 个运行中窗口`);
    if (res.skipped_unassigned) parts.push(`后 ${res.skipped_unassigned} 个因代理数量不足保持不变`);
    if (res.updated > 0 && !res.skipped_running && !res.skipped_unassigned) state.selected.clear();
    renderList();
    toast(parts.join("，"), res.updated === 0);
  } catch (err) {
    toast(err.message, true);
  } finally {
    btn.disabled = false;
  }
});

let batchTagsState = { ids: [], mode: "append" };

function syncBatchTagsModalUi() {
  for (const btn of ($("btModeBar")?.querySelectorAll("[data-bt-mode]") || [])) {
    const active = btn.dataset.btMode === batchTagsState.mode;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", active ? "true" : "false");
  }
  if ($("btInputWrap")) $("btInputWrap").hidden = batchTagsState.mode === "clear";
}

function openBatchTagsModal(ids) {
  batchTagsState = { ids: [...ids], mode: "append" };
  if ($("btTargetSummary")) $("btTargetSummary").textContent = `对已选的 ${ids.length} 个浏览器环境批量更新标签`;
  if ($("btTagsInput")) $("btTagsInput").value = "";
  const allTags = [...new Set((state.profiles || []).flatMap((p) => p.tags || []).filter(Boolean))].slice(0, 20);
  if ($("btExistingPool")) {
    $("btExistingPool").innerHTML = allTags.length
      ? allTags.map((t) => `<button type="button" class="btn small ghost" data-bt-chip="${esc(t)}" style="height:24px;padding:0 8px;font-size:11.5px">+ ${esc(t)}</button>`).join("")
      : "";
  }
  syncBatchTagsModalUi();
  openModal("batchTagsMask", $("btTagsInput"));
}

$("btModeBar")?.addEventListener("click", (e) => {
  const btn = e.target.closest("[data-bt-mode]");
  if (!btn) return;
  batchTagsState.mode = btn.dataset.btMode;
  syncBatchTagsModalUi();
});
$("btExistingPool")?.addEventListener("click", (e) => {
  const chip = e.target.closest("[data-bt-chip]");
  if (!chip || !$("btTagsInput")) return;
  const tag = chip.dataset.btChip;
  const cur = $("btTagsInput").value.split(/[,，]/).map((s) => s.trim()).filter(Boolean);
  if (!cur.includes(tag)) cur.push(tag);
  $("btTagsInput").value = cur.join(", ");
});
$("btConfirmBtn")?.addEventListener("click", async (e) => {
  const btn = e.currentTarget;
  const { ids, mode } = batchTagsState;
  const tags = mode === "clear"
    ? []
    : ($("btTagsInput")?.value || "").split(/[,，]/).map((s) => s.trim()).filter(Boolean);
  if (mode !== "clear" && !tags.length) return toast("请输入至少一个标签（如果要清空请切换到「清空全部标签」）", true);
  btn.disabled = true;
  try {
    const res = await postProfilesBatch("tag", ids, { tags, tag_mode: mode });
    closeModal("batchTagsMask");
    state.selected.clear();
    await refresh({ silent: true });
    renderList();
    toast(mode === "clear" ? `已清空 ${res.ok} 个环境的标签` : `已更新 ${res.ok} 个环境的标签`);
  } catch (err) {
    toast(err.message, true);
  } finally {
    btn.disabled = false;
  }
});

let batchStartupIds = [];

function syncBatchStartupUi() {
  const isCustom = ($("bsPageMode")?.value || "custom") === "custom";
  if ($("bsUrlsWrap")) $("bsUrlsWrap").hidden = !isCustom;
}

function openBatchStartupModal(ids) {
  batchStartupIds = [...ids];
  if ($("bsTargetSummary")) $("bsTargetSummary").textContent = `统一设置已选 ${ids.length} 个环境下次打开时的启动页面`;
  if ($("bsPageMode")) $("bsPageMode").value = "custom";
  if ($("bsUrlsInput")) $("bsUrlsInput").value = "";
  syncBatchStartupUi();
  openModal("batchStartupMask", $("bsUrlsInput"));
}

$("bsPageMode")?.addEventListener("change", syncBatchStartupUi);
$("bsConfirmBtn")?.addEventListener("click", async (e) => {
  const btn = e.currentTarget;
  const startup_page = $("bsPageMode")?.value || "custom";
  const startup_urls = startup_page === "custom"
    ? ($("bsUrlsInput")?.value || "").split(/\r?\n/).map((s) => s.trim()).filter(Boolean)
    : [];
  if (startup_page === "custom" && !startup_urls.length) {
    $("bsUrlsInput")?.focus();
    return toast("请填写至少一个以 http:// 或 https:// 开头的启动网址", true);
  }
  btn.disabled = true;
  try {
    const res = await postProfilesBatch("startup", batchStartupIds, { startup_page, startup_urls });
    closeModal("batchStartupMask");
    state.selected.clear();
    await refresh({ silent: true });
    renderList();
    toast(`已更新 ${res.ok} 个环境的启动页面`);
  } catch (err) {
    toast(err.message, true);
  } finally {
    btn.disabled = false;
  }
});

let batchNoiseState = { ids: [], scope: "selected", tier: "stealth" };

function syncBatchNoiseModalUi() {
  const selLen = batchNoiseState.ids.length;
  const totalLen = Math.max(selLen, Number(state.total || 0), (state.profiles || []).length);
  for (const btn of ($("bnScopeBar")?.querySelectorAll("[data-bn-scope]") || [])) {
    const active = btn.dataset.bnScope === batchNoiseState.scope;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", active ? "true" : "false");
  }
  for (const btn of ($("bnTierBar")?.querySelectorAll("[data-bn-tier]") || [])) {
    const active = btn.dataset.bnTier === batchNoiseState.tier;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", active ? "true" : "false");
  }
  if ($("bnTargetSummary")) {
    const targetCount = batchNoiseState.scope === "all" ? totalLen : selLen;
    const tierLabel = batchNoiseState.tier === "stealth" ? "高敏风控（无噪声）" : "多号强隔离（开噪声）";
    $("bnTargetSummary").textContent =
      `将${batchNoiseState.scope === "all" ? `全部存量环境（约 ${targetCount} 个）` : `已勾选的 ${selLen} 个环境`}统一设为「${tierLabel}」，Cookie 与登录态完全保留。`;
  }
}

function openBatchNoiseModal(ids) {
  batchNoiseState = { ids: [...ids], scope: "selected", tier: "stealth" };
  if ($("bnSyncDefault")) $("bnSyncDefault").checked = true;
  syncBatchNoiseModalUi();
  openModal("batchNoiseMask", $("bnConfirmBtn"));
}

$("bnScopeBar")?.querySelectorAll("[data-bn-scope]").forEach((btn) => {
  btn.addEventListener("click", () => {
    batchNoiseState.scope = btn.dataset.bnScope === "all" ? "all" : "selected";
    syncBatchNoiseModalUi();
  });
});

$("bnTierBar")?.querySelectorAll("[data-bn-tier]").forEach((btn) => {
  btn.addEventListener("click", () => {
    batchNoiseState.tier = btn.dataset.bnTier === "isolation" ? "isolation" : "stealth";
    syncBatchNoiseModalUi();
  });
});

$("bnConfirmBtn")?.addEventListener("click", async (e) => {
  const btn = e.currentTarget;
  const applyAll = batchNoiseState.scope === "all";
  const noiseMode = batchNoiseState.tier;
  const enableNoise = noiseMode === "isolation";
  btn.disabled = true;
  try {
    const res = applyAll
      ? await api("/profiles/batch", {
          method: "POST",
          body: JSON.stringify({ action: "noise", ids: ["*"], apply_all: true, noise_mode: noiseMode }),
        })
      : await postProfilesBatch("noise", batchNoiseState.ids, { noise_mode: noiseMode });
    if ($("bnSyncDefault")?.checked) {
      const curDefs = (settingsCache && settingsCache.profile_defaults) || {};
      const updatedSettings = await api("/settings", {
        method: "PUT",
        body: JSON.stringify({
          profile_defaults: {
            ...curDefs,
            chromium_canvas_noise: enableNoise,
            chromium_audio_noise: enableNoise,
          },
        }),
      });
      settingsCache = updatedSettings;
      if (typeof hydrateProfileDefaultsForm === "function") {
        hydrateProfileDefaultsForm(updatedSettings.profile_defaults || {}, state.engine);
      }
    }
    closeModal("batchNoiseMask");
    state.selected.clear();
    await refresh({ silent: true });
    renderList();
    const tierName = enableNoise ? "多号强隔离（开噪声）" : "高敏风控（无噪声）";
    const runSuffix = Number(res?.running_affected || 0) > 0
      ? `（其中 ${res.running_affected} 个运行中窗口将在下次重启后生效）`
      : "";
    toast(`已将 ${res?.ok || 0} 个环境切换为「${tierName}」${runSuffix}`);
  } catch (err) {
    toast(err.message, true);
  } finally {
    btn.disabled = false;
  }
});

async function runBatchClearCache(ids) {
  const { running } = _eligibleBatchProxyCounts(ids);
  const runNote = running > 0 ? `<br><span class="muted">（当前有 ${running} 个环境正在运行，将自动跳过）</span>` : "";
  const ok = await askConfirm({
    title: "批量清理网页缓存（保留登录态）",
    text: `确定清理所选 <b>${ids.length}</b> 个环境的网页图片/视频与渲染临时缓存？<br><b>Cookie（网站登录状态）、LocalStorage、保存的密码、书签与已安装扩展将 100% 保留。</b>${runNote}`,
    okText: "立即清理",
  });
  if (!ok) return;
  try {
    const res = await api("/profiles/clear-cache", {
      method: "POST",
      body: JSON.stringify({ profile_ids: ids }),
    });
    const mb = Number(res?.freed_mb || 0);
    const sizeText = mb >= 1024 ? `${(mb / 1024).toFixed(2)} GB` : `${mb.toFixed(1)} MB`;
    let msg = `已清理 ${res?.cleaned_profiles || 0} 个环境缓存，释放 ${sizeText}`;
    if (res?.skipped_running) msg += `（跳过 ${res.skipped_running} 个运行中窗口）`;
    if ((res?.cleaned_profiles || 0) > 0 && !res?.skipped_running) {
      state.selected.clear();
      renderList();
    }
    toast(msg, (res?.cleaned_profiles || 0) === 0 && Boolean(res?.skipped_running));
  } catch (err) {
    toast(err.message, true);
  }
}
