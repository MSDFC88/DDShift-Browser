/* ============================================================================
 * 社媒运营工作台插件 — 竞品爆款监控与 B2B 高意向询盘雷达
 * ============================================================================ */
(function initSocialRadarModule() {
  let radarTab = "signals";
  let radarSignals = [];
  let radarCompetitors = [];

  const SENTIMENT_META = {
    high_intent: ["高意向 B2B 询盘", "ok"],
    negative: ["负面客诉预警", "danger"],
    positive: ["正面互动", "accent"],
    neutral: ["常规提及", ""],
  };

  function renderRadar() {
    $("radarSignalsPanel").hidden = radarTab !== "signals";
    $("radarCompetitorsPanel").hidden = radarTab !== "competitors";

    const unreadLeads = radarSignals.filter((s) => s.status === "unread").length;
    if ($("navSocialSignals")) {
      $("navSocialSignals").hidden = !unreadLeads;
      $("navSocialSignals").textContent = String(unreadLeads);
    }

    $("radarSignalCount").textContent = `共 ${radarSignals.length} 条线索`;
    $("radarSignalList").innerHTML = radarSignals.length
      ? radarSignals.map((s) => {
          const [sLabel, sCls] = SENTIMENT_META[s.sentiment] || ["提及", ""];
          return `<div class="signal-card">
            <div class="signal-head">
              <div class="signal-meta">
                <span class="ops-badge ${sCls}">${esc(sLabel)}</span>
                <strong>${esc(s.platform)} · ${esc(s.author_handle)}</strong>
                ${s.keyword_matched ? `<span class="muted">命中词：${esc(s.keyword_matched)}</span>` : ""}
                ${s.profile_name ? `<span class="muted">→ 归属 #${profileSeq(s.profile_id)} ${esc(s.profile_name)}</span>` : ""}
              </div>
              <span class="muted" style="font-size:11.5px">${esc(relTime(s.captured_at))}</span>
            </div>
            <div class="signal-body">${esc(s.content)}</div>
            ${s.ai_suggested_reply ? `<div class="signal-reply-box"><strong>建议回复草稿：</strong>${esc(s.ai_suggested_reply)}</div>` : ""}
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
              <button class="btn small" type="button" data-sig-copy="${esc(s.id)}">复制建议回复</button>
              ${s.profile_id ? `<button class="btn small" type="button" data-sig-open-win="${esc(s.profile_id)}">打开归属窗口跟进</button>` : ""}
              ${s.status !== "followed_up" ? `<button class="btn small primary" type="button" data-sig-status="${esc(s.id)}" data-next="followed_up">标记已跟进</button>` : '<span class="ops-badge ok">已跟进</span>'}
              ${s.status !== "archived" ? `<button class="btn small ghost" type="button" data-sig-status="${esc(s.id)}" data-next="archived">归档</button>` : ""}
            </div>
          </div>`;
        }).join("")
      : `<div class="panel-empty-clean"><strong>暂无待跟进的询盘或舆情线索</strong><span>点击右上角「录入监听线索」或通过巡检时间片捕获高意向客户评论</span></div>`;

    $("radarCompetitorRows").innerHTML = radarCompetitors.length
      ? radarCompetitors.map((c) => `<tr>
          <td>
            <div style="font-weight:580">${esc(c.platform)} · ${esc(c.handle)}</div>
            <div class="muted" style="font-size:11.5px">${esc(c.category || c.profile_url)}</div>
          </td>
          <td class="nowrap" style="font-variant-numeric:tabular-nums"><strong>${fmtCompact(c.followers)}</strong></td>
          <td class="nowrap" style="font-variant-numeric:tabular-nums">${c.posts_per_week || 0} 篇/周 · 均播 ${fmtCompact(c.avg_views)}</td>
          <td style="max-width:260px">
            ${c.viral_alert ? `<span class="ops-badge danger">爆款异动 · ${fmtCompact(c.latest_viral_views)} 播</span>` : `<span class="ops-badge">平稳</span>`}
            ${c.latest_viral_title ? `<div class="muted" style="font-size:11.5px;margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis" title="${esc(c.latest_viral_title)}">${esc(c.latest_viral_title)}</div>` : ""}
          </td>
          <td class="muted nowrap">${c.scout_profile_name ? `#${profileSeq(c.scout_profile_id)} ${esc(c.scout_profile_name)}` : "默认侦察池"}</td>
          <td style="text-align:right;white-space:nowrap">
            ${safeHttpUrl(c.profile_url) ? `<a class="btn small" href="${esc(safeHttpUrl(c.profile_url))}" target="_blank" rel="noopener noreferrer">查看主页</a>` : ""}
            <button class="btn small" type="button" data-comp-del="${esc(c.id)}">移除</button>
          </td>
        </tr>`).join("")
      : `<tr><td colspan="6" class="panel-empty">尚未添加对标竞品账号，点击右上角「添加对标竞品」即可盯防同行爆款</td></tr>`;
  }

  window.loadSocialRadar = async function loadSocialRadar() {
    try {
      const sent = $("radarSentimentFilter")?.value || "all";
      const st = $("radarStatusFilter")?.value || "all";
      const [sigs, comps] = await Promise.all([
        api(`/social-ops/signals?sentiment=${encodeURIComponent(sent)}&status=${encodeURIComponent(st)}`),
        api("/social-ops/competitors"),
      ]);
      radarSignals = sigs || [];
      radarCompetitors = comps || [];
      renderRadar();
    } catch (err) {
      toast(err.message, true);
    }
  };

  $("radarViewTabs")?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-radar-tab]");
    if (!btn) return;
    radarTab = btn.dataset.radarTab;
    document.querySelectorAll("#radarViewTabs button").forEach((b) => b.classList.toggle("active", b === btn));
    renderRadar();
  });
  $("radarSentimentFilter")?.addEventListener("change", () => window.loadSocialRadar());
  $("radarStatusFilter")?.addEventListener("change", () => window.loadSocialRadar());

  $("radarAddCompBtn")?.addEventListener("click", () => {
    $("compScoutProfile").innerHTML = profileOptionsHtml("不指定（公用）");
    $("competitorForm").reset();
    openModal("competitorMask");
  });
  $("competitorForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/social-ops/competitors", {
        method: "POST",
        body: JSON.stringify({
          platform: $("compPlatform").value,
          handle: $("compHandle").value.trim(),
          category: $("compCategory").value.trim(),
          scout_profile_id: $("compScoutProfile").value || null,
          followers: Number($("compFollowers").value) || 0,
          avg_views: Number($("compAvgViews").value) || 0,
          latest_viral_views: Number($("compViralViews").value) || 0,
          posts_per_week: Number($("compPostsWeek").value) || 0,
          latest_viral_title: $("compViralTitle").value.trim(),
        }),
      });
      closeModal("competitorMask");
      radarTab = "competitors";
      document.querySelectorAll("#radarViewTabs button").forEach((b) => b.classList.toggle("active", b.dataset.radarTab === "competitors"));
      toast("已加入对标竞品监控池");
      window.loadSocialRadar();
    } catch (err) { toast(err.message, true); }
  });

  $("radarAddSignalBtn")?.addEventListener("click", () => {
    $("sigProfile").innerHTML = profileOptionsHtml("不绑定特定窗口");
    $("signalForm").reset();
    openModal("signalMask");
  });
  $("signalForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/social-ops/signals", {
        method: "POST",
        body: JSON.stringify({
          platform: $("sigPlatform").value,
          author_handle: $("sigAuthor").value.trim(),
          profile_id: $("sigProfile").value || null,
          keyword_matched: $("sigKeyword").value.trim(),
          content: $("sigContent").value.trim(),
          source_url: $("sigUrl").value.trim(),
        }),
      });
      closeModal("signalMask");
      radarTab = "signals";
      document.querySelectorAll("#radarViewTabs button").forEach((b) => b.classList.toggle("active", b.dataset.radarTab === "signals"));
      toast("线索已识别入库并自动生成建议回复");
      window.loadSocialRadar();
    } catch (err) { toast(err.message, true); }
  });

  $("page-social-radar")?.addEventListener("click", async (e) => {
    const cp = e.target.closest("[data-sig-copy]");
    if (cp) {
      const item = radarSignals.find((x) => x.id === cp.dataset.sigCopy);
      if (item?.ai_suggested_reply) {
        await navigator.clipboard.writeText(item.ai_suggested_reply);
        toast("已复制建议回复草稿");
      }
      return;
    }
    const ow = e.target.closest("[data-sig-open-win]");
    if (ow) {
      await startProfile(ow.dataset.sigOpenWin);
      return;
    }
    const stBtn = e.target.closest("[data-sig-status]");
    if (stBtn) {
      try {
        await api(`/social-ops/signals/${stBtn.dataset.sigStatus}`, {
          method: "PATCH",
          body: JSON.stringify({ status: stBtn.dataset.next }),
        });
        window.loadSocialRadar();
      } catch (err) { toast(err.message, true); }
      return;
    }
    const delComp = e.target.closest("[data-comp-del]");
    if (delComp) {
      try {
        await api(`/social-ops/competitors/${delComp.dataset.compDel}`, { method: "DELETE" });
        toast("已移除竞品监控");
        window.loadSocialRadar();
      } catch (err) { toast(err.message, true); }
    }
  });
})();
