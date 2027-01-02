"""BrowserBackend abstraction: real Microsoft Edge Playwright driver + deterministic test fake.

NO stealth tooling, NO CAPTCHA/OTP bypass, NO raw model-generated Playwright scripts.
"""

from __future__ import annotations

import copy
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

from .browser_models import CandidateElement, PageSnapshot
from .context import resolve_browser_launch_spec
from .domain_guard import DomainBlockedError, DomainGuard
from .models import WorkletError


class ElementNotFoundError(WorkletError):
    """Raised when a role/label/text locator finds no unique matching element."""


class AmbiguousElementError(WorkletError):
    """Raised when multiple elements match a locator and disambiguation is required."""

    def __init__(self, message: str, candidates: list[CandidateElement]) -> None:
        super().__init__(message)
        self.candidates = candidates


class PlaywrightNotInstalledError(WorkletError):
    """Raised when trying to launch the real Edge driver without playwright installed."""


class BrowserBackend(ABC):
    """Minimal contract used by BrowserEngine; allows deterministic testing without Edge."""

    @abstractmethod
    def launch(
        self,
        *,
        headless: bool,
        profile_dir: Path,
        storage_state: dict[str, Any] | None,
        domain_guard: DomainGuard,
    ) -> None: ...

    @abstractmethod
    def close(self) -> None: ...

    @abstractmethod
    def is_open(self) -> bool: ...

    @abstractmethod
    def export_storage_state(self) -> dict[str, Any]: ...

    @abstractmethod
    def current_url(self) -> str: ...

    @abstractmethod
    def goto(self, url: str) -> PageSnapshot: ...

    @abstractmethod
    def snapshot(self) -> PageSnapshot: ...

    @abstractmethod
    def click(self, selector: dict[str, str], *, candidate_index: int | None = None) -> PageSnapshot: ...

    @abstractmethod
    def fill(self, selector: dict[str, str], value: str) -> PageSnapshot: ...

    @abstractmethod
    def upload_file(self, selector: dict[str, str], file_path: Path) -> PageSnapshot: ...

    @abstractmethod
    def download_file(self, selector: dict[str, str], dst_path: Path) -> Path: ...


class PlaywrightBrowserBackend(BrowserBackend):
    """Real Playwright backend driving installed Microsoft Edge (channel='msedge').

    - Uses a single dedicated persistent profile inside %LOCALAPPDATA%\\Kitbag\\profiles\\.
    - Enforces domain allowlist (including redirects) via context.route.
    - Adds zero stealth flags or anti-bot evasion.
    """

    def __init__(self, *, action_timeout_ms: int = 8000, browser_choice: str = "auto") -> None:
        self._action_timeout_ms = action_timeout_ms
        self._browser_choice = browser_choice
        self._pw: Any = None
        self._context: Any = None
        self._page: Any = None
        self._domain_guard: DomainGuard | None = None

    def launch(
        self,
        *,
        headless: bool,
        profile_dir: Path,
        storage_state: dict[str, Any] | None,
        domain_guard: DomainGuard,
    ) -> None:
        try:
            from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]
        except ImportError as exc:
            raise PlaywrightNotInstalledError(
                "Playwright is not installed. Run 'pip install playwright' to control your selected browser."
            ) from exc

        browser_id, browser_name, launch_extra = resolve_browser_launch_spec(self._browser_choice)
        if not launch_extra:
            raise WorkletError(
                f"Selected browser '{browser_name}' ({browser_id}) was not found on this PC. "
                "Pick another browser in Settings."
            )

        profile_dir.mkdir(parents=True, exist_ok=True)
        self._domain_guard = domain_guard
        self._pw = sync_playwright().start()
        try:
            self._context = self._pw.chromium.launch_persistent_context(
                user_data_dir=str(profile_dir),
                headless=headless,
                accept_downloads=True,
                **launch_extra,
            )
        except Exception as exc:
            self._pw.stop()
            self._pw = None
            msg = str(exc)
            if "singleton" in msg.lower() or "in use" in msg.lower() or "processsingleton" in msg.lower() or "exitcode=21" in msg.lower():
                raise WorkletError(
                    f"Worklet's {browser_name} profile is already open. "
                    "Close the sign-in window and run the workflow again."
                ) from exc
            raise

        # Restore cookies from checkpoint if present (session cookies included!).
        if storage_state and storage_state.get("cookies"):
            self._context.add_cookies(storage_state["cookies"])

        # Intercept every document navigation / redirect hop against allowed_domains.
        # Passive assets (CSS, scripts, images, fonts, audio/video) load so allowed real sites render.
        def _route_handler(route: Any, request: Any) -> None:
            url = request.url
            if url.startswith(("about:", "blob:", "data:")):
                route.continue_()
                return
            if not request.is_navigation_request():
                route.continue_()
                return
            try:
                domain_guard.check_url(url, is_redirect=bool(request.redirected_from))
            except DomainBlockedError:
                route.abort("blockedbyclient")
                return
            route.continue_()

        self._context.route("**/*", _route_handler)

        pages = self._context.pages
        self._page = pages[0] if pages else self._context.new_page()
        self._page.set_default_timeout(self._action_timeout_ms)

        # Restore localStorage per origin when provided.
        if storage_state and storage_state.get("origins"):
            self._restore_origins(storage_state["origins"])

    def _restore_origins(self, origins: list[dict[str, Any]]) -> None:
        # Applied on next matching origin navigation via init script (safe, non-eval JSON assignment).
        for origin_entry in origins:
            origin = origin_entry.get("origin")
            items = origin_entry.get("localStorage") or []
            if not origin or not items:
                continue
            self._context.add_init_script(
                script="""([targetOrigin, pairs]) => {
                    if (window.location.origin !== targetOrigin) return;
                    for (const pair of pairs) {
                        window.localStorage.setItem(pair.name, pair.value);
                    }
                }""",
                arg=[origin, items],
            )

    def close(self) -> None:
        if self._context is not None:
            try:
                self._context.close()
            finally:
                self._context = None
                self._page = None
        if self._pw is not None:
            try:
                self._pw.stop()
            finally:
                self._pw = None

    def is_open(self) -> bool:
        return self._context is not None and self._page is not None

    def export_storage_state(self) -> dict[str, Any]:
        if self._context is None:
            return {}
        return self._context.storage_state()

    def current_url(self) -> str:
        return self._page.url if self._page is not None else ""

    def goto(self, url: str) -> PageSnapshot:
        assert self._page is not None and self._domain_guard is not None
        self._domain_guard.check_url(url)
        resp = self._page.goto(url, wait_until="domcontentloaded")
        try:
            self._page.wait_for_load_state("networkidle", timeout=2500)
        except Exception:
            pass  # Streaming/SPA pages may keep background sockets open.
        if resp is not None:
            # Verify final URL after any server redirects.
            self._domain_guard.check_url(self._page.url, is_redirect=(self._page.url != url))
        return self.snapshot()

    def snapshot(self) -> PageSnapshot:
        assert self._page is not None
        url = self._page.url
        title = self._page.title()
        visible_text = self._page.locator("body").inner_text(timeout=3000) if self._page.locator("body").count() else ""
        has_pw = self._page.locator("input[type='password']").count() > 0
        has_otp = self._page.locator("input[autocomplete='one-time-code'], input[name*='otp' i]").count() > 0
        has_captcha = self._page.locator("[data-sitekey], .g-recaptcha, .h-captcha, .cf-turnstile").count() > 0
        has_pay = self._page.locator("input[autocomplete='cc-number'], input[name*='card' i]").count() > 0
        return PageSnapshot(
            url=url,
            title=title,
            visible_text=visible_text[:8000],
            has_password_input=has_pw,
            has_otp_input=has_otp,
            has_captcha_marker=has_captcha,
            has_payment_marker=has_pay,
            candidates=tuple(self._collect_candidates()),
        )

    def _collect_candidates(self) -> list[CandidateElement]:
        assert self._page is not None
        items = self._page.evaluate(
            """() => {
                const els = Array.from(document.querySelectorAll('button, a, input, select, textarea, [role]'));
                return els.slice(0, 60).map((el, idx) => ({
                    index: idx,
                    role: el.getAttribute('role') || (el.tagName === 'BUTTON' ? 'button' : el.tagName === 'A' ? 'link' : 'textbox'),
                    label: (el.labels && el.labels[0] ? el.labels[0].innerText : el.getAttribute('aria-label') || '').trim(),
                    text: (el.innerText || el.value || '').trim().slice(0, 120),
                    tag: el.tagName.toLowerCase(),
                    disabled: Boolean(el.disabled),
                }));
            }"""
        )
        return [
            CandidateElement(
                index=item["index"],
                role=item["role"],
                label=item["label"],
                text=item["text"],
                tag=item["tag"],
                disabled=item["disabled"],
            )
            for item in items
        ]

    def _locate(self, selector: dict[str, str]):
        """Locate element by role, label, placeholder, test_id, or text (never raw arbitrary CSS/JS)."""
        assert self._page is not None
        if selector.get("role"):
            kwargs: dict[str, Any] = {}
            if selector.get("name"):
                kwargs["name"] = selector["name"]
            loc = self._page.get_by_role(selector["role"], **kwargs)
        elif selector.get("label"):
            loc = self._page.get_by_label(selector["label"])
        elif selector.get("placeholder"):
            loc = self._page.get_by_placeholder(selector["placeholder"])
        elif selector.get("test_id"):
            loc = self._page.get_by_test_id(selector["test_id"])
        elif selector.get("text"):
            loc = self._page.get_by_text(selector["text"], exact=False)
        else:
            raise ElementNotFoundError(f"Selector missing role/label/placeholder/test_id/text: {selector!r}")

        try:
            loc.first.wait_for(state="visible", timeout=min(self._action_timeout_ms, 4000))
        except Exception:
            pass

        count = loc.count()
        if count == 0:
            raise ElementNotFoundError(f"No element matched selector: {selector!r}")
        if count > 1:
            raise AmbiguousElementError(
                f"Selector matched {count} elements: {selector!r}",
                candidates=self._collect_candidates(),
            )
        return loc

    def click(self, selector: dict[str, str], *, candidate_index: int | None = None) -> PageSnapshot:
        assert self._page is not None and self._domain_guard is not None
        if candidate_index is not None:
            loc = self._page.locator("button, a, input, select, textarea, [role]").nth(candidate_index)
        else:
            loc = self._locate(selector)
        loc.click()
        self._page.wait_for_load_state("domcontentloaded")
        self._domain_guard.check_url(self._page.url, is_redirect=True)
        return self.snapshot()

    def fill(self, selector: dict[str, str], value: str) -> PageSnapshot:
        loc = self._locate(selector)
        loc.fill(value)
        return self.snapshot()

    def upload_file(self, selector: dict[str, str], file_path: Path) -> PageSnapshot:
        loc = self._locate(selector)
        loc.set_input_files(str(file_path))
        return self.snapshot()

    def download_file(self, selector: dict[str, str], dst_path: Path) -> Path:
        assert self._page is not None
        loc = self._locate(selector)
        with self._page.expect_download() as download_info:
            loc.click()
        dl = download_info.value
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        dl.save_as(str(dst_path))
        return dst_path


class FakeBrowserBackend(BrowserBackend):
    """In-memory deterministic browser backend for testing mode switching, cookies, and redirects."""

    def __init__(self, pages: dict[str, PageSnapshot] | None = None, redirects: dict[str, str] | None = None) -> None:
        self.pages: dict[str, PageSnapshot] = dict(pages or {})
        self.redirects: dict[str, str] = dict(redirects or {})
        self.launch_history: list[dict[str, Any]] = []
        self.cookies: list[dict[str, Any]] = []
        self.actions: list[tuple[str, Any]] = []
        self.filled_values: dict[str, str] = {}
        self.uploaded_files: list[str] = []
        self.click_outcomes: dict[str, PageSnapshot] = {}
        self.failures_remaining: dict[str, int] = {}
        self.ambiguous_selectors: dict[str, list[CandidateElement]] = {}
        self._domain_guard: DomainGuard | None = None
        self._url: str = ""
        self._open: bool = False
        self.current_headless: bool | None = None

    def launch(
        self,
        *,
        headless: bool,
        profile_dir: Path,
        storage_state: dict[str, Any] | None,
        domain_guard: DomainGuard,
    ) -> None:
        self._open = True
        self.current_headless = headless
        self._domain_guard = domain_guard
        if storage_state and "cookies" in storage_state:
            self.cookies = copy.deepcopy(storage_state["cookies"])
        self.launch_history.append(
            {
                "headless": headless,
                "profile_dir": str(profile_dir),
                "restored_cookies": len(self.cookies),
            }
        )

    def close(self) -> None:
        self._open = False

    def is_open(self) -> bool:
        return self._open

    def export_storage_state(self) -> dict[str, Any]:
        return {"cookies": copy.deepcopy(self.cookies), "origins": []}

    def current_url(self) -> str:
        return self._url

    def goto(self, url: str) -> PageSnapshot:
        assert self._domain_guard is not None
        self._domain_guard.check_url(url)
        current = url
        hops = 0
        while current in self.redirects:
            hops += 1
            if hops > 10:
                raise WorkletError("Too many redirects.")
            target = urljoin(current, self.redirects[current])
            self._domain_guard.check_redirect(current, target)
            current = target
        self._url = current
        self.actions.append(("goto", current))
        return self.snapshot()

    def snapshot(self) -> PageSnapshot:
        if self._url in self.pages:
            return self.pages[self._url]
        return PageSnapshot(url=self._url, title="", visible_text="")

    def _selector_key(self, selector: dict[str, str]) -> str:
        return selector.get("name") or selector.get("label") or selector.get("text") or str(selector)

    def click(self, selector: dict[str, str], *, candidate_index: int | None = None) -> PageSnapshot:
        key = self._selector_key(selector)
        if candidate_index is None:
            if key in self.failures_remaining and self.failures_remaining[key] > 0:
                self.failures_remaining[key] -= 1
                raise ElementNotFoundError(f"Element '{key}' not found.")
            if key in self.ambiguous_selectors:
                raise AmbiguousElementError(f"Element '{key}' is ambiguous.", self.ambiguous_selectors[key])
        self.actions.append(("click", {"selector": selector, "candidate_index": candidate_index}))
        if key in self.click_outcomes:
            next_snap = self.click_outcomes[key]
            assert self._domain_guard is not None
            self._domain_guard.check_url(next_snap.url, is_redirect=True)
            self._url = next_snap.url
            self.pages[next_snap.url] = next_snap
            return next_snap
        return self.snapshot()

    def fill(self, selector: dict[str, str], value: str) -> PageSnapshot:
        key = self._selector_key(selector)
        if key in self.failures_remaining and self.failures_remaining[key] > 0:
            self.failures_remaining[key] -= 1
            raise ElementNotFoundError(f"Input '{key}' not found.")
        self.filled_values[key] = value
        self.actions.append(("fill", key))
        return self.snapshot()

    def upload_file(self, selector: dict[str, str], file_path: Path) -> PageSnapshot:
        self.uploaded_files.append(str(file_path))
        self.actions.append(("upload", str(file_path)))
        return self.snapshot()

    def download_file(self, selector: dict[str, str], dst_path: Path) -> Path:
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        dst_path.write_text("synthetic download", encoding="utf-8")
        self.actions.append(("download", str(dst_path)))
        return dst_path
