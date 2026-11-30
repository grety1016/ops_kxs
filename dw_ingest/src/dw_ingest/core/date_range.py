"""日期区间设置：MTD 双月历面板点格子。

美团 BI 的区间面板没有可填写的输入框，只能按日期数学去点格子；
比「录死点几号」稳，换月份也不会错位。老式带输入框的面板作为兜底。
"""

import re
from datetime import date as _date

SEL_DATE_EDITOR = "input.mtd-date-picker-editor"
SEL_DATE_PANEL_INPUTS = (
    "[class*='picker-panel'] input.mtd-date-picker-editor:not([readonly])"
)
SEL_QUERY_BTN = "span.query-btn-text"

_SEL_PREV_MONTH = ".mtd-date-picker-prev-btn-arrow"
_SEL_NEXT_MONTH = ".mtd-date-picker-next-btn-arrow"

_MONTHS_JS = """
() => {
  const panel = [...document.querySelectorAll("[class*='common-date-range-selection']")]
    .find(el => { const r = el.getBoundingClientRect(); return r.width > 200 && r.height > 100; });
  if (!panel) return null;
  return [...panel.querySelectorAll('.mtd-date-picker-current')]
    .map(h => (h.innerText || '').replace(/\\s+/g, ''));
}
"""


def page_of(scope):
    return getattr(scope, "page", scope)


def date_scopes(page) -> list:
    """日期控件可能主文档，也可能在报表 iframe 里。"""
    scopes = [page]
    try:
        main = page.main_frame
        for fr in page.frames:
            if fr is not main:
                scopes.append(fr)
    except Exception:
        pass
    return scopes


def date_text(scope):
    """读日期控件当前值；找不到控件返回 None。"""
    try:
        loc = scope.locator(SEL_DATE_EDITOR)
        n = loc.count()
        if n == 0:
            return None
        vals = []
        for i in range(min(n, 3)):
            try:
                v = loc.nth(i).input_value()
                if v:
                    vals.append(v)
            except Exception:
                pass
        return " | ".join(vals)
    except Exception:
        return None


def panel_months(scope) -> list[tuple[int, int]]:
    try:
        heads = scope.evaluate(_MONTHS_JS) or []
    except Exception:
        return []
    out = []
    for t in heads:
        m = re.match(r"(\d{4})年(\d{1,2})月", t or "")
        if m:
            out.append((int(m.group(1)), int(m.group(2))))
    return out


def goto_month(scope, y: int, m: int) -> bool:
    target = (y, m)
    for _ in range(60):
        months = panel_months(scope)
        if not months:
            return False
        if target in months:
            return True
        sel = _SEL_NEXT_MONTH if months[0] < target else _SEL_PREV_MONTH
        try:
            scope.locator(sel).first.click(timeout=3000)
        except Exception:
            return False
        scope.wait_for_timeout(300)
    return False


def click_day(scope, y: int, m: int, d: int) -> bool:
    ds = f"{y:04d}-{m:02d}-{d:02d}"
    cells = scope.locator(f"[class*='date-picker-cells-cell'][title^='{ds}']")
    try:
        n = cells.count()
    except Exception:
        n = 0
    for i in range(min(n, 3)):
        try:
            cells.nth(i).click(timeout=3000)
            return True
        except Exception:
            continue

    months = panel_months(scope)
    if not months or (y, m) not in months:
        return False
    side = "left" if months[0] == (y, m) else "right"
    box = ("[class*='picker-panel-content-left']" if side == "left"
           else "[class*='picker-panel-content-right']")
    normal = scope.locator(
        f"{box} span[class*='date-picker-cells-cell']"
        f":not([class*='prev-month']):not([class*='next-month'])")
    try:
        cnt = normal.count()
    except Exception:
        cnt = 0
    if cnt in range(28, 32):
        try:
            normal.nth(d - 1).click(timeout=3000)
            return True
        except Exception:
            pass
    txt = scope.locator(f"{box} span[class*='date-picker-cells-cell']").filter(
        has_text=re.compile(rf"^{d}$"))
    try:
        if txt.count():
            txt.first.click(timeout=3000)
            return True
    except Exception:
        pass
    return False


def set_range_by_calendar(scope, start: str, end: str) -> bool:
    sy, sm, sd = (int(x) for x in start.split("-"))
    ey, em, ed = (int(x) for x in end.split("-"))
    if _date(ey, em, ed) < _date(sy, sm, sd):
        sy, sm, sd, ey, em, ed = ey, em, ed, sy, sm, sd
        start, end = end, start
    if not panel_months(scope):
        return False
    if not goto_month(scope, sy, sm) or not click_day(scope, sy, sm, sd):
        return False
    scope.wait_for_timeout(400)
    if (ey, em) != (sy, sm) and not goto_month(scope, ey, em):
        return False
    if not click_day(scope, ey, em, ed):
        return False
    scope.wait_for_timeout(700)
    val = date_text(scope) or ""
    return start in val and end in val


def try_set_dates(scope, start: str, end: str) -> bool:
    """先点日历格子；不行再用面板内输入框或键盘输入兜底。"""
    kb = page_of(scope).keyboard
    try:
        editor = scope.locator(SEL_DATE_EDITOR).first
        if editor.count() == 0:
            return False
        cur = editor.input_value() or ""
        if start in cur and end in cur:
            return True
        editor.click()
        scope.wait_for_timeout(1000)
        if set_range_by_calendar(scope, start, end):
            return True

        try:
            kb.press("Escape")
            scope.wait_for_timeout(300)
            editor.click()
            scope.wait_for_timeout(600)
        except Exception:
            pass

        panel_inputs = scope.locator(SEL_DATE_PANEL_INPUTS)
        if panel_inputs.count() >= 2:
            panel_inputs.nth(0).click()
            panel_inputs.nth(0).fill(start)
            scope.wait_for_timeout(300)
            panel_inputs.nth(1).click()
            panel_inputs.nth(1).fill(end)
            scope.wait_for_timeout(300)
            kb.press("Enter")
        else:
            kb.type(start)
            kb.press("Tab")
            kb.type(end)
            kb.press("Enter")
        scope.wait_for_timeout(2000)
        value = editor.input_value() if editor.count() > 0 else ""
        return start in value and end in value
    except Exception:
        return False


def click_query(scope) -> None:
    btn = scope.locator(SEL_QUERY_BTN).first
    if btn.count() == 0:
        btn = scope.locator("text=查询").first
    btn.click()
    try:
        scope.locator(".mtd-loading-mask").first.wait_for(state="hidden", timeout=30000)
    except Exception:
        pass
    scope.wait_for_timeout(2000)


def apply_date_range(page, start: str, end: str, interactive: bool = True, logger=None) -> str:
    """把区间设成 start~end 并点查询。

    返回 ok / missing（没找到日期控件）/ failed（找到但没设成功）。
    """
    found = False
    for scope in date_scopes(page):
        cur = date_text(scope)
        if cur is None:
            continue
        found = True
        if start in cur and end in cur:
            if logger:
                logger.info("日期已是目标区间：%s", cur)
            return "ok"
        if not try_set_dates(scope, start, end):
            continue
        try:
            click_query(scope)
        except Exception as e:
            if logger:
                logger.warning("点「查询」失败（可能需手动点）：%s", e)
        page.wait_for_timeout(2500)
        cur2 = date_text(scope) or ""
        if start in cur2 and end in cur2:
            if logger:
                logger.info("已设置日期并查询：%s ~ %s", start, end)
            return "ok"
        if logger:
            logger.warning("设完日期后校验不一致：%r", cur2)

    if not found:
        if logger:
            logger.warning("页面上没找到日期控件（可能改版或在别处），按流程步骤继续，请核对导出区间")
        return "missing"
    if interactive:
        input(f">> 未能自动设置日期，请在浏览器里手动设为 {start} ~ {end} 并点「查询」，完成后回车继续...")
        return "ok"
    return "failed"
