/* ---------------- 行内快捷改标签 / 快捷改分组 / 分组成员管理 ---------------- */
let quickTagsState = { profileId: "", tags: [] };

function renderQuickTagsModalUI() {
  const curBox = $("quickTagsCurrent");
  const poolWrap = $("quickTagsPoolWrap");
  const poolBox = $("quickTagsPool");
  if (!curBox || !poolBox) return;

  if (!quickTagsState.tags.length) {
    curBox.innerHTML = '<span class="dim" style="font-size:12px">暂未添加标签</span>';
  } else {
    curBox.innerHTML = quickTagsState.tags.map((t) =>
      `<span class="qtag-chip">${esc(t)}<button type="button" class="qtag-rm" data-qtag-rm="${esc(t)}" aria-label="移除 ${esc(t)}"><svg class="i"><use href="#i-x"/></svg></button></span>`
    ).join("");
  }

  const allSet = new Set();
  (state.tags || []).forEach((it) => { if (it?.tag) allSet.add(it.tag); });
  (state.profiles || []).forEach((p) => (p.tags || []).forEach((t) => { if (t) allSet.add(t); }));
  quickTagsState.tags.forEach((t) => allSet.add(t));
  const pool = [...allSet];
  if (!pool.length) {
    if (poolWrap) poolWrap.hidden = true;
  } else {
    if (poolWrap) poolWrap.hidden = false;
    poolBox.innerHTML = pool.map((t) => {
      const on = quickTagsState.tags.includes(t);
      return `<button type="button" class="qtag-pick ${on ? "on" : ""}" data-qtag-toggle="${esc(t)}">${esc(t)}</button>`;
    }).join("");
  }
}

function addQuickTagsFromInput() {
  const inp = $("quickTagsInput");
  if (!inp) return;
  const parts = inp.value.split(/[,，]/).map((s) => s.trim()).filter(Boolean);
  if (!parts.length) return;
  for (const t of parts) {
    if (!quickTagsState.tags.includes(t)) quickTagsState.tags.push(t);
  }
  inp.value = "";
  renderQuickTagsModalUI();
}

function openQuickTagsModal(profileId) {
  const p = state.profiles.find((x) => x.id === profileId);
  if (!p) return;
  quickTagsState = { profileId, tags: [...(p.tags || [])] };
  if ($("quickTagsProfileName")) {
    $("quickTagsProfileName").textContent = `#${profileSeq(profileId)} · ${p.name}`;
  }
  if ($("quickTagsInput")) $("quickTagsInput").value = "";
  renderQuickTagsModalUI();
  openModal("quickTagsMask", $("quickTagsInput"));
}

$("quickTagsAddBtn")?.addEventListener("click", addQuickTagsFromInput);
$("quickTagsInput")?.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.isComposing && e.keyCode !== 229) {
    e.preventDefault();
    addQuickTagsFromInput();
  }
});
$("quickTagsCurrent")?.addEventListener("click", (e) => {
  const rm = e.target.closest("[data-qtag-rm]");
  if (!rm) return;
  const tag = rm.dataset.qtagRm;
  quickTagsState.tags = quickTagsState.tags.filter((t) => t !== tag);
  renderQuickTagsModalUI();
});
$("quickTagsPool")?.addEventListener("click", (e) => {
  const btn = e.target.closest("[data-qtag-toggle]");
  if (!btn) return;
  const tag = btn.dataset.qtagToggle;
  if (quickTagsState.tags.includes(tag)) {
    quickTagsState.tags = quickTagsState.tags.filter((t) => t !== tag);
  } else {
    quickTagsState.tags.push(tag);
  }
  renderQuickTagsModalUI();
});
$("quickTagsSaveBtn")?.addEventListener("click", async (e) => {
  addQuickTagsFromInput();
  const btn = e.currentTarget;
  btn.disabled = true;
  try {
    await api(`/profiles/${encodeURIComponent(quickTagsState.profileId)}`, {
      method: "PATCH",
      body: JSON.stringify({ tags: quickTagsState.tags }),
    });
    closeModal("quickTagsMask");
    toast("标签已更新");
    await refresh({ silent: true });
  } catch (err) {
    toast(err.message, true);
  } finally {
    btn.disabled = false;
  }
});

/* ---------------- 行内快捷改分组 & 分组成员管理 ---------------- */
let quickGroupState = { profileIds: [], selectedGroupId: "", fromBatch: false };

function renderQuickGroupModalUI() {
  const listEl = $("quickGroupList");
  if (!listEl) return;
  const groups = state.groups || [];
  const allProfs = state.profiles || [];
  const ungroupedCnt = allProfs.filter((p) => !p.group).length;
  const items = [
    { id: "", name: "未分组（不归属任何分组）", cnt: ungroupedCnt, isNone: true },
    ...groups.map((g) => ({
      id: g.id,
      name: g.name,
      cnt: g.profile_count ?? allProfs.filter((p) => p.group?.id === g.id).length,
      isNone: false,
    })),
  ];
  listEl.innerHTML = items.map((item) => {
    const active = String(item.id) === String(quickGroupState.selectedGroupId);
    return `<button type="button" class="qgrp-item ${active ? "active" : ""}" role="option" aria-selected="${active}" data-qgrp-pick="${esc(item.id)}">
      <span class="qgrp-main">${icon("folder")}<span class="ellipsis">${esc(item.name)}</span></span>
      <span class="qgrp-cnt">${item.cnt} 窗口${active ? " · 当前选中" : ""}</span>
    </button>`;
  }).join("");
}

function openQuickGroupModal(ids, { fromBatch = false } = {}) {
  const cleanIds = Array.isArray(ids) ? ids.filter(Boolean) : [ids].filter(Boolean);
  if (!cleanIds.length) return;
  const first = state.profiles.find((x) => x.id === cleanIds[0]);
  const initialGroupId = cleanIds.length === 1 ? (first?.group?.id || "") : (first?.group?.id || "");
  quickGroupState = { profileIds: cleanIds, selectedGroupId: initialGroupId, fromBatch };
  if ($("quickGroupTitle")) {
    $("quickGroupTitle").textContent = cleanIds.length > 1 ? `批量移动分组（${cleanIds.length} 个窗口）` : "移动分组";
  }
  if ($("quickGroupTarget")) {
    $("quickGroupTarget").textContent = cleanIds.length === 1 && first
      ? `#${profileSeq(first.id)} · ${first.name}`
      : `已选 ${cleanIds.length} 个浏览器环境`;
  }
  if ($("quickGroupNewInput")) $("quickGroupNewInput").value = "";
  renderQuickGroupModalUI();
  openModal("quickGroupMask", (state.groups || []).length ? undefined : $("quickGroupNewInput"));
}

$("quickGroupList")?.addEventListener("click", (e) => {
  const btn = e.target.closest("[data-qgrp-pick]");
  if (!btn) return;
  quickGroupState.selectedGroupId = btn.dataset.qgrpPick || "";
  renderQuickGroupModalUI();
});

$("quickGroupList")?.addEventListener("dblclick", (e) => {
  const btn = e.target.closest("[data-qgrp-pick]");
  if (!btn) return;
  quickGroupState.selectedGroupId = btn.dataset.qgrpPick || "";
  $("quickGroupSaveBtn")?.click();
});

async function createInlineQuickGroup() {
  const raw = ($("quickGroupNewInput")?.value || "").trim();
  if (!raw) return null;
  const existing = (state.groups || []).find((g) => (g.name || "").trim() === raw);
  if (existing) {
    quickGroupState.selectedGroupId = existing.id;
    $("quickGroupNewInput").value = "";
    renderQuickGroupModalUI();
    return existing.id;
  }
  const created = await api("/groups", { method: "POST", body: JSON.stringify({ name: raw }) });
  state.groups = [...(state.groups || []), { ...created, profile_count: 0 }];
  fillSelects();
  quickGroupState.selectedGroupId = created.id;
  $("quickGroupNewInput").value = "";
  renderQuickGroupModalUI();
  return created.id;
}

$("quickGroupCreateBtn")?.addEventListener("click", async (e) => {
  const raw = ($("quickGroupNewInput")?.value || "").trim();
  if (!raw) {
    $("quickGroupNewInput")?.focus();
    return toast("请先输入新分组名称", true);
  }
  const btn = e.currentTarget;
  btn.disabled = true;
  try {
    await createInlineQuickGroup();
    toast(`已创建并选中分组「${raw}」`);
  } catch (err) {
    toast(err.message, true);
  } finally {
    btn.disabled = false;
  }
});

$("quickGroupNewInput")?.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.isComposing && e.keyCode !== 229) {
    e.preventDefault();
    $("quickGroupSaveBtn")?.click();
  }
});

$("quickGroupSaveBtn")?.addEventListener("click", async (e) => {
  const btn = e.currentTarget;
  btn.disabled = true;
  try {
    if (($("quickGroupNewInput")?.value || "").trim()) {
      await createInlineQuickGroup();
    }
    const targetGroupId = quickGroupState.selectedGroupId || null;
    const ids = quickGroupState.profileIds;
    if (ids.length === 1 && !quickGroupState.fromBatch) {
      await api(`/profiles/${encodeURIComponent(ids[0])}`, {
        method: "PATCH",
        body: JSON.stringify({ group_id: targetGroupId }),
      });
    } else {
      const moveRes = typeof window.postProfilesBatch === "function"
        ? await window.postProfilesBatch("move", ids, { group_id: targetGroupId })
        : await api("/profiles/batch", {
            method: "POST",
            body: JSON.stringify({ action: "move", ids, group_id: targetGroupId }),
          });
      const okCnt = Number(moveRes?.ok || 0);
      const failCnt = Number(moveRes?.failed || 0);
      const firstFail = (moveRes?.results || []).find((r) => !r.ok)?.error?.message || "";
      if (quickGroupState.fromBatch) {
        for (const r of (moveRes?.results || [])) if (r.ok) state.selected.delete(r.id);
      }
      const gName = targetGroupId ? ((state.groups || []).find((g) => g.id === targetGroupId)?.name || "目标分组") : "未分组";
      closeModal("quickGroupMask");
      if (okCnt === 0) {
        toast(`移动分组未生效（0 个窗口受影响）${firstFail ? `：${firstFail}` : ""}`, true);
      } else if (failCnt > 0) {
        toast(`已移入「${gName}」${okCnt} 个，失败 ${failCnt} 个${firstFail ? `（${firstFail}）` : ""}`, true);
      } else {
        toast(targetGroupId ? `已归入分组「${gName}」（${okCnt} 个窗口）` : `已移出分组（${okCnt} 个窗口）`);
      }
      await refresh({ silent: true });
      return;
    }
    const gName = targetGroupId ? ((state.groups || []).find((g) => g.id === targetGroupId)?.name || "目标分组") : "未分组";
    closeModal("quickGroupMask");
    toast(targetGroupId ? `已归入分组「${gName}」` : "已移出分组（设为未分组）");
    await refresh({ silent: true });
  } catch (err) {
    toast(err.message, true);
  } finally {
    btn.disabled = false;
  }
});

let groupMembersState = { groupId: "", groupName: "", selectedIds: new Set(), search: "" };

function updateGroupMembersSummary() {
  if ($("groupMembersSummary")) {
    $("groupMembersSummary").textContent = `已勾选 ${groupMembersState.selectedIds.size} / ${(state.profiles || []).length} 个窗口归入「${groupMembersState.groupName}」`;
  }
}

function renderGroupMembersModalUI() {
  const box = $("groupMembersList");
  if (!box) return;
  const q = (groupMembersState.search || "").trim().toLowerCase();
  const sorted = (state.profiles || []).toSorted((a, b) => profileSeq(a.id) - profileSeq(b.id));
  const visible = q
    ? sorted.filter((p) => [p.name, p.account_username, p.remark, p.group?.name].some((v) => String(v || "").toLowerCase().includes(q)))
    : sorted;
  if (!visible.length) {
    box.innerHTML = `<div class="panel-empty-clean" style="padding:24px 12px"><span>${sorted.length ? "没有匹配的浏览器窗口" : "还没有创建浏览器窗口"}</span></div>`;
  } else {
    box.innerHTML = visible.map((p) => {
      const checked = groupMembersState.selectedIds.has(p.id);
      const otherGrp = p.group && p.group.id !== groupMembersState.groupId ? p.group.name : "";
      const curNote = p.group?.id === groupMembersState.groupId
        ? `<span class="tag" style="margin:0">已在当前组</span>`
        : otherGrp
          ? `<span class="tag" style="margin:0">原属：${esc(otherGrp)}</span>`
          : `<span class="dim" style="font-size:11.5px">未分组</span>`;
      return `<label class="gmem-row">
        <input type="checkbox" data-gmem-id="${esc(p.id)}" ${checked ? "checked" : ""}>
        <span class="mono dim" style="font-size:11.5px">#${profileSeq(p.id)}</span>
        <span style="font-weight:550;flex:1;min-width:0" class="ellipsis">${esc(p.name)}${p.account_username ? ` <span class="muted" style="font-weight:400">(${esc(p.account_username)})</span>` : ""}</span>
        ${curNote}
      </label>`;
    }).join("");
  }
  updateGroupMembersSummary();
}

function openGroupMembersModal(groupId) {
  const grp = (state.groups || []).find((g) => g.id === groupId);
  if (!grp) return;
  const inGrp = (state.profiles || []).filter((p) => p.group?.id === groupId).map((p) => p.id);
  groupMembersState = {
    groupId,
    groupName: grp.name,
    selectedIds: new Set(inGrp),
    search: "",
  };
  if ($("groupMembersTitle")) $("groupMembersTitle").textContent = `管理分组成员 · ${grp.name}`;
  if ($("groupMembersSearch")) $("groupMembersSearch").value = "";
  renderGroupMembersModalUI();
  openModal("groupMembersMask", $("groupMembersSearch"));
}

$("windowEmptyAssignGroup")?.addEventListener("click", (e) => {
  const gid = e.currentTarget.dataset.groupId || state.groupId;
  if (gid && gid !== "__none__") openGroupMembersModal(gid);
});

$("groupMembersSearch")?.addEventListener("input", (e) => {
  groupMembersState.search = e.target.value;
  renderGroupMembersModalUI();
});

$("groupMembersList")?.addEventListener("change", (e) => {
  const cb = e.target.closest("[data-gmem-id]");
  if (!cb) return;
  if (cb.checked) groupMembersState.selectedIds.add(cb.dataset.gmemId);
  else groupMembersState.selectedIds.delete(cb.dataset.gmemId);
  updateGroupMembersSummary();
});

$("gmemSelectUngrouped")?.addEventListener("click", () => {
  for (const p of state.profiles || []) {
    if (!p.group || p.group.id === groupMembersState.groupId) groupMembersState.selectedIds.add(p.id);
  }
  renderGroupMembersModalUI();
});

$("gmemSelectAll")?.addEventListener("click", () => {
  for (const p of state.profiles || []) groupMembersState.selectedIds.add(p.id);
  renderGroupMembersModalUI();
});

$("gmemClearAll")?.addEventListener("click", () => {
  groupMembersState.selectedIds.clear();
  renderGroupMembersModalUI();
});

$("groupMembersSaveBtn")?.addEventListener("click", async (e) => {
  const btn = e.currentTarget;
  btn.disabled = true;
  try {
    const res = await api(`/groups/${encodeURIComponent(groupMembersState.groupId)}/members`, {
      method: "PUT",
      body: JSON.stringify({ profile_ids: [...groupMembersState.selectedIds] }),
    });
    closeModal("groupMembersMask");
    toast(`已更新分组「${groupMembersState.groupName}」（共 ${res.profile_count} 个窗口）`);
    await refresh({ silent: true });
  } catch (err) {
    toast(err.message, true);
  } finally {
    btn.disabled = false;
  }
});
