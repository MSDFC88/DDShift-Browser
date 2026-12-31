/* ============================================================================
 * 社媒运营工作台插件 — 排期月历、队列表、异常中心与拖拽改期
 * ============================================================================ */
(function initSocialCalendarBoard() {
  const S = window.__ddshiftSocial;

  function setCalendarView(nextView) {
    S.calView = nextView;
    document.querySelectorAll("#calViewTabs button").forEach((b) => b.classList.toggle("active", b.dataset.calView === S.calView));
    renderCalendarBoard();
  }

  function renderCalendarIssuesAndMessages() {
    const attBox = $("calAttentionList");
    if (attBox) {
      if ($("calAttentionSub")) {
        $("calAttentionSub").textContent = S.calAttentionTasks.length
          ? `共 ${S.calAttentionTasks.length} 条需人工关注`
          : "当前全部排期运行正常";
      }
      attBox.innerHTML = S.calAttentionTasks.length
        ? S.calAttentionTasks.map((t) => {
            const [bLbl, bCls] = S.taskBadgeMeta(t);
            const profLabel = t.profile_name ? `#${profileSeq(t.profile_id)} ${t.profile_name}` : "未绑定窗口";
            const isPaused = t.status === "cancelled";
            const canFocus = Boolean(t.profile_id) && !isPaused;
            return `<div class="cal-issue-row">
              <div class="cal-issue-main">
                <div class="cal-issue-title">
                  <span class="ops-badge ${bCls}">${esc(bLbl)}</span>
                  <span>${esc(t.platform)} · ${esc(t.title)}</span>
                  <span class="muted" style="font-size:12px;font-weight:400">(${esc(profLabel)})</span>
                </div>
                <div class="cal-issue-desc">${esc(t.result_summary || "任务已暂停保留现场，请唤醒对应窗口检查后继续。")}</div>
                <div class="cal-issue-meta">计划时间：${esc(String(t.scheduled_at || "").replace("T", " ").slice(0, 16))}${t.last_run_at ? ` · 最近执行：${esc(relTime(t.last_run_at))}` : ""}</div>
              </div>
              <div class="cal-issue-actions">
                ${canFocus ? `<button class="btn small primary" type="button" data-cal-focus="${esc(t.id)}">置顶窗口去验证</button>` : ""}
                ${t.evidence_url ? `<button class="btn small" type="button" data-cal-shot="${esc(t.id)}">现场截图</button>` : ""}
                ${S.taskControls(t, "issues")}
                ${t.profile_id ? `<button class="btn small" type="button" data-cal-manage="${esc(t.id)}">去删帖/管理</button>` : ""}
              </div>
            </div>`;
          }).join("")
        : `<div class="panel-empty-clean" style="padding:26px 16px">
            <span class="empty-badge"><svg class="i"><use href="#i-shield"/></svg></span>
            <strong>当前没有发布失败或等待验证码的贴文</strong>
            <span>自动发帖遇到人机验证码、登录态过期或平台报错时，会自动停手保留窗口、熔断同号后续排期并在此汇总，点「置顶窗口去验证」即可人工接管。</span>
          </div>`;
    }

    const logBox = $("calNotifLogList");
    if (logBox) {
      const LEVEL_BADGE = {
        error: ["异常告警", "danger"],
        warn: ["待验证 / 提醒", "warn"],
        ok: ["执行正常", "ok"],
        info: ["系统通知", ""],
      };
      logBox.innerHTML = S.calNotifMessages.length
        ? S.calNotifMessages.map((m) => {
            const [lLbl, lCls] = LEVEL_BADGE[m.level] || ["通知", ""];
            const receipts = [];
            if (m.desktop_sent) receipts.push("桌面弹窗已送达");
            if (m.webhook_sent) receipts.push(`Webhook 已送达 (${m.webhook_detail || "OK"})`);
            else if (m.webhook_detail && m.webhook_detail !== "skipped") receipts.push(`Webhook 失败 (${m.webhook_detail})`);
            if (!receipts.length) receipts.push("站内消息记录");
            return `<div class="cal-issue-row">
              <div class="cal-issue-main">
                <div class="cal-issue-title">
                  <span class="ops-badge ${lCls}">${esc(lLbl)}</span>
                  <span>${esc(m.title)}</span>
                </div>
                ${m.message ? `<div class="cal-issue-desc">${esc(m.message)}</div>` : ""}
                <div class="cal-issue-meta">${esc(relTime(m.created_at))} · ${esc(receipts.join(" · "))}</div>
              </div>
              ${m.task_id ? `<div class="cal-issue-actions"><button class="btn small" type="button" data-cal-focus="${esc(m.task_id)}">查看窗口</button></div>` : ""}
            </div>`;
          }).join("")
        : `<div class="panel-empty-clean" style="padding:24px 16px">
            <span class="empty-badge"><svg class="i"><use href="#i-clock"/></svg></span>
            <strong>暂无发帖告警与通知记录</strong>
            <span>点击右上角「发送测试通知」可立即检验系统桌面通知及飞书 / 企微 / 钉钉投递回执</span>
          </div>`;
    }
  }

  function renderCalendarBoard() {
    $("calCurrentMonthLabel").textContent = `${S.calYear} 年 ${String(S.calMonth).padStart(2, "0")} 月`;
    $("calMonthWrap").hidden = S.calView !== "month";
    $("calListWrap").hidden = S.calView !== "list";
    if ($("calIssuesWrap")) $("calIssuesWrap").hidden = S.calView !== "issues";

    if ($("navSocialCal")) {
      const pendingCnt = S.calTasks.filter((t) => t.status === "scheduled" || t.status === "running").length;
      $("navSocialCal").hidden = !pendingCnt;
      $("navSocialCal").textContent = String(pendingCnt);
    }
    // Sync account filter options
    const profSel = $("calProfileFilter");
    if (profSel) {
      const curVal = S.calProfileFilter || "all";
      const opts = ['<option value="all">全部账号窗口</option>'];
      const seen = new Set();
      for (const p of (state.profiles || [])) {
        seen.add(p.id);
        const seq = typeof profileSeq === "function" ? profileSeq(p.id) : "";
        opts.push(`<option value="${esc(p.id)}">${esc(`${seq ? "#" + seq + " " : ""}${p.name}`)}</option>`);
      }
      for (const t of S.calTasks) {
        if (t.profile_id && !seen.has(t.profile_id)) {
          seen.add(t.profile_id);
          opts.push(`<option value="${esc(t.profile_id)}">${esc(t.profile_name || t.profile_id)}</option>`);
        }
      }
      profSel.innerHTML = opts.join("");
      profSel.value = seen.has(curVal) ? curVal : "all";
      if (profSel.value !== S.calProfileFilter) S.calProfileFilter = profSel.value;
    }

    const scopedTasks = S.calTasks.filter((t) => {
      if (S.calPlatformFilter !== "all" && String(t.platform || "").toLowerCase() !== S.calPlatformFilter.toLowerCase()) {
        return false;
      }
      if (S.calProfileFilter !== "all" && String(t.profile_id || "") !== S.calProfileFilter) {
        return false;
      }
      return true;
    });

    if ($("calEmptyHint")) {
      $("calEmptyHint").hidden = !(S.calView === "month" && S.calTasks.length === 0);
    }

    const scheduledCnt = scopedTasks.filter((t) => S.classifyTaskBucket(t) === "scheduled").length;
    const verifyCnt = scopedTasks.filter((t) => S.classifyTaskBucket(t) === "waiting_verify").length;
    const failedOnlyCnt = scopedTasks.filter((t) => S.classifyTaskBucket(t) === "failed").length;
    const pausedCnt = scopedTasks.filter((t) => S.classifyTaskBucket(t) === "paused").length;
    const doneCnt = scopedTasks.filter((t) => S.classifyTaskBucket(t) === "completed").length;

    if ($("calCntAll")) $("calCntAll").textContent = String(scopedTasks.length);
    if ($("calCntScheduled")) $("calCntScheduled").textContent = String(scheduledCnt);
    if ($("calCntVerify")) {
      $("calCntVerify").textContent = String(verifyCnt);
      $("calCntVerify").closest(".cal-filter-pill")?.classList.toggle("has-warn", verifyCnt > 0);
    }
    if ($("calCntFailed")) {
      $("calCntFailed").textContent = String(failedOnlyCnt);
      $("calCntFailed").closest(".cal-filter-pill")?.classList.toggle("has-err", failedOnlyCnt > 0);
    }
    if ($("calCntPaused")) $("calCntPaused").textContent = String(pausedCnt);
    if ($("calCntDone")) $("calCntDone").textContent = String(doneCnt);
    document.querySelectorAll("#calStatusPills [data-cal-filter]").forEach((b) => {
      b.classList.toggle("active", b.dataset.calFilter === S.calFilter);
    });

    if ($("calIssuesTabBadge")) {
      const totalAtt = S.calAttentionTasks.length;
      $("calIssuesTabBadge").hidden = totalAtt === 0;
      $("calIssuesTabBadge").textContent = String(totalAtt);
    }

    if ($("calChannelHintText") && $("calChannelDot")) {
      const whLabel = S.detectWebhookChannelLabel(S.calNotifyMeta.webhook);
      const anyOn = Boolean(S.calNotifyMeta.desktop || whLabel);
      $("calChannelDot").style.background = anyOn ? "#16a34a" : "#94a3b8";
      if (S.calNotifyMeta.desktop && whLabel) {
        $("calChannelHintText").textContent = `桌面通知 + ${whLabel}已开启`;
      } else if (whLabel) {
        $("calChannelHintText").textContent = `${whLabel}通知已开启`;
      } else if (S.calNotifyMeta.desktop) {
        $("calChannelHintText").textContent = "桌面通知已开启 · 点击接入飞书/企微/钉钉";
      } else {
        $("calChannelHintText").textContent = "通知未开启 · 点击配置告警通道";
      }
    }

    if ($("calEmergencyPauseBtn")) {
      $("calEmergencyPauseBtn").hidden = scheduledCnt === 0;
    }

    const alertBox = $("calAlertBanner");
    if (alertBox) {
      if ((failedOnlyCnt || verifyCnt || pausedCnt) && S.calView !== "issues") {
        const parts = [];
        if (verifyCnt) parts.push(`${verifyCnt} 条等待人工过验证码/确认`);
        if (failedOnlyCnt) parts.push(`${failedOnlyCnt} 条发布失败`);
        if (pausedCnt) parts.push(`${pausedCnt} 条待发已熔断/暂停`);
        alertBox.hidden = false;
        alertBox.classList.toggle("is-danger", failedOnlyCnt > 0);
        alertBox.innerHTML = `
          <div><strong>排期状态提醒：</strong>${esc(parts.join(" · "))}</div>
          <div class="cal-alert-actions">
            <button class="btn small" type="button" data-cal-goto-issues="1">前往异常与消息处理</button>
            ${pausedCnt ? '<button class="btn small primary" type="button" data-cal-resume-paused="1">恢复已暂停排期</button>' : ""}
          </div>`;
      } else {
        alertBox.hidden = true;
        alertBox.replaceChildren();
      }
    }

    const visibleTasks = S.calFilter === "all"
      ? scopedTasks
      : scopedTasks.filter((t) => S.classifyTaskBucket(t) === S.calFilter);

    // Build 7-column Monday-first month grid
    const firstDay = new Date(S.calYear, S.calMonth - 1, 1);
    const startOffset = (firstDay.getDay() + 6) % 7;
    const daysInMonth = new Date(S.calYear, S.calMonth, 0).getDate();
    const totalCells = Math.ceil((startOffset + daysInMonth) / 7) * 7;
    const todayIso = new Date().toLocaleDateString("sv-SE");

    const byDate = new Map();
    for (const t of visibleTasks) {
      const dKey = String(t.scheduled_at || "").slice(0, 10);
      if (!byDate.has(dKey)) byDate.set(dKey, []);
      byDate.get(dKey).push(t);
    }

    const cells = [];
    for (let idx = 0; idx < totalCells; idx++) {
      const cellDate = new Date(S.calYear, S.calMonth - 1, idx - startOffset + 1);
      const inMonth = cellDate.getMonth() === S.calMonth - 1;
      const y = cellDate.getFullYear();
      const m = String(cellDate.getMonth() + 1).padStart(2, "0");
      const d = String(cellDate.getDate()).padStart(2, "0");
      const isoDay = `${y}-${m}-${d}`;
      const isToday = isoDay === todayIso;
      const dayItems = byDate.get(isoDay) || [];

      const pillsHtml = dayItems.slice(0, 4).map((item) => {
        const hm = String(item.scheduled_at || "").slice(11, 16) || "00:00";
        const doneCls = item.status === "completed" ? "done" : "";
        const bucket = S.classifyTaskBucket(item);
        const stCls = bucket === "failed"
          ? "st-failed"
          : (bucket === "waiting_verify" ? "st-pending" : (bucket === "paused" ? "st-paused" : ""));
        const locked = item.review_required || item.status === "running";
        const miniState = item.review_required
          ? '<span class="cal-item-media-tag">待核对</span>'
          : item.attention_kind === "captcha_waiting"
          ? '<span class="cal-item-media-tag" style="background:#fef3c7;color:#b45309">待验证</span>'
          : (bucket === "failed"
              ? '<span class="cal-item-media-tag" style="background:#fee2e2;color:#b91c1c">失败</span>'
              : (item.status === "pending_approval"
                  ? '<span class="cal-item-media-tag" style="background:#fef3c7;color:#b45309">待确认</span>'
                  : ""));
        const mItems = item.media_items || [];
        const hasVid = mItems.some((m) => m.kind === "video");
        const mediaTag = (!miniState && mItems.length)
          ? `<span class="cal-item-media-tag">${hasVid ? "视频" : `${mItems.length}图`}</span>`
          : miniState;
        return `<button type="button" class="cal-item type-${esc(item.task_type)} ${doneCls} ${stCls}" draggable="${!locked}" ${locked ? "" : `data-cal-drag-id="${esc(item.id)}"`} data-cal-edit="${esc(item.id)}" title="${esc(`${hm} [${item.platform}] ${item.title}${item.result_summary ? ` — ${item.result_summary}` : ""}${locked ? "" : "（可拖拽到其他日期改期）"}`)}">
          <span class="cal-item-time">${esc(hm)}</span>
          ${mediaTag}
          <span class="cal-item-title">${esc(item.platform)} · ${esc(item.title)}</span>
        </button>`;
      }).join("");
      const moreHtml = dayItems.length > 4
        ? `<button type="button" class="cal-more-btn" data-cal-day-more="${isoDay}">+${dayItems.length - 4} 项排期 · 查看全部</button>`
        : "";

      cells.push(`<div class="cal-cell ${inMonth ? "" : "outside"} ${isToday ? "today" : ""}" data-cal-day="${isoDay}">
        <div class="cal-cell-head">
          <span class="cal-day-num">${cellDate.getDate()}</span>
          <button type="button" class="cal-add-quick" data-cal-new-day="${isoDay}" title="在此日期新建排期">+</button>
        </div>
        ${pillsHtml}${moreHtml}
      </div>`);
    }
    $("calMonthGrid").innerHTML = cells.join("");

    // Render queue table
    $("calListRows").innerHTML = visibleTasks.length
      ? visibleTasks.map((t) => {
          const [stLabel, stCls] = S.taskBadgeMeta(t);
          const needFocus = t.profile_id && (t.status === "pending_approval" || t.attention_kind === "captcha_waiting" || t.attention_kind === "login_expired");
          return `<tr>
            <td class="nowrap" style="font-variant-numeric:tabular-nums">
              <strong>${esc(String(t.scheduled_at || "").replace("T", " ").slice(0, 16))}</strong>
              <div class="muted" style="font-size:11px">${esc(t.timezone || "本地时间")} · ±${t.jitter_minutes || 0}m 随机偏移</div>
            </td>
            <td><span class="ops-badge">${esc(S.TASK_TYPE_LABEL[t.task_type] || t.task_type)}</span></td>
            <td>
              <div style="font-weight:560">${esc(t.platform)} · ${esc(t.profile_name ? `#${profileSeq(t.profile_id)} ${t.profile_name}` : "未绑定窗口")}</div>
              ${t.account_username ? `<div class="muted" style="font-size:11px">${esc(t.account_username)}</div>` : ""}
            </td>
            <td style="max-width:260px">
              <div style="display:flex;align-items:center;gap:8px;min-width:0">
                ${(t.media_items && t.media_items.length)
                  ? (t.media_items[0].kind === "video"
                      ? `<video class="cal-media-thumb" src="${esc(S.mediaPreviewUrl(t.media_items[0].url))}" muted preload="metadata"></video>`
                      : `<img class="cal-media-thumb" src="${esc(S.mediaPreviewUrl(t.media_items[0].url))}" alt="" loading="lazy">`)
                  : ""}
                <div style="min-width:0">
                  <div style="font-weight:550;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(t.title)}</div>
                  ${t.content_body ? `<div class="muted" style="font-size:11.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(t.content_body)}</div>` : ""}
                </div>
              </div>
            </td>
            <td class="nowrap">
              <span class="ops-badge ${t.publish_mode === "draft" ? "" : "accent"}" style="margin-right:4px">${t.publish_mode === "draft" ? "草稿待确认" : "自动发布"}</span>
              ${t.swap_out_after ? '<span class="ops-badge ok">发完休眠</span>' : '<span class="ops-badge">保持常驻</span>'}
            </td>
            <td style="max-width:230px">
              <span class="ops-badge ${stCls}">${esc(stLabel)}</span>
              ${t.result_summary ? `<div class="muted" style="font-size:11px;margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis" title="${esc(t.result_summary)}">${esc(t.result_summary)}</div>` : ""}
            </td>
            <td style="text-align:right;white-space:nowrap">
              ${needFocus ? `<button class="btn small primary" type="button" data-cal-focus="${esc(t.id)}">置顶窗口去验证</button>` : ""}
              ${t.evidence_url ? `<button class="btn small" type="button" data-cal-shot="${esc(t.id)}">现场截图</button>` : ""}
              ${(t.profile_id && (t.status === "completed" || t.status === "pending_approval" || t.status === "failed"))
                ? `<button class="btn small" type="button" data-cal-manage="${esc(t.id)}" title="唤醒该窗口并直达平台作品管理页，方便快速删帖或补发">去删帖/管理</button>`
                : ""}
              ${S.taskControls(t, "list")}
            </td>
          </tr>`;
        }).join("")
      : `<tr><td colspan="7" class="panel-empty">${S.calFilter === "all" ? "本月暂无发布排期，可点击右上角「批量拖入素材」「新建定时发帖」或直接将视频图片拖入日期格子" : "当前筛选状态下暂无排期记录"}</td></tr>`;

    renderCalendarIssuesAndMessages();
  }

  window.loadSocialCalendar = async function loadSocialCalendar() {
    try {
      const [tasksRes, notifRes, cfgRes] = await Promise.allSettled([
        api(`/social-ops/calendar?domain=social&month=${encodeURIComponent(S.calMonthStr())}`),
        api("/social-ops/notifications?limit=50"),
        api("/settings"),
      ]);
      if (tasksRes.status === "fulfilled") {
        S.calTasks = (tasksRes.value || []).filter((t) => t.task_type === "post");
      } else {
        throw tasksRes.reason;
      }
      if (notifRes.status === "fulfilled" && notifRes.value) {
        S.calAttentionTasks = notifRes.value.attention_tasks || [];
        S.calNotifMessages = notifRes.value.messages || [];
      } else {
        S.calAttentionTasks = S.calTasks.filter((t) => ["waiting_verify", "failed", "paused"].includes(S.classifyTaskBucket(t)));
      }
      if (cfgRes.status === "fulfilled" && cfgRes.value) {
        S.calNotifyMeta = {
          desktop: cfgRes.value.social_notify_desktop !== false,
          onSuccess: Boolean(cfgRes.value.social_notify_on_success),
          webhook: cfgRes.value.social_notify_webhook_url || "",
          missedGrace: Number(cfgRes.value.social_missed_grace_minutes ?? 60),
        };
      }
      renderCalendarBoard();
    } catch (err) {
      toast(err.message, true);
    }
  };

  $("calViewTabs")?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-cal-view]");
    if (!btn) return;
    setCalendarView(btn.dataset.calView);
  });

  $("calStatusPills")?.addEventListener("click", (e) => {
    const pill = e.target.closest("[data-cal-filter]");
    if (!pill) return;
    S.calFilter = pill.dataset.calFilter || "all";
    if (["waiting_verify", "failed", "paused"].includes(S.calFilter) && S.calView === "month") {
      const monthMatches = S.calTasks.filter((t) => S.classifyTaskBucket(t) === S.calFilter).length;
      if (!monthMatches) {
        setCalendarView("issues");
        return;
      }
    }
    if (S.calView === "issues" && S.calFilter === "all") {
      setCalendarView("month");
      return;
    }
    renderCalendarBoard();
  });
  $("calPrevMonthBtn")?.addEventListener("click", () => {
    S.calMonth -= 1;
    if (S.calMonth < 1) { S.calMonth = 12; S.calYear -= 1; }
    window.loadSocialCalendar();
  });
  $("calNextMonthBtn")?.addEventListener("click", () => {
    S.calMonth += 1;
    if (S.calMonth > 12) { S.calMonth = 1; S.calYear += 1; }
    window.loadSocialCalendar();
  });
  $("calTodayBtn")?.addEventListener("click", () => {
    const d = new Date();
    S.calYear = d.getFullYear();
    S.calMonth = d.getMonth() + 1;
    window.loadSocialCalendar();
  });
  $("calCreateTaskBtn")?.addEventListener("click", () => S.openCalendarTaskModal());
  $("calEmptyQuickCreateBtn")?.addEventListener("click", () => S.openCalendarTaskModal());
  $("calPlatformFilter")?.addEventListener("change", (e) => {
    S.calPlatformFilter = e.target.value || "all";
    renderCalendarBoard();
  });
  $("calProfileFilter")?.addEventListener("change", (e) => {
    S.calProfileFilter = e.target.value || "all";
    renderCalendarBoard();
  });

  $("calNotifyBtn")?.addEventListener("click", () => S.openNotifySettingsModal());
  $("calChannelHintBtn")?.addEventListener("click", () => S.openNotifySettingsModal());
  $("calInboxOpenSettingsBtn")?.addEventListener("click", () => S.openNotifySettingsModal());
  $("calRefreshIssuesBtn")?.addEventListener("click", () => window.loadSocialCalendar());

  $("calQuickTestNotifyBtn")?.addEventListener("click", async () => {
    const btn = $("calQuickTestNotifyBtn");
    btn.disabled = true;
    try {
      const res = await api("/social-ops/notifications/test", { method: "POST", body: "{}" });
      const parts = [
        res.desktop_sent ? "系统桌面通知已弹出" : "",
        res.webhook_sent ? `Webhook 已送达 (${res.webhook_detail})` : "",
      ].filter(Boolean);
      toast(parts.length ? `测试消息已发送：${parts.join(" + ")}` : "已写入站内通知记录（可在通知设置开启桌面或 Webhook）");
      await window.loadSocialCalendar();
    } catch (err) {
      toast(err.message, true);
    } finally {
      btn.disabled = false;
    }
  });

  $("calClearNotifyLogBtn")?.addEventListener("click", async () => {
    try {
      await api("/social-ops/notifications", { method: "DELETE" });
      toast("已清空通知消息记录");
      window.loadSocialCalendar();
    } catch (err) {
      toast(err.message, true);
    }
  });

  $("calEmergencyPauseBtn")?.addEventListener("click", async () => {
    const cnt = S.calTasks.filter((t) => t.status === "scheduled").length;
    if (!cnt) return toast("当前没有待发的排期任务");
    if (!window.confirm(`确认立即暂停全部待发排期吗？（本月含 ${cnt} 条待发任务，暂停后可随时一键恢复）`)) return;
    try {
      const res = await api("/social-ops/calendar/emergency-pause", {
        method: "POST",
        body: JSON.stringify({ domain: "social" }),
      });
      toast(`已紧急暂停 ${res.paused_count} 条待发排期，不会再自动触发`);
      window.loadSocialCalendar();
    } catch (err) {
      toast(err.message, true);
    }
  });

  // Drag task cards across days to reschedule, OR drag local files onto any day cell to create
  $("calMonthGrid")?.addEventListener("dragstart", (e) => {
    const itemBtn = e.target.closest("[data-cal-drag-id]");
    if (!itemBtn) return;
    S.calDraggingTaskId = itemBtn.dataset.calDragId || "";
    itemBtn.classList.add("dragging");
    try {
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/x-ddshift-cal-task", S.calDraggingTaskId);
    } catch (_) {}
  });
  $("calMonthGrid")?.addEventListener("dragend", () => {
    S.calDraggingTaskId = "";
    document.querySelectorAll("#calMonthGrid .cal-item.dragging").forEach((el) => el.classList.remove("dragging"));
    document.querySelectorAll("#calMonthGrid .cal-cell.drag-over").forEach((c) => c.classList.remove("drag-over"));
  });
  $("calMonthGrid")?.addEventListener("dragover", (e) => {
    const cell = e.target.closest(".cal-cell");
    if (!cell) return;
    e.preventDefault();
    document.querySelectorAll("#calMonthGrid .cal-cell.drag-over").forEach((c) => {
      if (c !== cell) c.classList.remove("drag-over");
    });
    cell.classList.add("drag-over");
  });
  $("calMonthGrid")?.addEventListener("dragleave", (e) => {
    const cell = e.target.closest(".cal-cell");
    if (cell && !cell.contains(e.relatedTarget)) cell.classList.remove("drag-over");
  });
  $("calMonthGrid")?.addEventListener("drop", async (e) => {
    const cell = e.target.closest(".cal-cell");
    document.querySelectorAll("#calMonthGrid .cal-cell.drag-over").forEach((c) => c.classList.remove("drag-over"));
    if (!cell) return;
    const draggedId = S.calDraggingTaskId || e.dataTransfer?.getData("text/x-ddshift-cal-task") || "";
    if (draggedId) {
      e.preventDefault();
      S.calDraggingTaskId = "";
      const task = S.calTasks.find((t) => t.id === draggedId);
      const targetDay = cell.dataset.calDay;
      if (!task || !targetDay || task.review_required || task.status === "running") return;
      const oldDay = String(task.scheduled_at || "").slice(0, 10);
      if (oldDay === targetDay) return;
      const oldHm = String(task.scheduled_at || "").slice(11, 16) || "20:00";
      const nextDt = `${targetDay}T${oldHm}`;
      try {
        await api(`/social-ops/calendar/${encodeURIComponent(draggedId)}`, {
          method: "PATCH",
          body: JSON.stringify({ scheduled_at: nextDt, version: task.version }),
        });
        toast(`已改期至 ${targetDay} ${oldHm}`);
        window.loadSocialCalendar();
      } catch (err) {
        toast(err.message, true);
      }
      return;
    }
    if (!e.dataTransfer?.files?.length) return;
    e.preventDefault();
    S.openCalendarTaskModal({ scheduled_at: `${cell.dataset.calDay}T20:00` });
    await S.ingestFilesIntoCalModal(e.dataTransfer.files);
  });

  $("page-social-calendar")?.addEventListener("click", async (e) => {
    const review = e.target.closest("[data-cal-review]");
    if (review) return S.reviewPost(review);
    if (e.target.closest("[data-cal-goto-issues]")) {
      setCalendarView("issues");
      return;
    }
    if (e.target.closest("[data-cal-goto-list]")) {
      setCalendarView("list");
      return;
    }
    const focusBtn = e.target.closest("[data-cal-focus]");
    if (focusBtn) {
      await S.focusTaskWindowById(focusBtn.dataset.calFocus);
      return;
    }
    const resumeOneBtn = e.target.closest("[data-cal-resume-one]");
    if (resumeOneBtn) {
      try {
        await api(`/social-ops/calendar/${encodeURIComponent(resumeOneBtn.dataset.calResumeOne)}`, {
          method: "PATCH",
          body: JSON.stringify({ status: "scheduled", version: Number(resumeOneBtn.dataset.version) }),
        });
        toast("已恢复该条待发排期");
        window.loadSocialCalendar();
      } catch (err) {
        toast(err.message, true);
      }
      return;
    }
    if (e.target.closest("[data-cal-resume-paused]")) {
      try {
        const res = await api("/social-ops/calendar/resume-paused", {
          method: "POST",
          body: JSON.stringify({ domain: "social" }),
        });
        toast(`已恢复 ${res.resumed_count} 条暂停的待发排期`);
        window.loadSocialCalendar();
      } catch (err) {
        toast(err.message, true);
      }
      return;
    }
    const shotBtn = e.target.closest("[data-cal-shot]");
    if (shotBtn) {
      const item = [...S.calTasks, ...S.calAttentionTasks].find((x) => x.id === shotBtn.dataset.calShot);
      S.showEvidenceModalForTask(item);
      return;
    }
    const mgrBtn = e.target.closest("[data-cal-manage]");
    if (mgrBtn) {
      await S.openTaskManagePage(mgrBtn.dataset.calManage);
      return;
    }
    const moreDay = e.target.closest("[data-cal-day-more]");
    if (moreDay) {
      S.openCalDayDetailModal(moreDay.dataset.calDayMore);
      return;
    }
    const addDay = e.target.closest("[data-cal-new-day]");
    if (addDay) {
      S.openCalendarTaskModal({ scheduled_at: `${addDay.dataset.calNewDay}T20:00` });
      return;
    }
    const editBtn = e.target.closest("[data-cal-edit]");
    if (editBtn) {
      const item = [...S.calTasks, ...S.calAttentionTasks].find((x) => x.id === editBtn.dataset.calEdit);
      if (item) S.openCalendarTaskModal(item);
      return;
    }
    const runBtn = e.target.closest("[data-cal-run]");
    if (runBtn) {
      try {
        toast("已分配时间片启动任务执行…");
        const res = await api(`/social-ops/calendar/${runBtn.dataset.calRun}/run?version=${runBtn.dataset.version}`, { method: "POST", body: "{}" });
        toast(res.summary || "时间片任务执行完毕");
        await refresh();
        await refreshSideMemSummary();
        window.loadSocialCalendar();
      } catch (err) { toast(err.message, true); }
      return;
    }
    const delBtn = e.target.closest("[data-cal-del]");
    if (delBtn) {
      try {
        await api(`/social-ops/calendar/${delBtn.dataset.calDel}?version=${delBtn.dataset.version}`, { method: "DELETE" });
        toast("已删除排期");
        window.loadSocialCalendar();
      } catch (err) { toast(err.message, true); }
    }
  });

  Object.assign(S, {
    setCalendarView,
    renderCalendarIssuesAndMessages,
    renderCalendarBoard,
  });
})();
