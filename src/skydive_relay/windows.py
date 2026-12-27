"""Windows UI Automation and optional per-session elevation."""

import ctypes as ct
from ctypes import wintypes as win
import os
from pathlib import Path
import subprocess
import sys
import time

from .errors import SkydiveError


PACKAGE = "OpenAI.Codex_2p2nqsd0c76g0"
WINDOW_CLASS = "WinUIDesktopWin32WindowClass"
NO_ACCESS = (
    "Windows did not expose the Skydive text box. Open Control computer in Skydive. "
    "If Skydive runs at a higher privilege level, use --elevate."
)


class InputError(SkydiveError):
    def __init__(self, code):
        self.code = code
        super().__init__(INPUT_ERRORS[code])


class ShellExecuteInfo(ct.Structure):
    _fields_ = [
        ("cbSize", win.DWORD), ("fMask", win.ULONG), ("hwnd", win.HWND),
        ("lpVerb", win.LPCWSTR), ("lpFile", win.LPCWSTR), ("lpParameters", win.LPCWSTR),
        ("lpDirectory", win.LPCWSTR), ("nShow", ct.c_int), ("hInstApp", win.HINSTANCE),
        ("lpIDList", ct.c_void_p), ("lpClass", win.LPCWSTR), ("hkeyClass", win.HKEY),
        ("dwHotKey", win.DWORD), ("hIcon", win.HANDLE), ("hProcess", win.HANDLE),
    ]


def launch_approved(arguments, *, console=False):
    """Use the standard Windows consent prompt for one worker or one console."""
    shell = ct.WinDLL("shell32", use_last_error=True)
    args = ["-I", "-B", "-m", "skydive_relay", *arguments]
    launch = ShellExecuteInfo()
    launch.cbSize = ct.sizeof(launch)
    launch.fMask = 0x40 | 0x100  # SEE_MASK_NOCLOSEPROCESS | SEE_MASK_NOASYNC
    launch.lpVerb = "runas"
    launch.lpFile = sys.executable
    launch.lpParameters = subprocess.list2cmdline(args)
    launch.lpDirectory = str(Path(sys.executable).parent)
    launch.nShow = 1 if console else 0
    if not shell.ShellExecuteExW(ct.byref(launch)):
        code = ct.get_last_error()
        if code == 1223:
            raise SkydiveError("Windows approval cancelled. No message sent.")
        raise ct.WinError(code)
    if not launch.hProcess:
        raise SkydiveError("Cannot track the input process. Check Skydive before retrying.")
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    process = win.HANDLE(launch.hProcess)
    try:
        status = win.DWORD()
        if kernel.WaitForSingleObject(process, 0xFFFFFFFF) != 0:
            raise ct.WinError(ct.get_last_error())
        if not kernel.GetExitCodeProcess(process, ct.byref(status)):
            raise ct.WinError(ct.get_last_error())
        if status.value:
            raise SkydiveError(INPUT_ERRORS.get(status.value,
                f"Windows input process exited with code {status.value}. Check Skydive."))
    finally:
        kernel.CloseHandle(process)


def elevated_input(text, draft):
    if ct.WinDLL("shell32").IsUserAnAdmin():
        return desktop_action(text, draft)
    # Only the UI step runs elevated. The message is one literal argument.
    launch_approved(["--input-draft" if draft else "--input-send", text])


INPUT_ERRORS = {
    10: "Skydive did not expose the Instructions field. Open Control computer and check Windows permissions.",
    11: "Skydive already has a draft. Finish or clear it first.",
    12: "Skydive still shows the same draft after Enter. Check the app before retrying.",
    13: "Could not verify or submit the draft. Check Skydive before retrying.",
    14: "Could not access Skydive. Open it and complete setup in the same desktop session.",
    17: "Could not verify the Skydive input control. Check the draft before retrying.",
    19: "The Skydive input control changed. Enter was not pressed.",
}


def input_worker(text, draft):
    """Return a specific exit code to the original terminal without writing files."""
    try:
        desktop_action(text, draft)
    except InputError as exc:
        return exc.code
    except SkydiveError:
        return 14
    return 0


class ThreadInfo(ct.Structure):
    _fields_ = [
        ("cbSize", win.DWORD), ("flags", win.DWORD),
        ("active", win.HWND), ("focus", win.HWND), ("capture", win.HWND),
        ("menu", win.HWND), ("move", win.HWND), ("caret", win.HWND),
        ("caret_rect", win.RECT),
    ]


class Desktop:
    """Limit input to the packaged Skydive composer on the interactive desktop."""

    def __init__(self, client):
        self.uia = client.GetModule("UIAutomationCore.dll")
        self.api = client.CreateObject(self.uia.CUIAutomation8, interface=self.uia.IUIAutomation)
        self.kernel = ct.WinDLL("kernel32", use_last_error=True)
        self.kernel.OpenProcess.restype = win.HANDLE
        self.user = ct.WinDLL("user32", use_last_error=True)
        self.user.FindWindowW.restype = win.HWND
        self.user.FindWindowExW.restype = win.HWND
        self.user.WindowFromPoint.restype = win.HWND
        self.user.GetAncestor.restype = win.HWND
        self.user.GetForegroundWindow.restype = win.HWND
        self.user.GetAsyncKeyState.restype = ct.c_short

    def owner(self, hwnd):
        pid = win.DWORD()
        self.user.GetWindowThreadProcessId(win.HWND(hwnd), ct.byref(pid))
        return pid.value

    def window(self):
        hwnd = self.user.FindWindowW(WINDOW_CLASS, "Skydive")
        if not hwnd or not self.user.IsWindowVisible(win.HWND(hwnd)):
            return None
        pid = self.owner(hwnd)
        # PROCESS_QUERY_LIMITED_INFORMATION is enough to identify a packaged app.
        handle = win.HANDLE(self.kernel.OpenProcess(0x1000, False, pid))
        if not handle:
            raise SkydiveError("Could not identify the process owning the Skydive window.")
        try:
            name = ct.create_unicode_buffer(1024)
            size = win.DWORD(len(name))
            if self.kernel.GetPackageFamilyName(handle, ct.byref(size), name) or name.value != PACKAGE:
                raise SkydiveError("Unexpected package for the Skydive window.")
            size.value = len(name)
            if not self.kernel.QueryFullProcessImageNameW(handle, 0, name, ct.byref(size)):
                raise ct.WinError(ct.get_last_error())
            if Path(name.value).name.casefold() != "skydive.exe":
                raise SkydiveError("Unexpected executable for the Skydive window.")
        finally:
            self.kernel.CloseHandle(handle)
        return hwnd, pid

    def controls(self, target):
        hwnd, pid = target
        root = self.api.ElementFromHandle(hwnd)
        if not root or root.CurrentProcessId != pid:
            raise SkydiveError("Skydive changed windows. Check the app before retrying.")
        nodes = root.FindAll(self.uia.TreeScope_Descendants, self.api.CreateTrueCondition())
        editor = opener = None
        for i in range(nodes.Length):
            node = nodes.GetElement(i)
            if node.CurrentProcessId != pid or node.CurrentIsOffscreen:
                continue
            key = node.CurrentAutomationId
            if key == "SavedDraft" and node.CurrentName:
                raise InputError(11)
            if key == "Rest" and node.CurrentControlType == self.uia.UIA_ButtonControlTypeId:
                opener = node
            if key == "TaskText" and node.CurrentControlType == self.uia.UIA_EditControlTypeId:
                if editor is not None:
                    raise SkydiveError("Multiple Skydive text boxes are visible.")
                editor = node
        # WinUI can expose a focused edit before it populates the window tree.
        if editor is None and self.user.GetForegroundWindow() == hwnd:
            focus = self.api.GetFocusedElement()
            if (focus and focus.CurrentProcessId == pid and focus.CurrentAutomationId == "TaskText"
                    and focus.CurrentControlType == self.uia.UIA_EditControlTypeId
                    and focus.CurrentHasKeyboardFocus and not focus.CurrentIsOffscreen):
                editor = focus
        return editor, opener

    def status(self):
        target = self.window()
        if not target:
            raise SkydiveError("No visible Skydive window. Open Skydive in ChatGPT.")
        field, opener = self.controls(target)
        if field is None:
            if opener and opener.CurrentIsEnabled:
                return "Skydive is open. The Control computer button is accessible."
            raise SkydiveError(NO_ACCESS)
        self.empty_value(field)
        return "Skydive is open. Its text box is accessible and empty."

    def open_editor(self):
        target = self.window()
        if not target or not any(self.controls(target)):
            os.startfile(f"shell:AppsFolder\\{PACKAGE}!Skydive")
        deadline = time.monotonic() + 6
        expanded = False
        while time.monotonic() < deadline:
            target = self.window()
            if target:
                field, opener = self.controls(target)
                if field is not None:
                    return target, field
                if opener and opener.CurrentIsEnabled and not expanded:
                    invoke = opener.GetCurrentPattern(self.uia.UIA_InvokePatternId)
                    if invoke:
                        invoke.QueryInterface(self.uia.IUIAutomationInvokePattern).Invoke()
                        expanded = True
            time.sleep(0.15)
        if not target:
            raise SkydiveError("Open Skydive from ChatGPT and finish setup first.")
        raise SkydiveError(NO_ACCESS)

    def input_site(self, target, field):
        # The floating editor can keep a virtual caret while the user's app
        # keeps OS focus. Bind to the verified WinUI child under TaskText.
        if self.window() != target or field.CurrentIsOffscreen or not field.CurrentIsEnabled:
            raise InputError(17)
        rect = field.CurrentBoundingRectangle
        if rect.right <= rect.left or rect.bottom <= rect.top:
            raise InputError(17)
        center = win.POINT((rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2)
        child = self.user.WindowFromPoint(center)
        if (not child or self.owner(child) != target[1]
                or self.user.GetAncestor(win.HWND(child), 2) != target[0]):
            raise InputError(17)
        name = ct.create_unicode_buffer(256)
        self.user.GetClassNameW(win.HWND(child), name, len(name))
        hit = self.api.ElementFromPoint(self.uia.tagPOINT(center.x, center.y))
        if name.value != "InputSiteWindowClass" and not (
                hit and hit.CurrentProcessId == target[1] and
                (hit.CurrentClassName == "InputSiteWindowClass" or self.api.CompareElements(hit, field))):
            raise InputError(17)
        current, _ = self.controls(target)
        if not current or not self.api.CompareElements(current, field):
            raise InputError(19)
        # WinUI hit-testing often returns the visible bridge. Its keyboard
        # events go to a separate, zero-size InputSiteWindowClass child.
        if name.value == "Microsoft.UI.Content.DesktopChildSiteBridge":
            find = self.user.FindWindowExW
            site = find(win.HWND(child), None, "InputSiteWindowClass", None)
            if (not site or self.owner(site) != target[1]
                    or find(win.HWND(child), win.HWND(site), "InputSiteWindowClass", None)):
                raise InputError(17)
            return site
        if name.value != "InputSiteWindowClass":
            raise InputError(17)
        return child

    def enter(self, target, site):
        hwnd, pid = target
        info = ThreadInfo()
        info.cbSize = ct.sizeof(info)
        thread = self.user.GetWindowThreadProcessId(win.HWND(site), None)
        if (not thread or not self.user.GetGUIThreadInfo(thread, ct.byref(info))
                or self.owner(site) != pid or self.user.GetAncestor(win.HWND(site), 2) != hwnd
                or info.menu or (info.focus and info.focus != site)
                or any(self.user.GetAsyncKeyState(k) < 0 for k in (16, 17, 18, 91, 92))):
            raise InputError(13)

        for event, flags in ((0x100, 0x001C0001), (0x101, 0xC01C0001)):
            if not self.user.PostMessageW(win.HWND(site), event, 13, win.LPARAM(flags)):
                raise InputError(13)

    def empty_value(self, field):
        if field.CurrentIsPassword or not field.CurrentIsEnabled:
            raise SkydiveError("The Skydive text box is unavailable.")
        pattern = field.GetCurrentPattern(self.uia.UIA_ValuePatternId)
        if not pattern:
            raise InputError(10)
        value = pattern.QueryInterface(self.uia.IUIAutomationValuePattern)
        if value.CurrentIsReadOnly:
            raise InputError(10)
        if value.CurrentValue != "":
            raise InputError(11)
        return value

    def write(self, text, draft):
        target, field = self.open_editor()
        self.empty_value(field)
        self.user.SetForegroundWindow(win.HWND(target[0]))
        field.SetFocus()
        time.sleep(0.6)
        site = self.input_site(target, field)
        value = self.empty_value(field)
        value.SetValue(text)
        time.sleep(0.2)
        if self.input_site(target, field) != site:
            raise InputError(19)
        if value.CurrentValue != text:
            raise InputError(13)
        if not draft:
            self.enter(target, site)
            self.wait_for_clear(target, text)

    def wait_for_clear(self, target, text):
        """A successful PostMessage alone cannot confirm that Skydive took Enter."""
        for _ in range(25):
            time.sleep(0.12)
            current, _ = self.controls(target)
            if current is None:
                return
            pattern = current.GetCurrentPattern(self.uia.UIA_ValuePatternId)
            if not pattern:
                raise InputError(13)
            content = pattern.QueryInterface(self.uia.IUIAutomationValuePattern).CurrentValue
            if not content:
                return
            if content != text:
                raise InputError(13)
        raise InputError(12)


def desktop_action(text=None, draft=False):
    if sys.platform != "win32":
        raise SkydiveError("This sender requires the Windows ChatGPT desktop app.")
    try:
        from comtypes import COMError, client
    except ImportError as exc:
        raise SkydiveError("Reinstall skydive-relay to load the Windows comtypes dependency.") from exc
    set_dpi = ct.WinDLL("user32").SetThreadDpiAwarenessContext
    set_dpi.restype = ct.c_void_p
    previous_dpi = set_dpi(ct.c_void_p(-4))
    try:
        desktop = Desktop(client)
        if text is None:
            return desktop.status()
        desktop.write(text, draft)
    except (OSError, COMError) as exc:
        raise SkydiveError(f"Windows UI error ({exc}). Check the draft in Skydive. {NO_ACCESS}") from exc
    finally:
        if previous_dpi:
            set_dpi(ct.c_void_p(previous_dpi))



def is_admin():
    return bool(ct.WinDLL("shell32").IsUserAnAdmin())
