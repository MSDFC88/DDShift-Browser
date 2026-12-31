"""Chromium Native Translate isolated-world ``element.js`` renderer and language list."""

from __future__ import annotations

import json

from .. import config
from .config_cache import (
    VALID_DISPLAY_MODES,
    _facade,
    get_translate_config,
    get_translate_token,
    normalize_target_lang,
    verify_translate_token,
)


def native_translate_script_url(port: int | None = None, *, profile_id: str = "") -> str:
    cfg_mod = _facade("config", config)
    p = int(port or cfg_mod.PORT)
    tok = _facade("get_translate_token", get_translate_token)(profile_id)
    return f"http://127.0.0.1:{p}/api/v1/native-translate/element.js?tk={tok}"


def native_translate_security_origin(port: int | None = None) -> str:
    cfg_mod = _facade("config", config)
    p = int(port or cfg_mod.PORT)
    return f"http://127.0.0.1:{p}/"


CHROME_LANGUAGE_MAP: dict[str, str] = {
    "zh-CN": "Chinese (Simplified)",
    "zh-TW": "Chinese (Traditional)",
    "en": "English",
    "ja": "Japanese",
    "ko": "Korean",
    "es": "Spanish",
    "fr": "French",
    "de": "German",
    "ru": "Russian",
    "pt": "Portuguese",
    "it": "Italian",
    "vi": "Vietnamese",
    "th": "Thai",
    "id": "Indonesian",
    "ar": "Arabic",
    "nl": "Dutch",
    "pl": "Polish",
    "tr": "Turkish",
    "uk": "Ukrainian",
    "hi": "Hindi",
    "fa": "Persian",
    "ms": "Malay",
    "sv": "Swedish",
    "da": "Danish",
    "fi": "Finnish",
    "no": "Norwegian",
    "cs": "Czech",
    "ro": "Romanian",
    "hu": "Hungarian",
    "el": "Greek",
    "he": "Hebrew",
    "bg": "Bulgarian",
    "sk": "Slovak",
    "hr": "Croatian",
    "ca": "Catalan",
    "tl": "Filipino",
}


def render_chrome_language_list() -> dict[str, dict[str, str]]:
    """Return the exact `{"sl": ..., "tl": ...}` schema Chromium's TranslateLanguageList expects."""
    return {"sl": dict(CHROME_LANGUAGE_MAP), "tl": dict(CHROME_LANGUAGE_MAP)}


def render_native_element_js(
    *,
    display_mode: str = "",
    default_target_lang: str = "",
    bound_token: str = "",
    gateway_origin: str = "",
) -> str:
    """Return the JS library loaded by Chromium's `TranslateScript` in the Translate Isolated World.

    Implements the exact contract expected by Chromium's bundled
    `components/translate/core/browser/resources/translate.js` (`cr.googleTranslate`):
      - `google.translate.TranslateService(opts)` returning:
        `isAvailable()`, `getDetectedLanguage()`, `translatePage(src, dst, onProgress)`, `restore()`
      - invokes `cr.googleTranslate.onTranslateElementLoad()` once defined.
    """
    cfg_mod = _facade("config", config)
    cfg = _facade("get_translate_config", get_translate_config)()
    eff_mode = display_mode if display_mode in VALID_DISPLAY_MODES else cfg["display_mode"]
    eff_target = normalize_target_lang(default_target_lang or cfg["target_lang"])
    verify_fn = _facade("verify_translate_token", verify_translate_token)
    clean_tok = str(bound_token or "").strip() if verify_fn(bound_token) else ""
    clean_origin = str(gateway_origin or "").strip().rstrip("/")
    cfg_json = json.dumps(
        {
            "displayMode": eff_mode,
            "defaultTarget": eff_target,
            "token": clean_tok,
            "origin": clean_origin,
        },
        ensure_ascii=False,
    )

    return f"""(function() {{
  'use strict';
  const DDSHIFT_TR_CFG = {cfg_json};
  const SKIP_TAGS = new Set([
    'SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'TEXTAREA', 'INPUT', 'SELECT',
    'OPTION', 'CODE', 'PRE', 'KBD', 'SAMP', 'SVG', 'MATH', 'CANVAS', 'IFRAME'
  ]);
  const SKIP_TEXT_RE = /^\\s*(?:[\\d\\s.,:;!?/%+\\-—–•·$€£¥₹@#&*()\\[\\]{{}}<>|\\\\/~^`'"=]+|https?:\\/\\/\\S+|www\\.\\S+)\\s*$/;
  const biElements = new WeakSet();
  const BI_SPAN_STYLE =
    'display:inline;margin-left:0.35em;padding:0.04em 0.32em;border-radius:4px;' +
    'background:rgba(59,130,246,0.08);border-left:2px solid rgba(59,130,246,0.45);' +
    'color:inherit;font-size:0.94em;opacity:0.92;';

  function isAlreadyTargetLang(txt, dst) {{
    if (!dst || !txt) return false;
    const low = String(dst).toLowerCase();
    if (low.startsWith('zh')) {{
      const cjk = (txt.match(/[\\u4e00-\\u9fff]/g) || []).length;
      const letters = (txt.match(/[\\p{{L}}]/gu) || []).length;
      return letters > 0 && (cjk / letters) >= 0.72;
    }}
    return false;
  }}

  function isSkippedElement(el) {{
    let cur = el;
    while (cur && cur.nodeType === 1) {{
      const tag = cur.tagName;
      if (tag === 'HTML' || tag === 'BODY') break;
      if (SKIP_TAGS.has(tag)) return true;
      if (cur.isContentEditable) return true;
      if (cur.getAttribute && cur.getAttribute('contenteditable') === 'true') return true;
      if (biElements.has(cur)) return true;
      // Honor translate="no" / .notranslate only on small leaf elements (brand badges, handles),
      // NOT on full-page SPA roots like <html translate="no"> or <div id="__next" translate="no"> (e.g. Grok/ChatGPT).
      const hasNoTr = (cur.getAttribute && cur.getAttribute('translate') === 'no')
        || (cur.classList && cur.classList.contains('notranslate'));
      if (hasNoTr) {{
        const isContainer = tag === 'DIV' || tag === 'MAIN' || tag === 'SECTION' || tag === 'ARTICLE' || tag === 'FORM';
        if (!isContainer || (cur.textContent || '').length < 80) return true;
      }}
      cur = cur.parentElement;
    }}
    try {{
      const cs = window.getComputedStyle(el);
      if (cs && (cs.display === 'none' || cs.visibility === 'hidden')) return true;
    }} catch (_) {{}}
    return false;
  }}

  function createService(opts) {{
    const apiKey = DDSHIFT_TR_CFG.token || ((opts && opts.key) ? String(opts.key) : '');
    const originBase = DDSHIFT_TR_CFG.origin
      || ((typeof securityOrigin === 'string' && securityOrigin)
        ? securityOrigin.replace(/\\/+$/, '')
        : 'http://127.0.0.1:{int(cfg_mod.PORT)}');
    const endpoint = originBase + '/api/v1/native-translate/batch';

    let active = false;
    let detectedLang = 'und';
    let currentSrc = 'auto';
    let currentDst = DDSHIFT_TR_CFG.defaultTarget || 'zh-CN';
    let origTitle = null;
    let activeAbort = null;
    let io = null;
    let mo = null;
    let flushTimer = null;
    let firstProgressSent = false;
    let progressCb = null;

    const translatedNodes = new Map(); // Text -> {{ orig, biEl }}
    const observedEls = new WeakSet();
    const pendingNodes = new Set();

    function cleanupObservers() {{
      if (flushTimer) {{ clearTimeout(flushTimer); flushTimer = null; }}
      if (io) {{ try {{ io.disconnect(); }} catch (_) {{}} io = null; }}
      if (mo) {{ try {{ mo.disconnect(); }} catch (_) {{}} mo = null; }}
      if (activeAbort) {{ try {{ activeAbort.abort(); }} catch (_) {{}} activeAbort = null; }}
      pendingNodes.clear();
    }}

    function restoreAll() {{
      active = false;
      cleanupObservers();
      for (const [node, rec] of translatedNodes.entries()) {{
        try {{
          if (rec.biEl && rec.biEl.parentNode) rec.biEl.remove();
          if (node.isConnected && rec.orig !== undefined) node.nodeValue = rec.orig;
        }} catch (_) {{}}
      }}
      translatedNodes.clear();
      if (origTitle !== null) {{
        try {{ document.title = origTitle; }} catch (_) {{}}
        origTitle = null;
      }}
    }}

    function collectTextNodes(root) {{
      const nodes = [];
      if (!root) return nodes;
      const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {{
        acceptNode(n) {{
          if (translatedNodes.has(n)) return NodeFilter.FILTER_REJECT;
          const v = n.nodeValue || '';
          const trimmed = v.trim();
          if (trimmed.length < 2 || SKIP_TEXT_RE.test(trimmed)) return NodeFilter.FILTER_REJECT;
          const p = n.parentElement;
          if (!p || isSkippedElement(p)) return NodeFilter.FILTER_REJECT;
          return NodeFilter.FILTER_ACCEPT;
        }}
      }});
      let cur;
      while ((cur = walker.nextNode())) nodes.push(cur);
      return nodes;
    }}

    function applyTranslation(node, translatedText) {{
      if (!active || !node.isConnected || translatedNodes.has(node)) return;
      const orig = node.nodeValue || '';
      const trimmed = orig.trim();
      if (!translatedText || translatedText.trim() === trimmed) return;
      if (DDSHIFT_TR_CFG.displayMode === 'bilingual') {{
        const span = document.createElement('span');
        biElements.add(span);
        span.style.cssText = BI_SPAN_STYLE;
        span.setAttribute('translate', 'no');
        span.textContent = translatedText.trim();
        try {{
          node.parentNode.insertBefore(span, node.nextSibling);
          translatedNodes.set(node, {{ orig, biEl: span }});
        }} catch (_) {{}}
      }} else {{
        const lead = orig.match(/^\\s*/)[0];
        const trail = orig.match(/\\s*$/)[0];
        translatedNodes.set(node, {{ orig, biEl: null }});
        node.nodeValue = lead + translatedText.trim() + trail;
      }}
    }}

    async function sendBatch(items) {{
      if (!active || !items.length) return true;
      const ctrl = activeAbort;
      const texts = items.map((it) => it.text);
      const reqHeaders = {{
        'Content-Type': 'application/json;charset=UTF-8',
      }};
      if (apiKey) {{
        reqHeaders['X-DDShift-Translate-Key'] = apiKey;
      }}
      const resp = await fetch(endpoint, {{
        method: 'POST',
        headers: reqHeaders,
        body: JSON.stringify({{
          texts,
          source_lang: currentSrc,
          target_lang: currentDst,
        }}),
        signal: ctrl ? ctrl.signal : undefined,
      }});
      if (!resp.ok) {{
        throw new Error('HTTP ' + resp.status);
      }}
      const json = await resp.json();
      const data = json && json.data ? json.data : json;
      if (data && data.detected_lang && detectedLang === 'und') {{
        detectedLang = String(data.detected_lang);
      }}
      const arr = (data && Array.isArray(data.translations)) ? data.translations : [];
      for (let i = 0; i < items.length; i++) {{
        const tr = arr[i];
        if (typeof tr === 'string' && tr) {{
          if (items[i].isTitle) {{
            if (active && origTitle !== null) document.title = tr;
          }} else {{
            applyTranslation(items[i].node, tr);
          }}
        }}
      }}
      return true;
    }}

    async function flushPending() {{
      flushTimer = null;
      if (!active || !pendingNodes.size) return;
      const batch = [];
      for (const item of pendingNodes) {{
        if (item.isTitle || (item.node && item.node.isConnected && !translatedNodes.has(item.node))) {{
          batch.push(item);
        }}
        pendingNodes.delete(item);
        if (batch.length >= 45) break;
      }}
      if (pendingNodes.size > 0 && active) {{
        flushTimer = setTimeout(flushPending, 40);
      }}
      if (!batch.length) return;
      try {{
        await sendBatch(batch);
        if (active && progressCb && !firstProgressSent) {{
          firstProgressSent = true;
          try {{ progressCb(100, true, 0); }} catch (_) {{}}
        }}
      }} catch (err) {{
        if (!active || (err && err.name === 'AbortError')) return;
        if (progressCb && !firstProgressSent) {{
          firstProgressSent = true;
          try {{ progressCb(0, true, 1); }} catch (_) {{}}
        }}
      }}
    }}

    function queueNodes(nodes) {{
      if (!active || !nodes.length) return;
      for (const n of nodes) {{
        if (translatedNodes.has(n)) continue;
        const txt = (n.nodeValue || '').trim();
        if (txt.length >= 2 && !SKIP_TEXT_RE.test(txt) && !isAlreadyTargetLang(txt, currentDst)) {{
          pendingNodes.add({{ node: n, text: txt, isTitle: false }});
        }}
      }}
      if (!flushTimer && pendingNodes.size > 0) {{
        flushTimer = setTimeout(flushPending, 35);
      }}
    }}

    function observeRoot(root) {{
      const allNodes = collectTextNodes(root);
      if (!allNodes.length) {{
        if (active && progressCb && !firstProgressSent) {{
          firstProgressSent = true;
          try {{ progressCb(100, true, 0); }} catch (_) {{}}
        }}
        return;
      }}
      const vh = window.innerHeight || 900;
      const immediate = [];
      const deferred = [];
      for (const n of allNodes) {{
        const p = n.parentElement;
        if (!p) continue;
        const rect = p.getBoundingClientRect();
        if (rect.height === 0 && rect.width === 0) continue;
        if (rect.top <= vh + 400 && rect.bottom >= -200) {{
          immediate.push(n);
        }} else {{
          deferred.push(n);
        }}
      }}
      if (immediate.length) {{
        queueNodes(immediate);
      }} else if (deferred.length) {{
        queueNodes(deferred.slice(0, 40));
      }} else if (active && progressCb && !firstProgressSent) {{
        firstProgressSent = true;
        try {{ progressCb(100, true, 0); }} catch (_) {{}}
      }}
      if (io && deferred.length) {{
        for (const n of deferred) {{
          const p = n.parentElement;
          if (p && !observedEls.has(p)) {{
            observedEls.add(p);
            io.observe(p);
          }}
        }}
      }}
    }}

    return {{
      isAvailable() {{ return true; }},
      getDetectedLanguage() {{ return detectedLang; }},
      translatePage(sourceLang, targetLang, onProgress) {{
        restoreAll();
        active = true;
        firstProgressSent = false;
        detectedLang = (sourceLang && sourceLang !== 'auto') ? String(sourceLang) : 'und';
        currentSrc = sourceLang ? String(sourceLang) : 'auto';
        currentDst = targetLang ? String(targetLang) : (DDSHIFT_TR_CFG.defaultTarget || 'zh-CN');
        progressCb = (typeof onProgress === 'function') ? onProgress : null;
        activeAbort = new AbortController();

        if (document.title && document.title.trim().length >= 2 && !SKIP_TEXT_RE.test(document.title)) {{
          origTitle = document.title;
          pendingNodes.add({{ isTitle: true, text: document.title.trim() }});
        }}

        if (typeof IntersectionObserver === 'function') {{
          io = new IntersectionObserver((entries) => {{
            if (!active) return;
            const visibleNodes = [];
            for (const entry of entries) {{
              if (!entry.isIntersecting) continue;
              io.unobserve(entry.target);
              const found = collectTextNodes(entry.target);
              for (const n of found) visibleNodes.push(n);
            }}
            if (visibleNodes.length) queueNodes(visibleNodes);
          }}, {{ rootMargin: '360px 0px' }});
        }}

        observeRoot(document.body || document.documentElement);

        if (typeof MutationObserver === 'function' && document.body) {{
          let mutPending = [];
          let mutTimer = null;
          mo = new MutationObserver((records) => {{
            if (!active) return;
            for (const r of records) {{
              for (const added of r.addedNodes) {{
                if (added.nodeType === 1 || added.nodeType === 3) mutPending.push(added);
              }}
            }}
            if (mutPending.length && !mutTimer) {{
              mutTimer = setTimeout(() => {{
                mutTimer = null;
                if (!active) return;
                const snap = mutPending.splice(0, 60);
                for (const item of snap) {{
                  if (!item.isConnected) continue;
                  if (item.nodeType === 3) {{
                    if (!translatedNodes.has(item) && item.parentElement && !isSkippedElement(item.parentElement)) {{
                      queueNodes([item]);
                    }}
                  }} else if (!isSkippedElement(item)) {{
                    observeRoot(item);
                  }}
                }}
              }}, 260);
            }}
          }});
          mo.observe(document.body, {{ childList: true, subtree: true }});
        }}
      }},
      restore() {{
        restoreAll();
      }},
    }};
  }}

  window.google = window.google || {{}};
  window.google.translate = window.google.translate || {{}};
  window.google.translate.TranslateService = createService;

  if (window.cr && window.cr.googleTranslate && typeof window.cr.googleTranslate.onTranslateElementLoad === 'function') {{
    window.cr.googleTranslate.onTranslateElementLoad();
  }}
}})();
"""
