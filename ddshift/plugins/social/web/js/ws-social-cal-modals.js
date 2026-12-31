/* ============================================================================
 * 社媒运营工作台插件 — 发帖排期、素材批量拖入、日明细与通知配置弹窗
 * ============================================================================ */
(function initSocialCalendarModals() {
  const S = window.__ddshiftSocial;

  function renderCalModalMediaList() {
    const box = $("calMediaList");
    if (!box) return;
    box.innerHTML = S.calModalMedia.map((m, idx) => {
      const thumb = m.kind === "video"
        ? `<video class="cal-media-thumb" src="${esc(S.mediaPreviewUrl(m.url))}" muted preload="metadata"></video>`
        : `<img class="cal-media-thumb" src="${esc(S.mediaPreviewUrl(m.url))}" alt="" loading="lazy">`;
      const sub = [m.kind === "video" ? "视频" : "图片", S.fmtMediaSize(m.size_bytes)].filter(Boolean).join(" · ");
      return `<div class="cal-media-card">
        ${thumb}
        <div class="cal-media-meta">
          <span class="cal-media-name" title="${esc(m.filename || "")}">${esc(m.filename || "素材")}</span>
          <span class="cal-media-sub">${esc(sub)}</span>
        </div>
        <button type="button" class="cal-media-rm" data-cal-med-rm="${idx}" aria-label="移除素材" title="移除素材">${icon("x")}</button>
      </div>`;
    }).join("");
  }

  async function ingestFilesIntoCalModal(fileList) {
    const files = [...(fileList || [])];
    if (!files.length) return;
    const textFiles = files.filter((f) => /\.(txt|md)$/i.test(f.name));
    const mediaFiles = files.filter((f) => !/\.(txt|md)$/i.test(f.name));
    for (const tf of textFiles) {
      const txt = (await tf.text()).trim();
      if (txt) {
        $("calTaskContent").value = $("calTaskContent").value.trim()
          ? `${$("calTaskContent").value.trim()}\n\n${txt}`
          : txt;
        if (!$("calTaskTitle").value.trim()) {
          $("calTaskTitle").value = tf.name.replace(/\.[^.]+$/, "").slice(0, 80);
        }
      }
    }
    for (const mf of mediaFiles) {
      try {
        const uploaded = await S.uploadSocialMediaFile(mf);
        S.calModalMedia.push(uploaded);
        if (!$("calTaskTitle").value.trim()) {
          $("calTaskTitle").value = mf.name.replace(/\.[^.]+$/, "").slice(0, 80);
        }
      } catch (err) {
        toast(err.message, true);
      }
    }
    renderCalModalMediaList();
  }

  function updateCalPlatformTierHint() {
    const el = $("calPlatformTierHint");
    const plat = $("calTaskPlatform")?.value || "";
    if (!el) return;
    const msg = S.DRAFT_HINT_PLATFORMS[plat] || "";
    el.hidden = !msg;
    el.textContent = msg;
  }

  function updateCalFanoutCount() {
    const lbl = $("calFanoutCount");
    const box = $("calFanoutProfiles");
    if (!lbl || !box) return;
    const checked = box.querySelectorAll("input[type='checkbox']:checked").length;
    lbl.textContent = checked ? `已额外勾选 ${checked} 个窗口` : "未追加其他窗口";
  }

  function renderCalFanoutProfiles(keepChecked = null) {
    const box = $("calFanoutProfiles");
    if (!box) return;
    const checkedSet = keepChecked || new Set(
      [...box.querySelectorAll("input[type='checkbox']:checked")].map((i) => i.value)
    );
    const primaryId = $("calTaskProfile")?.value || "";
    const others = (state.profiles || []).filter((p) => p.id !== primaryId);
    if (!others.length) {
      box.innerHTML = '<div class="muted" style="font-size:11.5px;grid-column:1/-1">暂无其他可选窗口</div>';
      updateCalFanoutCount();
      return;
    }
    box.innerHTML = others.map((p) => {
      const seq = typeof profileSeq === "function" ? profileSeq(p.id) : "";
      const plat = p.social_platform ? ` · ${p.social_platform.split(",")[0].trim()}` : "";
      const checked = checkedSet.has(p.id) ? "checked" : "";
      return `<label class="cal-fanout-chip" title="${esc(`${seq ? "#" + seq + " " : ""}${p.name}${plat}`)}">
        <input type="checkbox" value="${esc(p.id)}" ${checked}>
        <span>${esc(`${seq ? "#" + seq + " " : ""}${p.name}${plat}`)}</span>
      </label>`;
    }).join("");
    updateCalFanoutCount();
  }

  function openCalendarTaskModal(prefill = {}) {
    if (prefill.review_required) return S.setCalendarView("issues");
    if (prefill.status === "running") return toast("排期正在执行中");
    $("calTaskId").dataset.version = String(prefill.version || "");
    $("calTaskProfile").innerHTML = profileOptionsHtml("不指定（仅日历备忘）");
    $("calTaskId").value = prefill.id || "";
    $("calTaskModalTitle").textContent = prefill.id ? "编辑定时发帖" : "新建定时发帖";
    $("calTaskType").value = "post";
    $("calTaskProfile").value = prefill.profile_id || (state.profiles[0]?.id || "");
    const selProf = state.profiles.find((p) => p.id === $("calTaskProfile").value);
    const rawPlat = prefill.platform || (selProf?.social_platform ? selProf.social_platform.split(",")[0].trim() : "TikTok");
    if ($("calTaskPlatform")) {
      const matchedOpt = [...$("calTaskPlatform").options].find((o) => o.value.toLowerCase() === String(rawPlat).toLowerCase());
      $("calTaskPlatform").value = matchedOpt ? matchedOpt.value : "TikTok";
    }
    updateCalPlatformTierHint();
    if ($("calFanoutWrap")) {
      $("calFanoutWrap").hidden = Boolean(prefill.id);
      if ($("calFanoutDetails")) $("calFanoutDetails").open = false;
      renderCalFanoutProfiles(new Set());
    }

    const defaultDt = prefill.scheduled_at
      ? prefill.scheduled_at.slice(0, 16)
      : `${S.calMonthStr()}-${String(new Date().getDate()).padStart(2, "0")}T20:00`;
    $("calTaskScheduledAt").value = defaultDt;
    $("calTaskTitle").value = prefill.title || "";
    $("calTaskJitter").value = prefill.jitter_minutes ?? 12;
    $("calTaskSliceMin").value = prefill.slice_duration_min ?? 8;
    $("calTaskContent").value = prefill.content_body || "";
    $("calTaskUrl").value = prefill.target_url || "";
    $("calTaskSwapAfter").checked = prefill.swap_out_after !== false;
    if ($("calTaskPublishMode")) $("calTaskPublishMode").value = prefill.publish_mode === "draft" ? "draft" : "auto";
    S.calModalMedia = Array.isArray(prefill.media_items) && prefill.media_items.length
      ? prefill.media_items.map((x) => ({ ...x }))
      : (prefill.media_urls || []).map((u) => ({
          url: u,
          filename: String(u).split("/").pop(),
          kind: /\.(mp4|mov|webm|m4v)(\?|$)/i.test(u) ? "video" : "image",
        }));
    renderCalModalMediaList();
    if ($("calMediaFileInput")) $("calMediaFileInput").value = "";
    const execBanner = $("calTaskExecBanner");
    if (execBanner) {
      if (prefill.id && (prefill.result_summary || prefill.status === "failed" || prefill.status === "pending_approval")) {
        const [bLbl, bCls] = S.taskBadgeMeta(prefill);
        const needFocus = prefill.profile_id && (prefill.status === "pending_approval" || prefill.status === "failed");
        execBanner.hidden = false;
        execBanner.innerHTML = `
          <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
            <div style="display:flex;align-items:center;gap:7px;min-width:0">
              <span class="ops-badge ${bCls}">${esc(bLbl)}</span>
              <span style="font-size:12px;color:var(--text)">${esc(prefill.result_summary || "等待人工检查窗口状态")}</span>
            </div>
            <div style="display:inline-flex;gap:6px;flex-wrap:wrap">
              ${needFocus ? `<button class="btn small primary" type="button" data-modal-focus="${esc(prefill.id)}">置顶窗口去验证</button>` : ""}
              ${prefill.evidence_url ? `<button class="btn small" type="button" data-modal-shot="${esc(prefill.id)}">现场截图</button>` : ""}
              ${prefill.profile_id ? `<button class="btn small" type="button" data-modal-manage="${esc(prefill.id)}">去删帖/管理</button>` : ""}
            </div>
          </div>`;
      } else {
        execBanner.hidden = true;
        execBanner.replaceChildren();
      }
    }
    openModal("calendarTaskMask");
  }

  async function openNotifySettingsModal() {
    try {
      const cfg = await api("/settings");
      if ($("calNotifyDesktop")) $("calNotifyDesktop").checked = cfg.social_notify_desktop !== false;
      if ($("calNotifySuccess")) $("calNotifySuccess").checked = Boolean(cfg.social_notify_on_success);
      if ($("calNotifyWebhook")) $("calNotifyWebhook").value = cfg.social_notify_webhook_url || "";
      if ($("calNotifyMissedGrace")) $("calNotifyMissedGrace").value = String(cfg.social_missed_grace_minutes ?? 60);
      openModal("calNotifyMask");
    } catch (err) {
      toast(err.message, true);
    }
  }

  function openCalDayDetailModal(isoDay) {
    S.calDayDetailIso = isoDay;
    const list = $("calDayDetailList");
    if (!list) return;
    const dayItems = S.calTasks.filter((t) => {
      if (String(t.scheduled_at || "").slice(0, 10) !== isoDay) return false;
      if (S.calPlatformFilter !== "all" && String(t.platform || "").toLowerCase() !== S.calPlatformFilter.toLowerCase()) return false;
      if (S.calProfileFilter !== "all" && String(t.profile_id || "") !== S.calProfileFilter) return false;
      if (S.calFilter !== "all" && S.classifyTaskBucket(t) !== S.calFilter) return false;
      return true;
    });
    if ($("calDayDetailTitle")) {
      $("calDayDetailTitle").textContent = `${isoDay} 排期明细（共 ${dayItems.length} 条）`;
    }
    list.innerHTML = dayItems.length
      ? dayItems.map((t) => {
          const hm = String(t.scheduled_at || "").slice(11, 16) || "00:00";
          const [bLbl, bCls] = S.taskBadgeMeta(t);
          const profLabel = t.profile_name ? `#${profileSeq(t.profile_id)} ${t.profile_name}` : "未绑定窗口";
          return `<div class="cal-issue-row" style="padding:10px 4px">
            <div class="cal-issue-main">
              <div class="cal-issue-title">
                <span class="cal-item-time" style="font-size:11.5px">${esc(hm)}</span>
                <span class="ops-badge ${bCls}">${esc(bLbl)}</span>
                <span>${esc(t.platform)} · ${esc(t.title)}</span>
              </div>
              <div class="cal-issue-meta">${esc(profLabel)}${t.result_summary ? ` · ${esc(t.result_summary)}` : ""}</div>
            </div>
            <div class="cal-issue-actions">
              ${S.taskControls(t, "day")}
            </div>
          </div>`;
        }).join("")
      : '<div class="muted" style="padding:18px;text-align:center">当日暂无排期</div>';
    openModal("calDayDetailMask");
  }

  function renderCbmQueue() {
    const list = $("cbmQueueList");
    if (!list) return;
    if ($("cbmCountLabel")) {
      $("cbmCountLabel").textContent = S.cbmQueueItems.length
        ? `共 ${S.cbmQueueItems.length} 条待排期素材`
        : "尚未拖入素材";
    }
    list.innerHTML = S.cbmQueueItems.map((it, idx) => {
      const m0 = it.media[0];
      const thumb = m0
        ? (m0.kind === "video"
            ? `<video class="cbm-row-thumb" src="${esc(S.mediaPreviewUrl(m0.url))}" muted preload="metadata"></video>`
            : `<img class="cbm-row-thumb" src="${esc(S.mediaPreviewUrl(m0.url))}" alt="" loading="lazy">`)
        : `<div class="cbm-row-thumb" style="display:grid;place-items:center;color:#94a3b8;font-size:11px">纯文本</div>`;
      return `<div class="cbm-row" data-cbm-idx="${idx}">
        ${thumb}
        <div style="display:flex;flex-direction:column;gap:5px;min-width:0">
          <input class="input" data-cbm-title="${idx}" value="${esc(it.title)}" placeholder="排期标题" style="height:28px;font-size:12px">
          <textarea class="input" data-cbm-body="${idx}" rows="2" placeholder="发布正文与 #标签（可选）" style="font-size:12px">${esc(it.content_body)}</textarea>
        </div>
        <button type="button" class="cal-media-rm" data-cbm-rm="${idx}" aria-label="移除">${icon("x")}</button>
      </div>`;
    }).join("");
  }

  async function ingestFilesIntoBatchModal(fileList) {
    const files = [...(fileList || [])];
    if (!files.length) return;
    const textByStem = new Map();
    const mediaFiles = [];
    for (const f of files) {
      const stem = f.name.replace(/\.[^.]+$/, "").toLowerCase();
      if (/\.(txt|md)$/i.test(f.name)) {
        textByStem.set(stem, (await f.text()).trim());
      } else {
        mediaFiles.push({ file: f, stem, rawStem: f.name.replace(/\.[^.]+$/, "") });
      }
    }
    const usedStems = new Set();
    for (const mf of mediaFiles) {
      try {
        const uploaded = await S.uploadSocialMediaFile(mf.file);
        const pairedTxt = textByStem.get(mf.stem) || "";
        if (pairedTxt) usedStems.add(mf.stem);
        S.cbmQueueItems.push({
          title: mf.rawStem.slice(0, 80) || "社媒素材发布",
          content_body: pairedTxt,
          media: [uploaded],
        });
      } catch (err) {
        toast(err.message, true);
      }
    }
    for (const [stem, txt] of textByStem.entries()) {
      if (!usedStems.has(stem) && txt) {
        S.cbmQueueItems.push({ title: stem.slice(0, 80), content_body: txt, media: [] });
      }
    }
    renderCbmQueue();
  }

  $("calTaskProfile")?.addEventListener("change", () => {
    const selProf = state.profiles.find((p) => p.id === $("calTaskProfile").value);
    if (selProf?.social_platform) {
      const p0 = selProf.social_platform.split(",")[0].trim().toLowerCase();
      const matched = [...$("calTaskPlatform").options].find((o) => o.value.toLowerCase() === p0);
      if (matched) $("calTaskPlatform").value = matched.value;
    }
    updateCalPlatformTierHint();
    if (!$("calTaskId")?.value) renderCalFanoutProfiles();
  });
  $("calTaskPlatform")?.addEventListener("change", updateCalPlatformTierHint);
  $("calFanoutProfiles")?.addEventListener("change", updateCalFanoutCount);

  $("calTaskExecBanner")?.addEventListener("click", async (e) => {
    const fBtn = e.target.closest("[data-modal-focus]");
    if (fBtn) {
      closeModal("calendarTaskMask");
      await S.focusTaskWindowById(fBtn.dataset.modalFocus);
      return;
    }
    const sBtn = e.target.closest("[data-modal-shot]");
    if (sBtn) {
      const item = [...S.calTasks, ...S.calAttentionTasks].find((x) => x.id === sBtn.dataset.modalShot);
      closeModal("calendarTaskMask");
      S.showEvidenceModalForTask(item);
      return;
    }
    const mBtn = e.target.closest("[data-modal-manage]");
    if (mBtn) {
      closeModal("calendarTaskMask");
      await S.openTaskManagePage(mBtn.dataset.modalManage);
    }
  });

  $("calTestNotifyBtn")?.addEventListener("click", async () => {
    const btn = $("calTestNotifyBtn");
    btn.disabled = true;
    try {
      const webhookUrl = ($("calNotifyWebhook")?.value || "").trim();
      const desktopOn = Boolean($("calNotifyDesktop")?.checked);
      const res = await api("/social-ops/notifications/test", {
        method: "POST",
        body: JSON.stringify({ desktop: desktopOn, webhook_url: webhookUrl }),
      });
      if (webhookUrl && !res.webhook_sent) {
        toast(`Webhook 发送失败：${res.webhook_detail || "请检查地址"}`, true);
      } else if (res.desktop_sent || res.webhook_sent) {
        const channels = [
          res.desktop_sent ? "系统桌面通知" : "",
          res.webhook_sent ? `Webhook (${res.webhook_detail})` : "",
        ].filter(Boolean).join(" + ");
        toast(`测试通知已送达：${channels}`);
      } else {
        toast("请至少勾选系统桌面通知或填写有效的 Webhook 地址", true);
      }
    } catch (err) {
      toast(err.message, true);
    } finally {
      btn.disabled = false;
    }
  });

  $("calNotifyForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/settings", {
        method: "PUT",
        body: JSON.stringify({
          social_notify_desktop: Boolean($("calNotifyDesktop")?.checked),
          social_notify_on_success: Boolean($("calNotifySuccess")?.checked),
          social_notify_webhook_url: ($("calNotifyWebhook")?.value || "").trim(),
          social_missed_grace_minutes: Number($("calNotifyMissedGrace")?.value ?? 60),
        }),
      });
      closeModal("calNotifyMask");
      toast("通知与异常兜底设置已保存");
      window.loadSocialCalendar();
    } catch (err) {
      toast(err.message, true);
    }
  });

  $("calEvidenceOpenManageBtn")?.addEventListener("click", () => {
    const tid = S.calActiveEvidenceTaskId;
    closeModal("calEvidenceMask");
    S.openTaskManagePage(tid);
  });

  $("calMediaDropzone")?.addEventListener("click", () => $("calMediaFileInput")?.click());
  $("calMediaDropzone")?.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      $("calMediaFileInput")?.click();
    }
  });
  $("calMediaFileInput")?.addEventListener("change", (e) => {
    if (e.target.files?.length) ingestFilesIntoCalModal(e.target.files);
    e.target.value = "";
  });
  S.bindDropSurface($("calMediaDropzone"), (files) => ingestFilesIntoCalModal(files));
  $("calMediaList")?.addEventListener("click", (e) => {
    const rm = e.target.closest("[data-cal-med-rm]");
    if (!rm) return;
    S.calModalMedia.splice(Number(rm.dataset.calMedRm), 1);
    renderCalModalMediaList();
  });

  $("calDayDetailAddBtn")?.addEventListener("click", () => {
    const d = S.calDayDetailIso || new Date().toLocaleDateString("sv-SE");
    closeModal("calDayDetailMask");
    openCalendarTaskModal({ scheduled_at: `${d}T20:00` });
  });
  $("calDayDetailList")?.addEventListener("click", async (e) => {
    const review = e.target.closest("[data-cal-review]");
    if (review) return S.reviewPost(review);
    const ed = e.target.closest("[data-day-edit]");
    if (ed) {
      const item = S.calTasks.find((x) => x.id === ed.dataset.dayEdit);
      closeModal("calDayDetailMask");
      if (item) openCalendarTaskModal(item);
      return;
    }
    const rn = e.target.closest("[data-day-run]");
    if (rn) {
      closeModal("calDayDetailMask");
      try {
        toast("已分配时间片启动任务执行…");
        const res = await api(`/social-ops/calendar/${rn.dataset.dayRun}/run?version=${rn.dataset.version}`, { method: "POST", body: "{}" });
        toast(res.summary || "时间片任务执行完毕");
        await refresh();
        await refreshSideMemSummary();
        window.loadSocialCalendar();
      } catch (err) { toast(err.message, true); }
      return;
    }
    const dl = e.target.closest("[data-day-del]");
    if (dl) {
      try {
        await api(`/social-ops/calendar/${dl.dataset.dayDel}?version=${dl.dataset.version}`, { method: "DELETE" });
        toast("已删除排期");
        await window.loadSocialCalendar();
        openCalDayDetailModal(S.calDayDetailIso);
      } catch (err) { toast(err.message, true); }
    }
  });

  $("calBatchImportBtn")?.addEventListener("click", () => {
    $("cbmProfile").innerHTML = profileOptionsHtml("不指定（仅日历备忘）");
    $("cbmProfile").value = state.profiles[0]?.id || "";
    const now = new Date();
    now.setHours(20, 0, 0, 0);
    const pad = (n) => String(n).padStart(2, "0");
    $("cbmStartAt").value = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}T20:00`;
    S.cbmQueueItems = [];
    renderCbmQueue();
    openModal("calBatchMediaMask");
  });

  $("cbmDropzone")?.addEventListener("click", () => $("cbmFileInput")?.click());
  $("cbmFileInput")?.addEventListener("change", (e) => {
    if (e.target.files?.length) ingestFilesIntoBatchModal(e.target.files);
    e.target.value = "";
  });
  S.bindDropSurface($("cbmDropzone"), (files) => ingestFilesIntoBatchModal(files));

  $("cbmQueueList")?.addEventListener("input", (e) => {
    const tEl = e.target.closest("[data-cbm-title]");
    if (tEl && S.cbmQueueItems[tEl.dataset.cbmTitle]) S.cbmQueueItems[tEl.dataset.cbmTitle].title = tEl.value;
    const bEl = e.target.closest("[data-cbm-body]");
    if (bEl && S.cbmQueueItems[bEl.dataset.cbmBody]) S.cbmQueueItems[bEl.dataset.cbmBody].content_body = bEl.value;
  });
  $("cbmQueueList")?.addEventListener("click", (e) => {
    const rm = e.target.closest("[data-cbm-rm]");
    if (!rm) return;
    S.cbmQueueItems.splice(Number(rm.dataset.cbmRm), 1);
    renderCbmQueue();
  });

  $("calBatchMediaForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!S.cbmQueueItems.length) {
      return toast("请先拖入或选择至少 1 个视频、图片或文案文件", true);
    }
    const btn = $("cbmSubmitBtn");
    btn.disabled = true;
    try {
      const intervalMin = Math.max(60, (Number($("cbmIntervalHours").value) || 12) * 60);
      const res = await api("/social-ops/calendar/batch", {
        method: "POST",
        body: JSON.stringify({
          profile_id: $("cbmProfile").value || null,
          platform: $("cbmPlatform").value,
          publish_mode: $("cbmPublishMode")?.value || "auto",
          start_at: $("cbmStartAt").value,
          interval_minutes: intervalMin,
          items: S.cbmQueueItems.map((it) => ({
            title: it.title.trim() || "社媒素材排期",
            content_body: it.content_body,
            media_urls: it.media.map((m) => m.url),
          })),
        }),
      });
      closeModal("calBatchMediaMask");
      toast(`已错峰排入 ${res.created_count} 条社媒素材任务`);
      window.loadSocialCalendar();
    } catch (err) {
      toast(err.message, true);
    } finally {
      btn.disabled = false;
    }
  });

  $("calendarTaskForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = $("calTaskId").value;
    const payload = {
      domain: "social",
      task_type: $("calTaskType").value,
      profile_id: $("calTaskProfile").value || null,
      platform: $("calTaskPlatform").value,
      scheduled_at: $("calTaskScheduledAt").value,
      title: $("calTaskTitle").value.trim(),
      jitter_minutes: Number($("calTaskJitter").value) || 0,
      slice_duration_min: Number($("calTaskSliceMin").value) || 8,
      content_body: $("calTaskContent").value,
      media_urls: S.calModalMedia.map((m) => m.url),
      target_url: $("calTaskUrl").value.trim(),
      swap_out_after: $("calTaskSwapAfter").checked,
      publish_mode: $("calTaskPublishMode")?.value || "auto",
    };
    try {
      if (id) {
        payload.version = Number($("calTaskId").dataset.version);
        await api(`/social-ops/calendar/${id}`, { method: "PATCH", body: JSON.stringify(payload) });
        toast("排期任务已更新");
      } else {
        const extraIds = [...($("calFanoutProfiles")?.querySelectorAll("input[type='checkbox']:checked") || [])]
          .map((el) => el.value)
          .filter(Boolean);
        if (extraIds.length) {
          const allIds = [...new Set([payload.profile_id, ...extraIds].filter(Boolean))];
          const fanRes = await api("/social-ops/calendar/fanout", {
            method: "POST",
            body: JSON.stringify({
              ...payload,
              profile_ids: allIds,
              stagger_minutes: Math.max(0, Number($("calFanoutStaggerMin")?.value ?? 15)),
              auto_match_platform: Boolean($("calFanoutAutoMatch")?.checked),
            }),
          });
          const skipNote = fanRes.skipped_count ? `（跳过 ${fanRes.skipped_count} 个受限窗口）` : "";
          toast(`已一稿多发错峰排入 ${fanRes.created_count} 个窗口${skipNote}`);
        } else {
          await api("/social-ops/calendar", { method: "POST", body: JSON.stringify(payload) });
          toast("已加入运营排期月历");
        }
      }
      closeModal("calendarTaskMask");
      if (state.page !== "social-calendar") go("social-calendar");
      else window.loadSocialCalendar();
    } catch (err) {
      toast(err.message, true);
    }
  });

  Object.assign(S, {
    renderCalModalMediaList,
    ingestFilesIntoCalModal,
    updateCalPlatformTierHint,
    updateCalFanoutCount,
    renderCalFanoutProfiles,
    openCalendarTaskModal,
    openNotifySettingsModal,
    openCalDayDetailModal,
    renderCbmQueue,
    ingestFilesIntoBatchModal,
  });
})();
