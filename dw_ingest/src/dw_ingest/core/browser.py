"""Playwright 持久化浏览器上下文。

登录态存在 var/session/<channel> 下，首次手动登录一次，之后自动复用。
优先用本机已装的 Chrome（免下载 chromium，国内 cdn 很慢），再回退 Edge，
最后才用 playwright 自带 chromium。
"""

import time
from pathlib import Path

from playwright.sync_api import BrowserContext, Page, sync_playwright

LOGIN_KEYWORDS = ("passport", "login", "sso", "auth")


def is_login_page(page: Page) -> bool:
    try:
        return any(k in page.url.lower() for k in LOGIN_KEYWORDS)
    except Exception:
        return False


class BrowserSession:
    """with 用法：进入时启动持久化上下文，退出时关闭。"""

    def __init__(
        self,
        session_dir: Path,
        channels: tuple[str | None, ...] = ("chrome", "msedge", None),
        headless: bool = False,
        logger=None,
    ):
        self.session_dir = Path(session_dir)
        self.channels = channels
        self.headless = headless
        self.log = logger
        self._pw = None
        self.ctx: BrowserContext | None = None

    def __enter__(self) -> BrowserContext:
        self._pw = sync_playwright().start()
        last_err: Exception | None = None
        for channel in self.channels:
            profile = self.session_dir / (channel or "chromium")
            profile.mkdir(parents=True, exist_ok=True)
            kwargs = {
                "headless": self.headless,
                "accept_downloads": True,
                "no_viewport": True,
                "args": ["--start-maximized"],
            }
            if channel:
                kwargs["channel"] = channel
            for sandbox in (True, False):
                try:
                    self.ctx = self._pw.chromium.launch_persistent_context(
                        str(profile), chromium_sandbox=sandbox, **kwargs
                    )
                    if self.log:
                        self.log.info("浏览器已启动：%s（登录态目录 %s）", channel or "chromium", profile.name)
                    return self.ctx
                except Exception as e:
                    last_err = e
        raise RuntimeError(f"无法启动浏览器（Chrome/Edge/chromium 均失败）：{last_err}")

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            if self.ctx:
                self.ctx.close()
        finally:
            if self._pw:
                self._pw.stop()

    @staticmethod
    def page(ctx: BrowserContext) -> Page:
        return ctx.pages[0] if ctx.pages else ctx.new_page()


def wait_login(page: Page, account: str | None = None, max_wait_s: int = 600, logger=None) -> None:
    """检测到 SSO 登录页时自动填账号并等用户完成密码/验证码。"""
    if account:
        try:
            box = page.locator("#sso-identifier")
            if box.count() > 0:
                box.fill(account)
                page.wait_for_timeout(300)
                nxt = page.locator("button[class*='login-box-submit']").first
                if nxt.count() == 0:
                    nxt = page.locator("button:has-text('下一步')").first
                if nxt.count() > 0:
                    nxt.click()
                if logger:
                    logger.info("已填入账号 %s，请在浏览器完成密码/验证码", account)
        except Exception as e:
            if logger:
                logger.warning("自动填账号失败（请手动输入 %s）：%s", account, e)

    if logger:
        logger.info("等待登录完成（最长 %s 秒）...", max_wait_s)
    deadline = time.time() + max_wait_s
    while time.time() < deadline:
        page.wait_for_timeout(2000)
        if not is_login_page(page):
            if logger:
                logger.info("登录成功，登录态已保存")
            return
    raise TimeoutError(f"等待登录超时（{max_wait_s} 秒）")


def open_url(page: Page, url: str, settle_ms: int = 3000) -> Page:
    page.goto(url, wait_until="domcontentloaded")
    page.wait_for_timeout(settle_ms)
    return page
