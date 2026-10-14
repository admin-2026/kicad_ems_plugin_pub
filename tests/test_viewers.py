"""The viewer hub without a WebView (gui/viewers.py).

Debian's ``kicad`` does not pull in wx.html2, so on a stock Linux install the
embedded viewer cannot be made. Show report used to log an address at the
bottom of a long log and open nothing -- a button that looked dead. The pages
are made to open from ``file://``, so the system browser takes them instead.

    python3 tests/test_viewers.py   (or pytest)
"""

import pathlib
import sys
import webbrowser

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import wx_stub  # noqa: E402,F401  (installs the empty wx / pcbnew)
from bare_package import load, run_module_tests  # noqa: E402

viewers = load("emkit.gui.viewers")

URL = "file:///tmp/run/report.html?d=results/1/pcb_data.js"


class _NoWebView:
    def __init__(self, *args, **kwargs):
        raise ImportError("No module named 'wx.html2'")


def _present(browser):
    """Present ``URL`` with no WebView and ``browser`` as webbrowser.open;
    what came back, what the browser was asked, and what was logged."""
    asked, logged = [], []
    real_dialog, real_open = viewers.ResultDialog, webbrowser.open
    viewers.ResultDialog = _NoWebView
    webbrowser.open = lambda url: asked.append(url) or browser(url)
    try:
        shown = viewers.ViewerHub(None, logged.append).present(
            viewers.RESULTS, URL, "Report"
        )
    finally:
        viewers.ResultDialog, webbrowser.open = real_dialog, real_open
    return shown, asked, logged


def test_the_page_opens_in_the_browser_when_no_webview_can_be_made():
    shown, asked, logged = _present(lambda url: True)
    assert shown and asked == [URL]
    assert "wx.html2" in logged[0] and "system browser" in logged[0]


def test_with_no_browser_either_the_address_is_logged_and_it_says_so():
    def broken(url):
        raise webbrowser.Error("no runnable browser")

    for browser in (lambda url: False, broken):
        shown, _asked, logged = _present(browser)
        assert not shown
        assert logged[0].endswith(f"open manually: {URL}")


class _Window:
    """A ResultDialog that only remembers where it was put."""

    def __init__(self, *args, **kwargs):
        self.pos = (100, 80)  # where Centre leaves every one of them

    def Bind(self, *args):
        pass

    def Centre(self):
        pass

    def GetPosition(self):
        return self.pos

    def SetPosition(self, pos):
        self.pos = tuple(pos)

    def Show(self):
        pass

    def Raise(self):
        pass

    def load(self, url, title):
        pass


def test_a_second_window_opens_stepped_off_the_first():
    """A run's report and its wave animation open together; centred alike,
    the second would cover the first exactly."""
    real = viewers.ResultDialog
    viewers.ResultDialog = _Window
    try:
        hub = viewers.ViewerHub(None)
        hub.present(viewers.RESULTS, URL, "Report")
        hub.present(viewers.WAVE, URL, "Wave animation")
        report, wave = hub._viewers[viewers.RESULTS], hub._viewers[viewers.WAVE]
        assert report.pos == (100, 80)
        assert wave.pos == (100 + viewers._CASCADE, 80 + viewers._CASCADE)
    finally:
        viewers.ResultDialog = real


if __name__ == "__main__":
    run_module_tests(globals())
