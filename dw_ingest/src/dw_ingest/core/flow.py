"""流程回放：按 flow.json 的步骤清单执行，并把下载文件落盘。

流程 JSON 就是原来脚本里的 BUILTIN_FLOW_JSON，原样搬出来存成数据文件，
好处是页面改版后可以直接替换 JSON，不用改代码。

录制/生成流程的能力不在这里（旧脚本 --record 那套），本模块只做回放。
"""

import json
import re
import time
from pathlib import Path

from dw_ingest.core import page_ops
from dw_ingest.core.date_range import apply_date_range
from dw_ingest.core.downloader import snapshot, wait_new_file

DOWNLOAD_TIMEOUT_MS = 180_000
MODAL_STEP_TEXTS = ("原始数据", "汇总数据", "CSV", "Excel", "确定")


def load_flow(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _find_frame(scope, hint: str):
    """在所有标签页里找 URL 匹配 hint 的 frame。"""
    key = (hint or "").split("?")[0]
    if not key:
        return None, None
    try:
        pages = list(scope.context.pages)
    except Exception:
        pages = [scope]
    for pg in pages:
        try:
            frames = pg.frames
        except Exception:
            continue
        for fr in frames:
            try:
                if key and key in (fr.url or ""):
                    return pg, fr
            except Exception:
                continue
    return None, None


def _first_step_probe(flow: dict) -> tuple[str, str | None]:
    hint, sel = "", None
    for st in flow.get("steps") or []:
        tgt = st.get("target") or {}
        if not hint and st.get("frame"):
            hint = st["frame"]
        if sel is None and tgt.get("selectors"):
            sel = tgt["selectors"][0]
        if hint and sel:
            break
    return hint, sel


def _wait_report(scope, hint: str, sel: str | None, timeout_s: int):
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        pg, fr = _find_frame(scope, hint)
        if fr is not None:
            if not sel:
                return pg, fr
            try:
                if fr.locator(sel).first.is_visible():
                    return pg, fr
            except Exception:
                pass
        try:
            scope.wait_for_timeout(1000)
        except Exception:
            time.sleep(1)
    return None, None


def open_report(page, flow: dict, menu_texts=None, wait_s: int = 45, logger=None):
    """确保报表 iframe 已加载；没加载就点左侧门户菜单。"""
    hint, sel = _first_step_probe(flow)
    if not hint:
        return page
    if logger:
        logger.info("等待报表加载...")
    pg, fr = _wait_report(page, hint, sel, wait_s)
    if fr is not None:
        return pg or page

    for name in (menu_texts or []):
        if logger:
            logger.info("报表没出来，尝试点门户菜单「%s」", name)
        clicked = False
        for sel_txt in (f"a.menu-link:has-text('{name}')",
                        f".menu-link:has-text('{name}')",
                        f"text='{name}'"):
            try:
                loc = page.locator(sel_txt).first
                if loc.count() == 0:
                    continue
                loc.click(timeout=8000)
                clicked = True
                break
            except Exception:
                continue
        if not clicked:
            continue
        pg, fr = _wait_report(page, hint, sel, 60)
        if fr is not None:
            return pg or page
    raise RuntimeError(
        "报表没有加载出来：回放时得先点门户菜单进去。"
        "办法① 指定菜单名 --menu；办法② 重新录制时从门户首页开始录"
    )


def _page_for_step(ctx, step, current):
    """录制时这一步在哪个页面，回放就切到哪个页面（报表常在新标签页打开）。"""
    if ctx is None:
        return current
    try:
        pages = [p for p in ctx.pages if not p.is_closed()]
    except Exception:
        return current
    if not pages:
        return current
    want = (step or {}).get("path") or ""
    if want:
        for pg in pages:
            try:
                if want in (pg.url or ""):
                    if pg is not current:
                        try:
                            pg.wait_for_load_state("domcontentloaded", timeout=15000)
                        except Exception:
                            pass
                    return pg
            except Exception:
                continue
    try:
        if current.is_closed():
            return pages[-1]
    except Exception:
        return pages[-1]
    return current


def _frame_for_step(page, step):
    hint = (step or {}).get("frame") or ""
    if not hint:
        return page
    key = hint.split("?")[0]
    try:
        frames = page.frames
    except Exception:
        return page
    for fr in frames:
        try:
            if key and key in (fr.url or ""):
                return fr
        except Exception:
            continue
    return page


def _step_label(st: dict) -> str:
    tgt = st.get("target") or {}
    return (st.get("label") or tgt.get("text") or tgt.get("title") or tgt.get("tag") or "").strip()


def _exec_step(page, st, target_path: Path, ctx=None, idx="", total="", logger=None,
               download_timeout_ms: int = DOWNLOAD_TIMEOUT_MS):
    """执行一步，返回 (是否拿到下载, 当前页面)。"""
    act = st.get("action")
    tgt = dict(st.get("target") or {})
    label = _step_label(st)
    pre = f"  [{idx}/{total}] " if idx else "  "

    if act == "wait":
        page.wait_for_timeout(int(st.get("ms") or 1000))
        return False, page

    page = _page_for_step(ctx, st, page)
    scope = _frame_for_step(page, st)

    if act == "click":
        if logger:
            logger.info("%s点击 %s", pre, label)
        if st.get("expect_checked") is not None:
            tgt["expect_checked"] = st["expect_checked"]

        if page_ops.is_download_icon(tgt, label):
            page_ops.open_download_modal(scope, tgt)
            return False, page

        if st.get("expect_download"):
            page_ops.wait_ready(scope)
            with page.expect_download(timeout=download_timeout_ms) as dl_info:
                page_ops.smart_click(scope, tgt)
            dl_info.value.save_as(str(target_path))
            return True, page

        page_ops.wait_ready(scope)

        if label in MODAL_STEP_TEXTS and page_ops.any_modal_visible(page):
            if page_ops.click_in_modal(page, label):
                if label == "确定":
                    page.wait_for_timeout(1500)
                    if page_ops.any_modal_visible(page):
                        page_ops.click_in_modal(page, "确定")
                        page.wait_for_timeout(1500)
                return False, page
            page_ops.wait_ready(scope)
            page_ops.smart_click(scope, tgt)
            return False, page
        page_ops.smart_click(scope, tgt)
    elif act in ("fill", "select"):
        page_ops.smart_fill(scope, tgt, st.get("value") or "")
    elif act == "press":
        page.keyboard.press(st.get("key") or "Enter")
    return False, page


def replay_flow(
    page,
    flow: dict,
    start: str,
    end: str,
    target_path: Path,
    download_dirs: list[Path],
    ctx=None,
    menu_texts=None,
    interactive: bool = True,
    ignore_date_check: bool = False,
    logger=None,
    download_timeout_ms: int = DOWNLOAD_TIMEOUT_MS,
) -> Path:
    """按流程回放并拿到下载文件，返回文件真实路径。"""
    steps = flow.get("steps") or []
    if not steps:
        raise RuntimeError("流程文件里没有可回放步骤")

    total = len(steps)
    if logger:
        logger.info("开始回放流程，共 %s 步（录制于 %s）", total, flow.get("recorded_at", ""))

    page = open_report(page, flow, menu_texts, logger=logger)

    status = apply_date_range(page, start, end, interactive=interactive, logger=logger)
    if status == "failed":
        if not ignore_date_check:
            raise RuntimeError(
                f"日期未能设为 {start} ~ {end}，为避免入库区间错误已中止。"
                "可加 --ignore-date-check 强制继续，或交互模式手动设置"
            )
        if logger:
            logger.warning("忽略日期校验，继续执行（导出区间可能不对）")

    got_download = False
    baseline = snapshot(download_dirs)

    for i, st in enumerate(steps, 1):
        try:
            got, page = _exec_step(page, st, target_path, ctx, i, total, logger, download_timeout_ms)
            got_download = got_download or got
        except Exception:
            if logger:
                logger.exception("第 %s 步失败（%s %s）", i, st.get("action"), _step_label(st))
            raise

    if got_download:
        return target_path

    if page_ops.any_modal_visible(page):
        raise RuntimeError(
            "流程跑完了但下载弹窗还开着：「确定」没点成功，导出没触发。"
            "① 手动点一次「确定」看能否导出 ② 页面改版了需重新录制"
        )

    if logger:
        logger.info("未捕获浏览器下载事件（文梳后台落盘属正常），改为检查下载目录")
    return wait_new_file(download_dirs, baseline, download_timeout_ms // 1000, logger=logger)


DATE_RE = re.compile(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}$")


def subst_dates(value, start: str, end: str):
    """把流程里的日期占位替换成实际区间（录制流程可能带 {{START}}/{{END}}）。"""
    if not isinstance(value, str):
        return value
    out = value.replace("{{START}}", start).replace("{{END}}", end)
    if DATE_RE.match(out):
        return start
    return out
