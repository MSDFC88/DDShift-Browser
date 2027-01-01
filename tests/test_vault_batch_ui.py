"""密码保险箱「全选 / 批量删除」界面回归：静态标记 + node 桩 DOM 行为测试。"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = ROOT / "web"


def test_vault_page_has_batch_controls_markup():
    html = (WEB_DIR / "partials" / "pages" / "core.html").read_text(encoding="utf-8")
    start = html.index('id="page-vault"')
    end = html.index("</section>", start)
    section = html[start:end]

    assert 'id="vaultSelectAllBtn"' in section
    batch_tag = section.split('id="vaultBatchDeleteBtn"', 1)[1].split(">", 1)[0]
    assert "disabled" in batch_tag, "批量删除默认应是灰的（没勾选时不可点）"

    table = section[section.index('class="grid vault-table"'):]
    assert '<col style="width:32px">' in table.split("</colgroup>", 1)[0]
    assert '<th class="col-select"></th>' in table


HARNESS = r"""
const fs = require("fs");
const src = fs.readFileSync(process.argv[2], "utf8");
const start = src.indexOf("/* ---------------- Password Vault Controller ---------------- */");
if (start < 0) throw new Error("vault controller block not found");
const block = src.slice(start);

const els = new Map();
function makeEl(id) {
  return {
    id, value: "", textContent: "", innerHTML: "", disabled: false, style: {}, dataset: {}, _handlers: {},
    addEventListener(type, fn) { (this._handlers[type] = this._handlers[type] || []).push(fn); },
    replaceChildren() { this.innerHTML = ""; },
    closest() { return null; },
    querySelector() { return null; },
  };
}
globalThis.$ = (id) => { if (!els.has(id)) els.set(id, makeEl(id)); return els.get(id); };
globalThis.state = { page: "windows", profiles: [] };
globalThis.esc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
globalThis.icon = () => '<svg class="i"></svg>';
globalThis.setNavBadge = () => {};
globalThis.profileSeq = () => "1";
globalThis.brandIcon = () => "";
globalThis.openModal = () => {};
globalThis.closeModal = () => {};
globalThis.SOCIAL_META = {
  tiktok: { label: "TikTok", icon: "tiktok", color: "#000" },
  facebook: { label: "Facebook", icon: "facebook", color: "#1877F2" },
  gmail: { label: "Google", icon: "google", color: "#4285F4" },
  custom: { label: "其他", icon: "globe", color: "#64748b" },
};
const toasts = [];
globalThis.toast = (msg, isErr) => { toasts.push({ msg, err: Boolean(isErr) }); };
let confirmAnswer = true;
const confirms = [];
globalThis.askConfirm = async (opts) => { confirms.push(opts); return confirmAnswer; };
globalThis.window = { bareBrandMarkHtml: () => '<span class="mark"></span>' };
Object.defineProperty(globalThis, "navigator", { value: { clipboard: { writeText: async () => {} } }, configurable: true });

let items = [
  { id: "a", title: "TikTok A", platform: "tiktok", site_url: "https://www.tiktok.com", username: "user_a", has_password: true, profile_name: "BR05", profile_id: "p1", profile_status: "running" },
  { id: "b", title: "TikTok B", platform: "tiktok", site_url: "https://www.tiktok.com", username: "user_b", has_password: true },
  { id: "c", title: "Facebook C", platform: "facebook", site_url: "https://www.facebook.com", username: "user_c", has_password: false },
  { id: "d", title: "Gmail D", platform: "gmail", site_url: "https://mail.google.com", username: "user_d", has_password: true },
  { id: "e", title: "Other E", platform: "", site_url: "https://example.com", username: "user_e", has_password: true },
];
const calls = [];
const failDeleteIds = new Set();
globalThis.api = async (path, opts = {}) => {
  const method = (opts && opts.method) || "GET";
  calls.push(method + " " + path);
  if (method === "GET" && path.startsWith("/vault?")) return items.map((it) => ({ ...it }));
  const m = /^\/vault\/([^/]+)$/.exec(path);
  if (method === "DELETE" && m) {
    const id = decodeURIComponent(m[1]);
    if (failDeleteIds.has(id)) throw new Error("delete failed: " + id);
    items = items.filter((it) => it.id !== id);
    return { ok: true };
  }
  throw new Error("unexpected api call " + method + " " + path);
};

new Function(block)();

const rowsEl = $("vaultRows");
const countEl = $("vaultCount");
const selectAllBtn = $("vaultSelectAllBtn");
const batchDelBtn = $("vaultBatchDeleteBtn");
const platFilter = $("vaultPlatFilter");

async function fire(el, type, event) {
  for (const fn of (el._handlers[type] || [])) await fn(event);
}
function boxes(html) {
  return [...html.matchAll(/data-v-select="([^"]+)"([^>]*)>/g)].map((m) => ({ id: m[1], checked: /\bchecked\b/.test(m[2]) }));
}
function selectedRows(html) {
  return [...html.matchAll(/<tr class="selected">\s*<td class="col-select"><input type="checkbox" data-v-select="([^"]+)"/g)].map((m) => m[1]);
}
function selectEvent(id, checked) {
  return { target: { closest: (sel) => sel === "[data-v-select]" ? { dataset: { vSelect: id }, checked } : null } };
}

(async () => {
  const out = {};
  await window.loadVault();
  out.initial = {
    count: countEl.textContent,
    selectAll: selectAllBtn.textContent,
    selectAllDisabled: selectAllBtn.disabled,
    batchDisabled: batchDelBtn.disabled,
    boxIds: boxes(rowsEl.innerHTML).map((b) => b.id),
    checked: boxes(rowsEl.innerHTML).filter((b) => b.checked).map((b) => b.id),
    selectedRows: selectedRows(rowsEl.innerHTML),
  };

  await fire(rowsEl, "change", selectEvent("b", true));
  out.one = {
    count: countEl.textContent,
    selectAll: selectAllBtn.textContent,
    batchDisabled: batchDelBtn.disabled,
    checked: boxes(rowsEl.innerHTML).filter((b) => b.checked).map((b) => b.id),
    selectedRows: selectedRows(rowsEl.innerHTML),
  };

  confirmAnswer = false;
  calls.length = 0;
  await fire(batchDelBtn, "click", {});
  out.cancel = {
    confirmTitle: confirms[0] && confirms[0].title,
    confirmText: confirms[0] && confirms[0].text,
    confirmDanger: confirms[0] && confirms[0].danger,
    deletes: calls.filter((c) => c.startsWith("DELETE")),
    count: countEl.textContent,
    selectedRows: selectedRows(rowsEl.innerHTML),
  };

  confirmAnswer = true;
  calls.length = 0;
  toasts.length = 0;
  await fire(batchDelBtn, "click", {});
  out.deleted = {
    deletes: calls.filter((c) => c.startsWith("DELETE")),
    count: countEl.textContent,
    batchDisabled: batchDelBtn.disabled,
    toast: toasts.map((t) => t.msg),
    boxIds: boxes(rowsEl.innerHTML).map((b) => b.id),
    selectedRows: selectedRows(rowsEl.innerHTML),
  };

  await fire(selectAllBtn, "click", {});
  out.all = {
    count: countEl.textContent,
    selectAll: selectAllBtn.textContent,
    batchDisabled: batchDelBtn.disabled,
    checked: boxes(rowsEl.innerHTML).filter((b) => b.checked).map((b) => b.id),
    selectedRows: selectedRows(rowsEl.innerHTML),
  };

  await fire(selectAllBtn, "click", {});
  out.none = {
    count: countEl.textContent,
    selectAll: selectAllBtn.textContent,
    batchDisabled: batchDelBtn.disabled,
    checked: boxes(rowsEl.innerHTML).filter((b) => b.checked).map((b) => b.id),
  };

  await fire(selectAllBtn, "click", {});
  platFilter.value = "facebook";
  await fire(platFilter, "change", {});
  out.filtered = {
    count: countEl.textContent,
    selectAll: selectAllBtn.textContent,
    batchDisabled: batchDelBtn.disabled,
    boxIds: boxes(rowsEl.innerHTML).map((b) => b.id),
    checked: boxes(rowsEl.innerHTML).filter((b) => b.checked).map((b) => b.id),
  };
  platFilter.value = "";
  await fire(platFilter, "change", {});
  out.filterCleared = {
    count: countEl.textContent,
    checked: boxes(rowsEl.innerHTML).filter((b) => b.checked).map((b) => b.id),
  };

  // 全选 4 条，其中 d 删除失败：其余 3 条删掉，d 保留勾选，提示里带失败条数
  await fire(selectAllBtn, "click", {});
  failDeleteIds.add("d");
  calls.length = 0;
  toasts.length = 0;
  await fire(batchDelBtn, "click", {});
  out.partialFail = {
    deletes: calls.filter((c) => c.startsWith("DELETE")),
    count: countEl.textContent,
    batchDisabled: batchDelBtn.disabled,
    toast: toasts.map((t) => ({ msg: t.msg, err: t.err })),
    boxIds: boxes(rowsEl.innerHTML).map((b) => b.id),
    checked: boxes(rowsEl.innerHTML).filter((b) => b.checked).map((b) => b.id),
  };

  // 单条删除也会把勾选清掉
  failDeleteIds.delete("d");
  await fire(rowsEl, "click", { target: { closest: (sel) => sel === "[data-v-del]" ? { dataset: { vDel: "d" } } : null } });
  await new Promise((r) => setTimeout(r, 0));
  out.singleDelete = {
    count: countEl.textContent,
    boxIds: boxes(rowsEl.innerHTML).map((b) => b.id),
    batchDisabled: batchDelBtn.disabled,
  };

  console.log(JSON.stringify(out));
})().catch((err) => { console.error(err && err.stack || String(err)); process.exit(1); });
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required to execute JS regression checks")
def test_vault_select_all_and_batch_delete_behavior():
    script_path = WEB_DIR / "js" / "live-view.js"
    with tempfile.NamedTemporaryFile("w", suffix=".cjs", encoding="utf-8", delete=True) as tmp:
        tmp.write(HARNESS)
        tmp.flush()
        res = subprocess.run(["node", tmp.name, str(script_path)], capture_output=True, text=True, encoding="utf-8")
    assert res.returncode == 0, res.stderr
    data = json.loads(res.stdout)

    assert data["initial"] == {
        "count": "共 5 条",
        "selectAll": "全选",
        "selectAllDisabled": False,
        "batchDisabled": True,
        "boxIds": ["a", "b", "c", "d", "e"],
        "checked": [],
        "selectedRows": [],
    }

    assert data["one"] == {
        "count": "已选 1 条 / 共 5 条",
        "selectAll": "全选",
        "batchDisabled": False,
        "checked": ["b"],
        "selectedRows": ["b"],
    }

    cancel = data["cancel"]
    assert cancel["confirmTitle"] == "批量删除凭证"
    assert "1" in cancel["confirmText"] and "无法恢复" in cancel["confirmText"]
    assert cancel["confirmDanger"] is True
    assert cancel["deletes"] == []
    assert cancel["count"] == "已选 1 条 / 共 5 条"
    assert cancel["selectedRows"] == ["b"]

    deleted = data["deleted"]
    assert deleted["deletes"] == ["DELETE /vault/b"]
    assert deleted["count"] == "共 4 条"
    assert deleted["batchDisabled"] is True
    assert deleted["toast"] == ["已删除 1 条凭证"]
    assert deleted["boxIds"] == ["a", "c", "d", "e"]
    assert deleted["selectedRows"] == []

    assert data["all"] == {
        "count": "已选 4 条 / 共 4 条",
        "selectAll": "取消全选",
        "batchDisabled": False,
        "checked": ["a", "c", "d", "e"],
        "selectedRows": ["a", "c", "d", "e"],
    }

    assert data["none"] == {
        "count": "共 4 条",
        "selectAll": "全选",
        "batchDisabled": True,
        "checked": [],
    }

    assert data["filtered"] == {
        "count": "已选 1 条 / 共 1 条",
        "selectAll": "取消全选",
        "batchDisabled": False,
        "boxIds": ["c"],
        "checked": ["c"],
    }
    assert data["filterCleared"] == {"count": "已选 1 条 / 共 4 条", "checked": ["c"]}

    partial = data["partialFail"]
    assert sorted(partial["deletes"]) == ["DELETE /vault/a", "DELETE /vault/c", "DELETE /vault/d", "DELETE /vault/e"]
    assert partial["count"] == "已选 1 条 / 共 1 条"
    assert partial["batchDisabled"] is False
    assert partial["toast"] == [{"msg": "已删除 3 条凭证，1 条没删掉", "err": True}]
    assert partial["boxIds"] == ["d"]
    assert partial["checked"] == ["d"]

    assert data["singleDelete"] == {"count": "共 0 条", "boxIds": [], "batchDisabled": True}
