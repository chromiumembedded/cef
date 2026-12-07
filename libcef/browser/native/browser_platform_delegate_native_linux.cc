// Copyright 2015 The Chromium Embedded Framework Authors. All rights reserved.
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

#include "cef/libcef/browser/native/browser_platform_delegate_native_linux.h"

#include "base/no_destructor.h"
#include "cef/libcef/browser/alloy/alloy_browser_host_impl.h"
#include "cef/libcef/browser/browser_host_base.h"
#include "cef/libcef/browser/context.h"
#include "cef/libcef/browser/key_event_util.h"
#include "cef/libcef/browser/native/native_widget_delegate.h"
#include "cef/libcef/browser/native/ozone_util_linux.h"
#include "cef/libcef/browser/native/wayland_util_linux.h"
#include "cef/libcef/browser/thread_util.h"
#include "components/input/native_web_keyboard_event.h"
#include "content/browser/renderer_host/render_widget_host_impl.h"
#include "content/public/browser/render_view_host.h"
#include "third_party/blink/public/mojom/renderer_preferences.mojom.h"
#include "ui/display/screen.h"
#include "ui/gfx/font_render_params.h"
#include "ui/gfx/geometry/rect_conversions.h"
#include "ui/views/widget/widget.h"

#if BUILDFLAG(SUPPORTS_OZONE_X11)
#include "cef/libcef/browser/native/window_x11.h"
#include "ui/views/widget/desktop_aura/desktop_window_tree_host_linux.h"
#endif

CefBrowserPlatformDelegateNativeLinux::CefBrowserPlatformDelegateNativeLinux(
    const CefWindowInfo& window_info,
    SkColor background_color)
    : CefBrowserPlatformDelegateNativeAura(window_info, background_color) {}

void CefBrowserPlatformDelegateNativeLinux::BrowserDestroyed(
    CefBrowserHostBase* browser) {
  CefBrowserPlatformDelegateNativeAura::BrowserDestroyed(browser);

  if (host_window_created_) {
    // Release the reference added in CreateHostWindow().
    browser->Release();
  }
}

bool CefBrowserPlatformDelegateNativeLinux::CreateHostWindow() {
  DCHECK(!window_widget_);

  if (window_info_.bounds.width == 0) {
    window_info_.bounds.width = 800;
  }
  if (window_info_.bounds.height == 0) {
    window_info_.bounds.height = 600;
  }

  gfx::Rect rect(window_info_.bounds.x, window_info_.bounds.y,
                 window_info_.bounds.width, window_info_.bounds.height);

#if CEF_API_ADDED(CEF_NEXT)
  if (cef_ozone::IsWayland() || window_info_.parent_wayland_surface) {
    if (!CreateWaylandHostWindow(rect)) {
      return false;
    }
  } else
#endif
  {
    CreateX11HostWindow(rect);
  }

  // As an additional requirement on Linux, we must set the colors for the
  // render widgets in webkit.
  auto prefs = web_contents_->GetMutableRendererPrefs();
  prefs->focus_ring_color = SkColorSetARGB(255, 229, 151, 0);

  prefs->active_selection_bg_color = SkColorSetRGB(30, 144, 255);
  prefs->active_selection_fg_color = SK_ColorWHITE;
  prefs->inactive_selection_bg_color = SkColorSetRGB(200, 200, 200);
  prefs->inactive_selection_fg_color = SkColorSetRGB(50, 50, 50);

  // Set font-related attributes.
  static const gfx::FontRenderParams params(
      gfx::GetFontRenderParams(gfx::FontRenderParamsQuery(), nullptr));
  prefs->should_antialias_text = params.antialiasing;
  prefs->use_subpixel_positioning = params.subpixel_positioning;
  prefs->hinting = params.hinting;
  prefs->use_autohinter = params.autohinter;
  prefs->use_bitmaps = params.use_bitmaps;
  prefs->subpixel_rendering = params.subpixel_rendering;

  web_contents_->SyncRendererPrefs();

  return true;
}

void CefBrowserPlatformDelegateNativeLinux::CreateX11HostWindow(
    const gfx::Rect& rect) {
#if BUILDFLAG(SUPPORTS_OZONE_X11)
  DCHECK(!window_x11_);

  x11::Window parent_window = x11::Window::None;
  if (window_info_.parent_window != kNullWindowHandle) {
    parent_window = static_cast<x11::Window>(window_info_.parent_window);
  }

  // Create a new window object. It will delete itself when the associated X11
  // window is destroyed.
  window_x11_ =
      new CefWindowX11(browser_.get(), parent_window, rect,
                       CefString(&window_info_.window_name).ToString());
  DCHECK_NE(window_x11_->xwindow(), x11::Window::None);
  window_info_.window =
      static_cast<cef_window_handle_t>(window_x11_->xwindow());

  host_window_created_ = true;

  // Add a reference that will be released in BrowserDestroyed().
  browser_->AddRef();

  auto* widget_delegate = new CefNativeWidgetDelegate(
      GetBackgroundColor(), window_x11_->TopLevelAlwaysOnTop(),
      GetBoundsChangedCallback(), GetWidgetDeleteCallback());
  widget_delegate->Init(
      static_cast<gfx::AcceleratedWidget>(window_info_.window), web_contents_,
      gfx::Rect(gfx::Point(), rect.size()));

  window_widget_ = widget_delegate->GetWidget();
  window_widget_->Show();

  window_x11_->Show();
#endif  // BUILDFLAG(SUPPORTS_OZONE_X11)
}

#if CEF_API_ADDED(CEF_NEXT)
bool CefBrowserPlatformDelegateNativeLinux::CreateWaylandHostWindow(
    const gfx::Rect& rect) {
  if (!cef_wayland::HasUsableParent(window_info_)) {
    return false;
  }

  // Unlike CefWindowX11, nothing reports that the host window went away, so
  // the widget's deletion completes the browser teardown.
  auto* widget_delegate = new CefNativeWidgetDelegate(
      GetBackgroundColor(), /*always_on_top=*/false, GetBoundsChangedCallback(),
      base::BindOnce(&CefBrowserPlatformDelegateNativeLinux::OnWidgetDeleted,
                     linux_weak_factory_.GetWeakPtr(),
                     GetWidgetDeleteCallback()));
  {
    cef_wayland::ScopedParentSurface parent(
        window_info_.parent_wayland_surface, window_info_.parent_xdg_surface);
    widget_delegate->Init(parent.widget(), web_contents_, rect);
  }
  window_widget_ = widget_delegate->GetWidget();

  host_window_created_ = true;

  // Add a reference that will be released in BrowserDestroyed().
  browser_->AddRef();

  window_widget_->Show();
  return true;
}

void CefBrowserPlatformDelegateNativeLinux::OnWidgetDeleted(
    base::OnceClosure clear_widget) {
  std::move(clear_widget).Run();
  if (host_window_created_ && browser_) {
    // Results in a call to BrowserDestroyed().
    AlloyBrowserHostImpl::FromBaseChecked(browser_.get())->WindowDestroyed();
  }
}
#endif  // CEF_API_ADDED(CEF_NEXT)

void CefBrowserPlatformDelegateNativeLinux::CloseHostWindow() {
#if BUILDFLAG(SUPPORTS_OZONE_X11)
  if (window_x11_) {
    window_x11_->Close();
    return;
  }
#endif

  // A Wayland subsurface has no window manager close request to wait for.
  if (window_widget_ && !window_widget_->IsClosed()) {
    window_widget_->Close();
  }
}

CefWindowHandle CefBrowserPlatformDelegateNativeLinux::GetHostWindowHandle()
    const {
  if (windowless_handler_) {
    return windowless_handler_->GetParentWindowHandle();
  }
  return window_info_.window;
}

views::Widget* CefBrowserPlatformDelegateNativeLinux::GetWindowWidget() const {
  return window_widget_;
}

void CefBrowserPlatformDelegateNativeLinux::SetFocus(bool setFocus) {
  if (!setFocus) {
    return;
  }

  if (web_contents_) {
    // Give logical focus to the RenderWidgetHostViewAura in the views
    // hierarchy. This does not change the native keyboard focus.
    web_contents_->Focus();
  }

#if BUILDFLAG(SUPPORTS_OZONE_X11)
  if (window_x11_) {
    // Give native focus to the DesktopNativeWidgetAura for the root window.
    // Needs to be done via the ::Window so that keyboard focus is assigned
    // correctly.
    window_x11_->Focus();
  }
#endif  // BUILDFLAG(SUPPORTS_OZONE_X11)
}

void CefBrowserPlatformDelegateNativeLinux::NotifyMoveOrResizeStarted() {
  // Call the parent method to dismiss any existing popups.
  CefBrowserPlatformDelegateNativeAura::NotifyMoveOrResizeStarted();

  if (!web_contents_) {
    return;
  }

#if BUILDFLAG(SUPPORTS_OZONE_X11)
  if (!window_x11_) {
    return;
  }

  views::DesktopWindowTreeHostLinux* tree_host = window_x11_->GetHost();
  if (!tree_host) {
    return;
  }

  // Explicitly set the screen bounds so that WindowTreeHost::*Screen()
  // methods return the correct results.
  const gfx::Rect& bounds = window_x11_->GetBoundsInScreen();
  tree_host->set_screen_bounds(bounds);

  // Send updated screen rectangle information to the renderer process so that
  // popups are displayed in the correct location.
  content::RenderWidgetHostImpl::From(
      web_contents_->GetRenderViewHost()->GetWidget())
      ->SendScreenRects();
#endif  // BUILDFLAG(SUPPORTS_OZONE_X11)
}

void CefBrowserPlatformDelegateNativeLinux::SizeTo(int width, int height) {
#if BUILDFLAG(SUPPORTS_OZONE_X11)
  if (window_x11_) {
    window_x11_->SetBounds(
        gfx::Rect(window_x11_->bounds().origin(), gfx::Size(width, height)));
  }
#endif  // BUILDFLAG(SUPPORTS_OZONE_X11)
}

void CefBrowserPlatformDelegateNativeLinux::SetWindowBounds(
    const gfx::Rect& bounds) {
#if BUILDFLAG(SUPPORTS_OZONE_X11)
  if (window_x11_) {
    const float scale = display::Screen::Get()
                            ->GetDisplayNearestWindow(
                                window_widget_->GetNativeWindow())
                            .device_scale_factor();
    window_x11_->SetBounds(gfx::ScaleToEnclosingRect(bounds, scale));
    return;
  }
#endif

  if (window_widget_) {
    window_widget_->SetBounds(bounds);
  }
}

void CefBrowserPlatformDelegateNativeLinux::ViewText(const std::string& text) {
  char buff[] = "/tmp/CEFSourceXXXXXX";
  int fd = mkstemp(buff);

  if (fd == -1) {
    return;
  }

  FILE* srcOutput = fdopen(fd, "w+");
  if (!srcOutput) {
    return;
  }

  if (fputs(text.c_str(), srcOutput) < 0) {
    fclose(srcOutput);
    return;
  }

  fclose(srcOutput);

  std::string newName(buff);
  newName.append(".txt");
  if (rename(buff, newName.c_str()) != 0) {
    return;
  }

  std::string openCommand("xdg-open ");
  openCommand += newName;

  [[maybe_unused]] int result = system(openCommand.c_str());
}

bool CefBrowserPlatformDelegateNativeLinux::HandleKeyboardEvent(
    const input::NativeWebKeyboardEvent& event) {
  // TODO(cef): Is something required here to handle shortcut keys?
  return false;
}

CefEventHandle CefBrowserPlatformDelegateNativeLinux::GetEventHandle(
    const input::NativeWebKeyboardEvent& event) const {
  // TODO(cef): We need to return an XEvent* from this method, but
  // |event.os_event->native_event()| now returns a ui::Event* instead.
  // See https://crbug.com/965991.
  return nullptr;
}

// DEPRECATED: Retained for the legacy SendKeyEvent native key/IME path.
// Unified input uses SendKeyboardEvent with a resolved portable snapshot.
ui::KeyEvent CefBrowserPlatformDelegateNativeLinux::TranslateUiKeyEvent(
    const CefKeyEvent& key_event) const {
  return GetLegacyUiKeyEvent(key_event, GetEventTimeStamp());
}

// DEPRECATED: Legacy SendKeyEvent conversion; use
// TranslateWebKeyboardInputEvent for unified keyboard input.
input::NativeWebKeyboardEvent
CefBrowserPlatformDelegateNativeLinux::TranslateWebKeyEvent(
    const CefKeyEvent& key_event) const {
  return GetLegacyWebKeyEvent(key_event, GetEventTimeStamp());
}
