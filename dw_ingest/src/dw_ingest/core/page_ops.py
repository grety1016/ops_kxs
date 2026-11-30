"""页面交互：弹层感知的元素定位与点击。

这部分是从旧脚本里保留的核心能力，删掉了 dump/probe 等排查辅助。
要点（都是踩过坑总结出来的，不要随意简化）：

1. 弹层优先：指标下拉面板里的「全选」和维度条上的「全选」长得一模一样，
   必须先确认弹层开着，再在弹层内部找，否则必然点错。
2. 唯一命中优先：`span.mtd-checkbox-inner` 页面上有上百个，盲取第一个必错；
   精确的 css 路径通常只命中 1 个，比坐标可信。
3. 勾选状态校验：视觉层 span 和隐藏 input 是两层，点错层看起来点了其实没勾上，
   所以点完要读真实状态，不一致就换方式补点。
4. 不重复点：已经是目标状态就跳过，否则第二次回放会把已勾选的又取消掉。
"""

import re
import time

BUSY_JS = """
() => {
  const vis = el => {
    if (!el) return false;
    const r = el.getBoundingClientRect(), cs = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && cs.display !== 'none'
           && cs.visibility !== 'hidden' && cs.opacity !== '0';
  };
  const masks = ['.mtd-loading-mask', '[class*="loading-mask"]', '[class*="spin-dot"]',
                 '[class*="loading"] .mtd-spinner', '.mtd-spin-spinning', '[class*="skeleton"]'];
  for (const s of masks) {
    for (const el of document.querySelectorAll(s)) if (vis(el)) return s;
  }
  for (const el of document.querySelectorAll('div,span,p,button')) {
    if (el.children.length > 2) continue;
    const t = (el.innerText || '').trim();
    if (t && t.length <= 8 && /查询中|加载中|正在查询|正在加载|请稍候|数据加载/.test(t) && vis(el)) {
      return 'text:' + t;
    }
  }
  return '';
}
"""

CTRL_STATE_JS = """
el => {
  const lab = (el.closest && el.closest('label')) || el;
  const cls = String(lab.className || '');
  if (/mtd-checkbox|mtd-radio/.test(cls)) {
    if (/mtd-checkbox-indeterminate|mtd-radio-indeterminate/.test(cls)) return false;
    if (/mtd-checkbox-checked|mtd-radio-checked/.test(cls)) return true;
    const icon = lab.querySelector('i.mtdicon-check-thick');
    if (icon) {
      const st = window.getComputedStyle(icon);
      return st.display !== 'none' && st.visibility !== 'hidden';
    }
    return false;
  }
  const pick = n => n ? n.querySelector('input[type=checkbox],input[type=radio]') : null;
  let c = null;
  if (el.matches && el.matches('input[type=checkbox],input[type=radio]')) c = el;
  if (!c && el.closest) c = pick(el.closest('label'));
  if (!c && el.parentElement) c = pick(el.parentElement);
  return c ? !!c.checked : null;
}
"""

DESCRIBE_JS = """
el => {
  const b = el.getBoundingClientRect();
  const lab = (el.closest && el.closest('label')) || el;
  const lt = ((lab.innerText || '') + '').replace(/\\s+/g, ' ').trim().slice(0, 16);
  return el.tagName.toLowerCase() + '.' + String(el.className || '').split(/\\s+/)[0]
    + ' box=(' + Math.round(b.x) + ',' + Math.round(b.y) + ',' + Math.round(b.width) + ',' + Math.round(b.height) + ')'
    + ' label="' + lt + '"';
}
"""

PANEL_SEL = (
    "div.mtd-virtual-list, div.picker-body, div.mtd-modal-wrapper, "
    "div.mtd-popper, div.mtd-picker-popover, div.mtd-picker-panel, "
    "div[class*='picker-panel']"
)
PANEL_HINT = ("mtd-virtual-list", "picker-body", "mtd-modal", "mtd-popper",
              "picker-panel", "mtd-picker-popover", "mtd-picker-panel")

SEL_CONFIRM = "button:has-text('确定')"
TOOLBAR_HOVER_SELS = ("[class*='table']", "[class*='grid-item-content']", ".vgl-item")


def page_of(scope):
    """scope 可能是 Page 也可能是 Frame；返回它所属的 Page。"""
    return getattr(scope, "page", scope)


def step_needs_panel(target) -> bool:
    if (target or {}).get("needs_panel"):
        return True
    low = " ".join((target or {}).get("selectors") or []).lower()
    return any(k in low for k in PANEL_HINT)


def visible_panels(scope) -> list:
    out = []
    try:
        loc = scope.locator(PANEL_SEL)
        n = loc.count()
    except Exception:
        return out
    for i in range(min(n, 20)):
        try:
            el = loc.nth(i)
            if el.is_visible():
                out.append(el)
        except Exception:
            continue
    return out


def suffix_selectors(sel: str) -> list[str]:
    """把录制的长路径拆成若干尾巴，用于在弹层内部再找一次。"""
    parts = [p.strip() for p in sel.split(">")]
    tails = [" > ".join(parts[i:]) for i in range(len(parts)) if len(parts) - i >= 2]
    bare = [re.sub(r":nth-of-type\(\d+\)", "", t) for t in tails]
    return list(dict.fromkeys(tails + bare))


def busy_kind(scope) -> str:
    try:
        return scope.evaluate(BUSY_JS) or ""
    except Exception:
        return ""


def wait_ready(scope, timeout_s: int = 120, quiet_s: float = 1.0, grace_s: float = 1.3) -> bool:
    """等「查询中」消失并稳定 quiet_s 秒。勾选/查询后提示通常滞后约 1 秒才出现。"""
    page = page_of(scope)
    if grace_s:
        time.sleep(grace_s)
    busy = busy_kind(scope) or busy_kind(page)
    if not busy:
        return True
    t0 = time.time()
    calm = None
    while time.time() - t0 < timeout_s:
        cur = busy_kind(scope) or busy_kind(page)
        if not cur:
            if calm is None:
                calm = time.time()
            elif time.time() - calm >= quiet_s:
                return True
        else:
            calm = None
        time.sleep(0.4)
    return False


def ctrl_state(loc):
    try:
        return loc.evaluate(CTRL_STATE_JS)
    except Exception:
        return None


def describe(loc) -> str:
    try:
        return loc.evaluate(DESCRIBE_JS)
    except Exception:
        return "?"


def _dist(el, pt) -> float | None:
    try:
        b = el.bounding_box()
    except Exception:
        b = None
    if not b or not pt:
        return None
    if b["x"] <= pt[0] <= b["x"] + b["width"] and b["y"] <= pt[1] <= b["y"] + b["height"]:
        return 0
    cx, cy = b["x"] + b["width"] / 2, b["y"] + b["height"] / 2
    return abs(cx - pt[0]) + abs(cy - pt[1])


def _find_visible_label(scope, text, pt, radius=120, require_pop=True):
    """按 label 文字找目标（如「全选」）：优先带弹层特征的，其次离录制点近的。"""
    if not text:
        return None
    try:
        idxs = scope.evaluate(
            """(text) => {
              const POP = '[class*="popover"],[class*="picker-panel"],'
                + '[class*="dropdown"],[class*="virtual-list"],[class*="modal"]';
              const out = [];
              document.querySelectorAll('label').forEach((lab, i) => {
                const t = ((lab.innerText || '') + '').replace(/\\s+/g, ' ').trim();
                if (!t.includes(text)) return;
                const r = lab.getBoundingClientRect();
                if (r.width < 2 || r.height < 2) return;
                out.push({i, pop: !!(lab.closest && lab.closest(POP))});
              });
              return out.slice(0, 30);
            }""", text)
    except Exception:
        return None

    cands = []
    for c in (idxs or [])[:30]:
        try:
            el = scope.locator("label").nth(c["i"])
            if not el.is_visible():
                continue
            b = el.bounding_box() or {}
            if not b.get("width"):
                continue
            d = _dist(el, pt) if pt else 10 ** 9
            if d is None:
                d = 10 ** 9
            cands.append((bool(c.get("pop")), d, el))
        except Exception:
            continue
    pops = sorted([c for c in cands if c[0]], key=lambda x: x[1])
    if pops:
        return pops[0][2]
    if require_pop:
        return None
    plain = sorted([c for c in cands if not c[0]], key=lambda x: x[1])
    if plain and plain[0][1] <= radius:
        return plain[0][2]
    return None


def resolve_full(scope, target):
    """按候选选择器找元素，返回 (locator, 定位方式)。

    定位方式 panel/unique 才可信；coord/idx/first 可能命中同款元素。
    """
    sels = (target or {}).get("selectors") or []
    pt = (target or {}).get("pt")
    idx = (target or {}).get("idx")
    uniques, multis = [], []

    for order, sel in enumerate(sels):
        try:
            loc = scope.locator(sel)
            n = loc.count()
        except Exception:
            continue
        if n == 0:
            continue
        if n == 1:
            try:
                el = loc.first
                if el.is_visible():
                    uniques.append((order, el))
            except Exception:
                continue
            continue
        vis = []
        for i in range(min(n, 80)):
            try:
                el = loc.nth(i)
                if el.is_visible():
                    vis.append((i, el))
            except Exception:
                continue
        if vis:
            multis.append((order, vis))

    if step_needs_panel(target):
        for panel in reversed(visible_panels(scope)):
            best = None
            for sel in sels:
                for suf in suffix_selectors(sel):
                    try:
                        cand = panel.locator(suf)
                        n = cand.count()
                    except Exception:
                        continue
                    vis = []
                    for i in range(min(n, 12)):
                        try:
                            el = cand.nth(i)
                            if el.is_visible():
                                vis.append(el)
                        except Exception:
                            continue
                    if not vis or len(vis) > 3:
                        continue
                    score = (len(vis), -len(suf))
                    if best is None or score < best[0]:
                        best = (score, vis[0])
                    if len(vis) == 1:
                        break
                if best and best[0][0] == 1:
                    break
            if best:
                return best[1], "panel"
            if pt:
                for sel in sels:
                    try:
                        cand = panel.locator(sel)
                        n = cand.count()
                    except Exception:
                        continue
                    for i in range(min(n, 30)):
                        try:
                            el = cand.nth(i)
                            if not el.is_visible():
                                continue
                        except Exception:
                            continue
                        if _dist(el, pt) == 0:
                            return el, "panel"
        hit = _find_visible_label(scope, (target or {}).get("label_text") or "", pt, 120, True)
        if hit is not None:
            return hit, "panel-text"

    if pt:
        for _order, el in uniques:
            d = _dist(el, pt)
            if d is not None and d <= 30:
                return el, "unique"
    elif uniques:
        return uniques[0][1], "unique"

    if pt:
        for _order, el in uniques:
            d = _dist(el, pt)
            if d is not None and d <= 300:
                return el, "unique"

    if pt:
        best, best_d = None, None
        for _order, vis in multis:
            for _i, el in vis:
                d = _dist(el, pt)
                if d is None:
                    continue
                if best_d is None or d < best_d:
                    best, best_d = el, d
        if best is not None and best_d is not None and best_d <= 60:
            return best, "coord"

    if uniques:
        return uniques[0][1], "unique"

    if idx is not None:
        for _order, vis in multis:
            for i, el in vis:
                if i == idx:
                    return el, "idx"

    if multis:
        return multis[0][1][0][1], "first"
    return None, "none"


def ensure_panel(scope, target) -> bool:
    """目标只在弹层里时确认弹层开着；没开就尝试点触发器重新打开。"""
    lt = (target or {}).get("label_text") or ""
    pt = (target or {}).get("pt") or [0, 0]

    def opened() -> bool:
        if _find_visible_label(scope, lt, pt, 200, True) is not None:
            return True
        return bool(visible_panels(scope))

    if opened():
        return True
    page = page_of(scope)
    for _ in range(3):
        try:
            page.wait_for_timeout(500)
        except Exception:
            time.sleep(0.5)
        if opened():
            return True

    for sel in ("button.mtd-picker-selection", "div.mtd-picker", ".mtd-picker-small"):
        try:
            loc = scope.locator(sel)
            n = loc.count()
        except Exception:
            continue
        cands = []
        for i in range(min(n, 10)):
            try:
                el = loc.nth(i)
                if not el.is_visible():
                    continue
                b = el.bounding_box() or {}
                cx = (b.get("x") or 0) + (b.get("width") or 0) / 2
                cy = (b.get("y") or 0) + (b.get("height") or 0) / 2
                cands.append((abs(cx - pt[0]) + abs(cy - pt[1]), el))
            except Exception:
                continue
        for _, el in sorted(cands, key=lambda x: x[0])[:2]:
            try:
                el.click(timeout=3000)
            except Exception:
                continue
            try:
                page.wait_for_timeout(900)
            except Exception:
                time.sleep(0.9)
            if opened():
                return True
    return False


def _verify_check(scope, loc, target) -> None:
    """点完核对勾选状态；不一致就换方式补点（视觉层 / 完整鼠标事件 / 隐藏 input）。"""
    want = (target or {}).get("expect_checked")
    if want is None or loc is None:
        return
    got = ctrl_state(loc)
    if got is None or got == want:
        return

    fixes = (
        "el => { const l = el.closest('label'); if (l) l.click(); }",
        """el => {
          const lab = (el.closest && el.closest('label')) || el;
          const inner = lab.querySelector('.mtd-checkbox-inner,.mtd-radio-inner') || lab;
          for (const k of ['mouseover','mousedown','mouseup','click']) {
            inner.dispatchEvent(new MouseEvent(k, {bubbles: true, cancelable: true, view: window}));
          }
        }""",
        "el => { const pick = n => n ? n.querySelector('input[type=checkbox],input[type=radio]') : null;"
        " const c = el.matches('input[type=checkbox],input[type=radio]') ? el"
        " : (pick(el.closest('label')) || pick(el.parentElement)); if (c) c.click(); }",
        "el => el.click()",
    )
    for js in fixes:
        try:
            loc.evaluate(js)
        except Exception:
            continue
        try:
            page_of(scope).wait_for_timeout(350)
        except Exception:
            time.sleep(0.35)
        if ctrl_state(loc) == want:
            return

    lt = (target or {}).get("label_text") or ""
    if lt and _fix_by_label_text(scope, target, want):
        return


def _fix_by_label_text(scope, target, want) -> bool:
    """按 label 文字重新定位并点击内部真实控件。"""
    lt = (target or {}).get("label_text")
    if not lt:
        return False
    pt = (target or {}).get("pt")
    try:
        locs = scope.locator(f'label:has-text("{lt}")')
        n = locs.count()
    except Exception:
        return False
    cands = []
    for i in range(min(n, 40)):
        el = locs.nth(i)
        try:
            if not el.is_visible():
                continue
            b = el.bounding_box()
        except Exception:
            continue
        cands.append((el, b))
    if not cands:
        return False
    if pt:
        cands.sort(key=lambda t: _dist(t[0], pt) or 10 ** 9)
    for el, _ in cands[:3]:
        try:
            inner = el.locator(".mtd-checkbox-inner,.mtd-radio-inner").first
            inner.click(timeout=2500, force=True)
        except Exception:
            try:
                el.click(timeout=2000, force=True)
            except Exception:
                continue
        try:
            page_of(scope).wait_for_timeout(350)
        except Exception:
            time.sleep(0.35)
        if ctrl_state(el) == want:
            return True
    return False


def _click_pos(loc, target):
    """把录制时点在元素内的相对位置换算成 Playwright 的 position 参数。"""
    rx, ry = (target or {}).get("rx"), (target or {}).get("ry")
    if rx is None or ry is None:
        return None
    try:
        box = loc.bounding_box()
        if not box or not box.get("width") or not box.get("height"):
            return None
        x = min(max(1.0, rx * box["width"]), box["width"] - 1)
        y = min(max(1.0, ry * box["height"]), box["height"] - 1)
        return {"x": x, "y": y}
    except Exception:
        return None


def smart_click(scope, target) -> bool:
    page = page_of(scope)
    need_panel = step_needs_panel(target)
    if need_panel and (target or {}).get("label_text") and not ensure_panel(scope, target):
        raise RuntimeError("目标在弹层里，但弹层打不开（触发器点了也没反应），请重新录制该步骤")

    loc, how = resolve_full(scope, target)
    want = (target or {}).get("expect_checked")

    if loc is not None and want is not None:
        if need_panel and how not in ("panel", "panel-text", "unique"):
            raise RuntimeError(
                f"目标在弹层里，但只在页面上找到同款元素（{how}）：{describe(loc)}"
            )
        cur = ctrl_state(loc)
        same = True
        lt = (target or {}).get("label_text") or ""
        if lt:
            try:
                txt = loc.evaluate(
                    "el => { const l = el.closest('label');"
                    " return (l ? l.innerText : el.innerText) || ''; }")
                same = lt.strip() and lt.strip() in (txt or "")
            except Exception:
                same = True
        if cur is not None and cur == want and same and how in ("unique", "panel", "panel-text"):
            return True

    if loc is not None:
        try:
            loc.scroll_into_view_if_needed(timeout=2000)
        except Exception:
            pass
        pos = _click_pos(loc, target)
        try:
            loc.hover(timeout=1500)
        except Exception:
            pass
        for kwargs in ({"position": pos} if pos else {},
                       {"force": True, **({"position": pos} if pos else {})}):
            try:
                loc.click(timeout=4000, **kwargs)
                _verify_check(scope, loc, target)
                return True
            except Exception:
                continue
        try:
            loc.evaluate("el => el.click()")
            _verify_check(scope, loc, target)
            return True
        except Exception:
            pass

    pt = (target or {}).get("pt")
    if pt:
        inside = True
        try:
            vp = page.viewport_size or {}
            if vp.get("width") and vp.get("height"):
                inside = 0 <= float(pt[0]) <= vp["width"] and 0 <= float(pt[1]) <= vp["height"]
        except Exception:
            pass
        if inside:
            try:
                page.mouse.click(float(pt[0]), float(pt[1]))
                return True
            except Exception:
                pass
        for sel in ((target or {}).get("selectors") or [])[:5]:
            try:
                el = scope.locator(sel).first
                el.evaluate("el => el.click()")
                _verify_check(scope, el, target)
                return True
            except Exception:
                continue

    raise RuntimeError(f"回放找不到元素：{(target or {}).get('selectors')}（录制坐标 {pt}）")


def smart_fill(scope, target, value) -> None:
    loc, _ = resolve_full(scope, target)
    if loc is None:
        raise RuntimeError(f"回放找不到输入框：{(target or {}).get('selectors')}")
    try:
        loc.click(timeout=3000)
    except Exception:
        pass
    try:
        loc.fill(value, timeout=3000)
    except Exception:
        loc.evaluate(
            "(el, v) => { el.value = v;"
            " el.dispatchEvent(new Event('input', {bubbles: true}));"
            " el.dispatchEvent(new Event('change', {bubbles: true})); }", value)


def modal_visible(scope) -> bool:
    for sel in (SEL_CONFIRM, "text=保存数据"):
        try:
            loc = scope.locator(sel).first
            if loc.count() and loc.is_visible():
                return True
        except Exception:
            continue
    return False


def any_modal_visible(page) -> bool:
    try:
        scopes = list(page.frames) or [page]
    except Exception:
        scopes = [page]
    return any(modal_visible(s) for s in scopes)


def click_in_modal(page, text) -> bool:
    """弹窗内容常 teleport 到 body，录制坐标容易点偏，所以按文字点。"""
    try:
        scopes = list(page.frames) or [page]
    except Exception:
        scopes = [page]
    for scope in scopes:
        for root_sel in ("[class*='modal']", "[class*='dialog']", "[class*='popper']"):
            try:
                root = scope.locator(root_sel)
                if root.count() == 0:
                    continue
                loc = root.first.get_by_text(text, exact=True)
                for i in range(min(loc.count(), 5)):
                    el = loc.nth(i)
                    if el.is_visible():
                        el.click(timeout=3000)
                        return True
            except Exception:
                continue
        try:
            loc = scope.get_by_text(text, exact=True)
            for i in range(min(loc.count(), 6)):
                el = loc.nth(i)
                if el.is_visible():
                    el.click(timeout=3000)
                    return True
        except Exception:
            pass
    return False


def is_download_icon(target, label: str = "") -> bool:
    cls = (target or {}).get("cls") or ""
    txt = " ".join([label or "", (target or {}).get("text") or "",
                    (target or {}).get("title") or "", (target or {}).get("aria") or ""])
    return "xiazai" in cls.lower() or ("下载" in txt and "icon" in cls.lower())


def icon_present(scope) -> bool:
    try:
        loc = scope.locator("[class*='xiazai']")
        for i in range(min(loc.count(), 6)):
            if loc.nth(i).is_visible():
                return True
    except Exception:
        pass
    return False


def reveal_table_toolbar(scope) -> bool:
    """工具栏是悬停才渲染的；不悬停时 DOM 里压根没有下载图标。"""
    for sel in TOOLBAR_HOVER_SELS:
        try:
            loc = scope.locator(sel)
            n = loc.count()
        except Exception:
            continue
        for i in range(min(n, 4)):
            el = loc.nth(i)
            try:
                if not el.is_visible():
                    continue
                box = el.bounding_box()
                if not box or box["width"] < 300 or box["height"] < 100:
                    continue
                el.hover(timeout=3000)
                scope.wait_for_timeout(700)
                if icon_present(scope):
                    return True
            except Exception:
                continue
    return False


def wait_modal(page, sec: int = 10) -> bool:
    deadline = time.time() + sec
    while time.time() < deadline:
        if any_modal_visible(page):
            return True
        time.sleep(0.4)
    return False


def open_download_modal(scope, target) -> bool:
    """点下载图标并确认弹窗真的出现；没出现就等刷新+悬停后重试。"""
    page = page_of(scope)
    for _attempt in range(1, 4):
        wait_ready(scope, timeout_s=150)
        reveal_table_toolbar(scope)
        try:
            smart_click(scope, target)
        except Exception:
            pass
        if wait_modal(page, 10):
            return True
        try:
            icon = scope.locator("[class*='xiazai']").first
            if icon.count() and icon.is_visible():
                icon.click(timeout=3000, force=True)
                if wait_modal(page, 8):
                    return True
        except Exception:
            pass
        time.sleep(2)
    raise RuntimeError(
        "点了「下载」图标但弹窗一直没出现：① 页面还在「查询中」② 报表改版后结构变了"
    )
