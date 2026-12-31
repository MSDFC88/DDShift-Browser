/* ============================================================================
 * 社媒运营工作台插件 — 共享状态与通用辅助函数
 * ============================================================================ */
(function initSocialWorkbenchState() {
  const nowDate = new Date();
  const S = (window.__ddshiftSocial = {
    calYear: nowDate.getFullYear(),
    calMonth: nowDate.getMonth() + 1,
    calView: "month",
    calFilter: "all",
    calPlatformFilter: "all",
    calProfileFilter: "all",
    calDraggingTaskId: "",
    calDayDetailIso: "",
    calTasks: [],
    calAttentionTasks: [],
    calNotifMessages: [],
    calNotifyMeta: { desktop: true, onSuccess: false, webhook: "", missedGrace: 60 },
    calModalMedia: [],
    cbmQueueItems: [],
    calActiveEvidenceTaskId: "",

    TASK_TYPE_LABEL: {
      post: "定时发帖",
      warmup: "站内养号",
      inspect: "数据体检",
      interact: "互动巡检",
    },
    TASK_STATUS_LABEL: {
      draft: ["草稿", ""],
      pending_approval: ["待确认发布", "warn"],
      scheduled: ["已排期", "accent"],
      running: ["时间片运行中", "ok"],
      completed: ["已完成", "ok"],
      failed: ["发布失败", "danger"],
      cancelled: ["已取消", ""],
    },
    DRAFT_HINT_PLATFORMS: {
      Reddit: "Reddit 发帖通常需手动选择目标 Subreddit 社区，建议优先选「仅备好草稿」",
      Pinterest: "Pinterest 需选择目标画板 (Board)，建议优先选「仅备好草稿」",
      Facebook: "Facebook 公共主页/群组选择器常变动，建议优先选「仅备好草稿」",
    },
  });

  function calMonthStr() {
    return `${S.calYear}-${String(S.calMonth).padStart(2, "0")}`;
  }

  function classifyTaskBucket(t) {
    if (!t) return "scheduled";
    if (t.attention_kind === "captcha_waiting" || t.status === "pending_approval") return "waiting_verify";
    if (t.status === "failed") return "failed";
    if (t.status === "cancelled") return "paused";
    if (t.status === "completed") return "completed";
    return "scheduled";
  }

  function taskBadgeMeta(t) {
    if (!t) return ["未知", ""];
    if (t.review_required) return ["发布结果待核对", "warn"];
    if (t.attention_kind === "captcha_waiting") return ["等待人工过验证码", "warn"];
    if (t.attention_kind === "login_expired") return ["登录态已失效", "danger"];
    if (t.attention_kind === "draft_waiting") return ["草稿待人工确认", "warn"];
    if (t.attention_kind === "circuit_paused") return ["已熔断/暂停", ""];
    return S.TASK_STATUS_LABEL[t.status] || [t.status, ""];
  }

  function taskControls(t, view) {
    if (t.status === "running") return '<span class="muted">执行中</span>';
    const id = esc(t.id);
    const version = Number(t.version);
    if (t.review_required) {
      return ["yes", "no"].map((value) =>
        `<button class="btn small" type="button" data-cal-review="${id}" data-version="${version}" data-published="${value}">${value === "yes" ? "核实已发布" : "核实未发布"}</button>`
      ).join("");
    }
    const prefix = view === "day" ? "day" : "cal";
    const button = (action, label) =>
      `<button class="btn small" type="button" data-${prefix}-${action}="${id}" data-version="${version}">${label}</button>`;
    const issue = view === "issues";
    const run = issue && t.status === "cancelled"
      ? button("resume-one", "恢复排期")
      : (t.status === "completed" ? "" : button("run", issue ? "重新发送" : "立即执行"));
    return run + button("edit", "编辑") + (issue ? "" : button("del", "删除"));
  }

  async function reviewPost(button) {
    const id = button.dataset.calReview;
    const version = Number(button.dataset.version);
    const published = button.dataset.published === "yes";
    const task = [...S.calAttentionTasks, ...S.calTasks].find((t) => t.id === id && t.version === version);
    if (!task?.review_required) return window.loadSocialCalendar();
    if ($("calDayDetailMask")?.open) closeModal("calDayDetailMask");
    const label = published ? "已发布" : "未发布";
    const decision = published ? "标记为已发布" : "转回草稿";
    const confirmed = await askConfirm({
      title: "核对发布结果",
      text: `请在 ${esc(task.platform)} 核对窗口「${esc(task.profile_name || "未绑定窗口")}」的《${esc(task.title)}》。确认<strong>${label}</strong>后，系统将${decision}。此操作不会发送内容。`,
      okText: decision,
    });
    if (!confirmed) return;
    try {
      const result = await api(`/social-ops/calendar/${encodeURIComponent(id)}/review`, {
        method: "POST",
        body: JSON.stringify({ published, version }),
      });
      toast(result.summary);
    } catch (err) {
      toast(err.message, true);
    }
    await window.loadSocialCalendar();
  }

  function detectWebhookChannelLabel(url) {
    const low = String(url || "").toLowerCase();
    if (!low) return "";
    if (low.includes("feishu.cn") || low.includes("larksuite.com")) return "飞书机器人";
    if (low.includes("qyapi.weixin.qq.com")) return "企微机器人";
    if (low.includes("dingtalk.com")) return "钉钉机器人";
    if (low.includes("sctapi.ftqq.com") || low.includes("pushplus.plus")) return "个人微信推送";
    if (low.includes("hooks.slack.com")) return "Slack";
    if (low.includes("discord")) return "Discord";
    return "Webhook";
  }

  function mediaPreviewUrl(u) {
    if (!u) return "";
    const s = String(u);
    if (s.startsWith("/api/v1/social-ops/media/") || s.startsWith("/api/v1/social-ops/evidence/")) {
      return `${s}${s.includes("?") ? "&" : "?"}token=${encodeURIComponent(TOKEN)}`;
    }
    return s;
  }

  function fmtMediaSize(bytes) {
    const n = Number(bytes) || 0;
    if (!n) return "";
    if (n >= 1048576) return `${(n / 1048576).toFixed(1)} MB`;
    return `${Math.max(1, Math.round(n / 1024))} KB`;
  }

  async function uploadSocialMediaFile(file) {
    const res = await fetch(`/api/v1/social-ops/media?filename=${encodeURIComponent(file.name)}`, {
      method: "POST",
      headers: {
        Authorization: "Bearer " + TOKEN,
        "Content-Type": file.type || "application/octet-stream",
      },
      body: file,
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(body?.error?.message || "素材上传失败");
    return body.data;
  }

  function bindDropSurface(el, onFiles) {
    if (!el) return;
    el.addEventListener("dragover", (e) => {
      e.preventDefault();
      el.classList.add("drag-over");
    });
    el.addEventListener("dragleave", () => el.classList.remove("drag-over"));
    el.addEventListener("drop", (e) => {
      e.preventDefault();
      el.classList.remove("drag-over");
      if (e.dataTransfer?.files?.length) onFiles(e.dataTransfer.files);
    });
  }

  async function openTaskManagePage(taskId) {
    if (!taskId) return;
    try {
      toast("正在唤醒窗口并打开创作者作品管理页…");
      const res = await api(`/social-ops/calendar/${encodeURIComponent(taskId)}/open-manage`, {
        method: "POST",
        body: "{}",
      });
      toast(`已打开 ${res.platform} 创作者作品管理页，可在窗口内直接删帖或修改`);
      await refresh({ silent: true }).catch(() => {});
      await refreshSideMemSummary();
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function focusTaskWindowById(taskId) {
    if (!taskId) return;
    try {
      toast("正在唤醒并置顶对应浏览器窗口…");
      const res = await api(`/social-ops/calendar/${encodeURIComponent(taskId)}/focus-window`, {
        method: "POST",
        body: "{}",
      });
      toast(`已置顶窗口「${res.profile_name}」，请直接在窗口内完成验证码或确认发布`);
      await refresh({ silent: true }).catch(() => {});
      await refreshSideMemSummary();
    } catch (err) {
      toast(err.message, true);
    }
  }

  function showEvidenceModalForTask(item) {
    if (!item || !item.evidence_url) return;
    S.calActiveEvidenceTaskId = item.id;
    if ($("calEvidenceTitle")) $("calEvidenceTitle").textContent = `${item.platform} · 发帖现场留证截图`;
    if ($("calEvidenceMeta")) {
      $("calEvidenceMeta").textContent = `${item.title}${item.result_summary ? ` · ${item.result_summary}` : ""}`;
    }
    if ($("calEvidenceImg")) $("calEvidenceImg").src = mediaPreviewUrl(item.evidence_url);
    if ($("calEvidenceOpenManageBtn")) $("calEvidenceOpenManageBtn").hidden = !item.profile_id;
    openModal("calEvidenceMask");
  }

  Object.assign(S, {
    calMonthStr,
    classifyTaskBucket,
    taskBadgeMeta,
    taskControls,
    reviewPost,
    detectWebhookChannelLabel,
    mediaPreviewUrl,
    fmtMediaSize,
    uploadSocialMediaFile,
    bindDropSurface,
    openTaskManagePage,
    focusTaskWindowById,
    showEvidenceModalForTask,
  });
})();
