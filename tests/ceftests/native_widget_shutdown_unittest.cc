// Copyright 2026 The Chromium Embedded Framework Authors. All rights
// reserved. Use of this source code is governed by a BSD-style license that
// can be found in the LICENSE file.

#include "include/base/cef_build.h"

// Native Alloy style browsers (CefWindowInfo::SetAsChild / SetAsPopup) are
// hosted in a views::Widget owned by CefNativeWidgetDelegate on Windows and
// Linux X11.
#if defined(OS_WIN) || (defined(OS_LINUX) && defined(CEF_TESTS_USE_X11))

// Verifies that destroying the views::Widget owned by CefNativeWidgetDelegate
// while the browser (and its CefBrowserPlatformDelegateNativeAura) is still
// alive does not trigger a dangling raw_ptr crash in
// CefBrowserPlatformDelegateNativeAura::WidgetDeleted(). See issue #4426.
//
// The bug is a dangling raw_ptr released immediately after the Widget is freed.
// Ordinary ASan alone may not detect it; run with PartitionAlloc dangling
// pointer detection enabled (PartitionAllocBackupRefPtr and
// PartitionAllocDanglingPtr, active by default when DCHECK_ALWAYS_ON=1).

#include "include/base/cef_callback.h"
#include "include/cef_browser.h"
#include "include/wrapper/cef_closure_task.h"
#include "tests/ceftests/test_handler.h"
#include "tests/ceftests/test_util.h"
#include "tests/ceftests/thread_helper.h"
#include "tests/ceftests/track_callback.h"
#include "tests/gtest/include/gtest/gtest.h"

#if defined(OS_WIN)
#include <windows.h>
#endif

#if defined(OS_LINUX)
#include <X11/Xlib.h>
#endif

namespace {

const char kTestUrl[] = "https://tests.test/native-widget-shutdown.html";
const char kTestContent[] =
    "<html><body>Native Widget Shutdown Test</body></html>";

constexpr int kParentWidth = 800;
constexpr int kParentHeight = 600;
constexpr size_t kTeardownRoundTrips = 3;

#if defined(OS_LINUX)
constexpr int kWaitForWidgetDestroyPollMs = 10;
constexpr int kWaitForWidgetDestroyMaxAttempts = 200;

::Window FindChildWidgetWindow(::Display* display,
                               ::Window parent,
                               Atom delete_atom) {
  ::Window root = None;
  ::Window parent_out = None;
  ::Window* children = nullptr;
  unsigned int nchildren = 0;
  if (!XQueryTree(display, parent, &root, &parent_out, &children, &nchildren)) {
    return None;
  }

  ::Window result = None;
  for (unsigned int i = 0; i < nchildren && result == None; ++i) {
    Atom* protocols = nullptr;
    int protocol_count = 0;
    if (XGetWMProtocols(display, children[i], &protocols, &protocol_count)) {
      for (int j = 0; j < protocol_count; ++j) {
        if (protocols[j] == delete_atom) {
          result = children[i];
          break;
        }
      }
      if (protocols) {
        XFree(protocols);
      }
    }
  }

  if (children) {
    XFree(children);
  }
  return result;
}
#endif  // defined(OS_LINUX)

class NativeWidgetShutdownTestHandler : public TestHandler {
 public:
  NativeWidgetShutdownTestHandler() = default;

  NativeWidgetShutdownTestHandler(const NativeWidgetShutdownTestHandler&) =
      delete;
  NativeWidgetShutdownTestHandler& operator=(
      const NativeWidgetShutdownTestHandler&) = delete;

  void RunTest() override {
    AddResource(kTestUrl, kTestContent, "text/html");
    SetSignalTestCompletionCount(1);

    CefPostTask(
        TID_UI,
        base::BindOnce(&NativeWidgetShutdownTestHandler::CreateAlloyBrowser,
                       this));
    SetTestTimeout();
  }

  void OnAfterCreated(CefRefPtr<CefBrowser> browser) override {
    EXPECT_UI_THREAD();
    EXPECT_FALSE(browser_);
    EXPECT_EQ(CEF_RUNTIME_STYLE_ALLOY, browser->GetHost()->GetRuntimeStyle());
    browser_ = browser;
  }

  void OnBeforeClose(CefRefPtr<CefBrowser> browser) override {
    EXPECT_UI_THREAD();
    EXPECT_TRUE(browser_);
    EXPECT_TRUE(browser->IsSame(browser_));
    browser_ = nullptr;
    closing_ = true;
    got_before_close_.yes();

    RunAfterUITaskRoundTrips(
        kTeardownRoundTrips,
        base::BindOnce(&NativeWidgetShutdownTestHandler::FinishTest, this));
  }

  void OnLoadEnd(CefRefPtr<CefBrowser> browser,
                 CefRefPtr<CefFrame> frame,
                 int httpStatusCode) override {
    EXPECT_UI_THREAD();
    if (!frame->IsMain() || got_load_end_ || closing_ || timed_out_) {
      return;
    }
    got_load_end_.yes();
    EXPECT_EQ(200, httpStatusCode);

    CefPostTask(
        TID_UI,
        base::BindOnce(&NativeWidgetShutdownTestHandler::DestroyWidgetFirst,
                       this));
  }

  void DestroyTest() override {
    EXPECT_UI_THREAD();
    if (closing_) {
      return;
    }
    closing_ = true;

    if (browser_) {
      CloseBrowser(browser_, /*force_close=*/true);
    }

    TestHandler::DestroyTest();
  }

  void OnTestTimeout(int timeout_ms, bool treat_as_error) override {
    EXPECT_UI_THREAD();
    timed_out_ = true;
    if (!browser_) {
      FinishTest();
    }
    TestHandler::OnTestTimeout(timeout_ms, treat_as_error);
  }

  TrackCallback got_load_end_;
  TrackCallback widget_close_triggered_;
  TrackCallback widget_destroyed_;
  TrackCallback browser_alive_after_widget_destroy_;
  TrackCallback got_before_close_;

 private:
  void CreateAlloyBrowser() {
    EXPECT_UI_THREAD();

    parent_window_ = CreateParentWindow();
    if (parent_window_ == kNullWindowHandle) {
      ADD_FAILURE() << "Failed to create native parent window";
      FinishTest();
      return;
    }

    CefWindowInfo window_info;
    window_info.SetAsChild(parent_window_,
                           CefRect(0, 0, kParentWidth, kParentHeight));
    window_info.runtime_style = CEF_RUNTIME_STYLE_ALLOY;

    CefBrowserSettings settings;
    if (!CefBrowserHost::CreateBrowser(window_info, this, kTestUrl, settings,
                                       /*extra_info=*/nullptr,
                                       /*request_context=*/nullptr)) {
      ADD_FAILURE() << "CefBrowserHost::CreateBrowser() failed";
      FinishTest();
    }
  }

  void DestroyWidgetFirst() {
    EXPECT_UI_THREAD();
    if (timed_out_ || closing_) {
      return;
    }
    if (!browser_) {
      ADD_FAILURE() << "Browser is null before widget destruction";
      DestroyTest();
      return;
    }

#if defined(OS_WIN)
    const HWND host_hwnd = browser_->GetHost()->GetWindowHandle();
    const HWND widget_hwnd = host_hwnd ? ::GetWindow(host_hwnd, GW_CHILD) : nullptr;
    if (!widget_hwnd) {
      ADD_FAILURE() << "Failed to locate child views::Widget HWND";
      DestroyTest();
      return;
    }

    // Destroy only the child views::Widget HWND so the enclosing browser host
    // window (and therefore AlloyBrowserHostImpl and its platform delegate)
    // stays alive when CefNativeWidgetDelegate::WidgetIsZombie() runs.
    const BOOL destroyed = ::DestroyWindow(widget_hwnd);
    EXPECT_TRUE(destroyed);
    if (!destroyed) {
      DestroyTest();
      return;
    }

    widget_close_triggered_.yes();
    EXPECT_FALSE(::IsWindow(widget_hwnd));
    widget_destroyed_.yes();

    RunAfterUITaskRoundTrips(
        kTeardownRoundTrips,
        base::BindOnce(&NativeWidgetShutdownTestHandler::PokeBrowserAndClose,
                       this));
#elif defined(OS_LINUX)
    if (!xdisplay_) {
      ADD_FAILURE() << "X11 display is null";
      DestroyTest();
      return;
    }

    const Atom wm_protocols = XInternAtom(xdisplay_, "WM_PROTOCOLS", False);
    const Atom wm_delete = XInternAtom(xdisplay_, "WM_DELETE_WINDOW", False);
    const ::Window host_window =
        static_cast<::Window>(browser_->GetHost()->GetWindowHandle());
    widget_window_ = FindChildWidgetWindow(xdisplay_, host_window, wm_delete);
    if (widget_window_ == None) {
      ADD_FAILURE() << "Failed to locate child views::Widget X11 window";
      DestroyTest();
      return;
    }

    // Subscribe to StructureNotifyMask on this exact window XID before sending
    // WM_DELETE_WINDOW so we can wait for its specific DestroyNotify rather
    // than re-querying WM_PROTOCOLS on a disappearing window.
    XSelectInput(xdisplay_, widget_window_, StructureNotifyMask);
    XSync(xdisplay_, False);

    // Send WM_DELETE_WINDOW directly to the child views::Widget window so
    // CefWindowX11 (and therefore AlloyBrowserHostImpl and its platform
    // delegate) stays alive when CefNativeWidgetDelegate::WidgetIsZombie()
    // runs.
    XEvent event = {};
    event.xclient.type = ClientMessage;
    event.xclient.send_event = True;
    event.xclient.display = xdisplay_;
    event.xclient.window = widget_window_;
    event.xclient.message_type = wm_protocols;
    event.xclient.format = 32;
    event.xclient.data.l[0] = static_cast<long>(wm_delete);
    event.xclient.data.l[1] = CurrentTime;
    const Status send_status =
        XSendEvent(xdisplay_, widget_window_, False, NoEventMask, &event);
    EXPECT_NE(send_status, 0);
    if (!send_status) {
      DestroyTest();
      return;
    }
    XFlush(xdisplay_);
    widget_close_triggered_.yes();

    WaitForWidgetDestroyNotify(0);
#endif
  }

#if defined(OS_LINUX)
  void WaitForWidgetDestroyNotify(int attempt) {
    EXPECT_UI_THREAD();
    if (timed_out_ || closing_ || !browser_ || !xdisplay_) {
      return;
    }

    while (XPending(xdisplay_) > 0) {
      XEvent event = {};
      XNextEvent(xdisplay_, &event);
      if (event.type == DestroyNotify &&
          event.xdestroywindow.window == widget_window_) {
        widget_destroyed_.yes();
        widget_window_ = None;
        RunAfterUITaskRoundTrips(
            kTeardownRoundTrips,
            base::BindOnce(
                &NativeWidgetShutdownTestHandler::PokeBrowserAndClose, this));
        return;
      }
    }

    if (attempt >= kWaitForWidgetDestroyMaxAttempts) {
      ADD_FAILURE() << "Timed out waiting for child views::Widget DestroyNotify";
      DestroyTest();
      return;
    }

    CefPostDelayedTask(
        TID_UI,
        base::BindOnce(
            &NativeWidgetShutdownTestHandler::WaitForWidgetDestroyNotify, this,
            attempt + 1),
        kWaitForWidgetDestroyPollMs);
  }
#endif  // defined(OS_LINUX)

  void PokeBrowserAndClose() {
    EXPECT_UI_THREAD();
    if (timed_out_ || closing_) {
      return;
    }

    // Smoke-check post-destruction browser host calls while the browser is
    // still alive. (The dangling raw_ptr check itself is enforced by
    // PartitionAlloc during WidgetIsZombie().)
    if (browser_) {
      browser_alive_after_widget_destroy_.yes();
      browser_->GetHost()->SetFocus(true);
      browser_->GetHost()->NotifyMoveOrResizeStarted();
    }

    DestroyTest();
  }

  void FinishTest() {
    EXPECT_UI_THREAD();
    if (test_finished_) {
      return;
    }
    test_finished_ = true;

    DestroyParentWindow();

    if (!timed_out_) {
      SignalTestCompletion();
    }
  }

  void RunAfterUITaskRoundTrips(size_t count, base::OnceClosure callback) {
    EXPECT_UI_THREAD();
    if (count == 0) {
      std::move(callback).Run();
      return;
    }
    CefPostTask(
        TID_UI,
        base::BindOnce(
            &NativeWidgetShutdownTestHandler::RunAfterUITaskRoundTrips, this,
            count - 1, std::move(callback)));
  }

  CefWindowHandle CreateParentWindow() {
    EXPECT_UI_THREAD();
#if defined(OS_WIN)
    const wchar_t kClassName[] = L"ceftests_NativeWidgetShutdownParent";
    const HINSTANCE instance = GetModuleHandle(nullptr);

    WNDCLASSEXW wc = {};
    wc.cbSize = sizeof(wc);
    wc.lpfnWndProc = DefWindowProcW;
    wc.hInstance = instance;
    wc.lpszClassName = kClassName;
    // May fail if the class is already registered; ignored.
    RegisterClassExW(&wc);

    return CreateWindowExW(0, kClassName, L"NativeWidgetShutdownTest",
                           WS_OVERLAPPEDWINDOW | WS_CLIPCHILDREN | WS_VISIBLE,
                           CW_USEDEFAULT, CW_USEDEFAULT, kParentWidth,
                           kParentHeight, nullptr, nullptr, instance, nullptr);
#elif defined(OS_LINUX)
    xdisplay_ = XOpenDisplay(nullptr);
    if (!xdisplay_) {
      return kNullWindowHandle;
    }
    const ::Window window = XCreateSimpleWindow(
        xdisplay_, DefaultRootWindow(xdisplay_), 0, 0, kParentWidth,
        kParentHeight, /*border_width=*/0, /*border=*/0, /*background=*/0);
    XMapWindow(xdisplay_, window);
    // Synchronize so the parent XID is registered on the server before CEF
    // creates its child window over a separate X11 connection.
    XSync(xdisplay_, False);
    return static_cast<CefWindowHandle>(window);
#endif
  }

  void DestroyParentWindow() {
    EXPECT_UI_THREAD();
    if (parent_window_ == kNullWindowHandle) {
      return;
    }
#if defined(OS_WIN)
    ::DestroyWindow(parent_window_);
#elif defined(OS_LINUX)
    if (xdisplay_) {
      XDestroyWindow(xdisplay_, parent_window_);
      XFlush(xdisplay_);
      XCloseDisplay(xdisplay_);
      xdisplay_ = nullptr;
    }
    widget_window_ = None;
#endif
    parent_window_ = kNullWindowHandle;
  }

  CefRefPtr<CefBrowser> browser_;
  CefWindowHandle parent_window_ = kNullWindowHandle;
#if defined(OS_LINUX)
  ::Display* xdisplay_ = nullptr;
  ::Window widget_window_ = None;
#endif
  bool closing_ = false;
  bool test_finished_ = false;
  bool timed_out_ = false;

  IMPLEMENT_REFCOUNTING(NativeWidgetShutdownTestHandler);
};

}  // namespace

// Destroy the views::Widget owned by CefNativeWidgetDelegate while the browser
// (and its CefBrowserPlatformDelegateNativeAura) is still alive.
TEST(NativeWidgetShutdownTest, DestroyWidgetBeforeBrowser) {
#if defined(OS_LINUX)
  if (IsRunningOnWayland()) {
    GTEST_SKIP() << "Requires X11";
  }
#endif

  CefRefPtr<NativeWidgetShutdownTestHandler> handler =
      new NativeWidgetShutdownTestHandler();
  handler->ExecuteTest();

  EXPECT_TRUE(handler->got_load_end_);
  EXPECT_TRUE(handler->widget_close_triggered_);
  EXPECT_TRUE(handler->widget_destroyed_);
  EXPECT_TRUE(handler->browser_alive_after_widget_destroy_);
  EXPECT_TRUE(handler->got_before_close_);

  ReleaseAndWaitForDestructor(handler);
}

#endif  // defined(OS_WIN) || (defined(OS_LINUX) && defined(CEF_TESTS_USE_X11))
