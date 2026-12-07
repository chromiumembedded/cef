// Copyright 2015 The Chromium Embedded Framework Authors. All rights reserved.
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

#ifndef CEF_LIBCEF_BROWSER_NATIVE_BROWSER_PLATFORM_DELEGATE_NATIVE_LINUX_H_
#define CEF_LIBCEF_BROWSER_NATIVE_BROWSER_PLATFORM_DELEGATE_NATIVE_LINUX_H_

#include "base/memory/raw_ptr.h"
#include "base/memory/weak_ptr.h"
#include "cef/libcef/browser/native/browser_platform_delegate_native_aura.h"
#include "ui/base/ozone_buildflags.h"

#if BUILDFLAG(SUPPORTS_OZONE_X11)
class CefWindowX11;
#endif

// Windowed browser implementation for Linux.
class CefBrowserPlatformDelegateNativeLinux
    : public CefBrowserPlatformDelegateNativeAura {
 public:
  CefBrowserPlatformDelegateNativeLinux(const CefWindowInfo& window_info,
                                        SkColor background_color);

  // CefBrowserPlatformDelegate methods:
  void BrowserDestroyed(CefBrowserHostBase* browser) override;
  bool CreateHostWindow() override;
  void CloseHostWindow() override;
  CefWindowHandle GetHostWindowHandle() const override;
  views::Widget* GetWindowWidget() const override;
  void SetFocus(bool setFocus) override;
  void NotifyMoveOrResizeStarted() override;
  void SizeTo(int width, int height) override;
  void SetWindowBounds(const gfx::Rect& bounds) override;
  void ViewText(const std::string& text) override;
  bool HandleKeyboardEvent(const input::NativeWebKeyboardEvent& event) override;
  CefEventHandle GetEventHandle(
      const input::NativeWebKeyboardEvent& event) const override;

  // CefBrowserPlatformDelegateNativeAura methods:
  // DEPRECATED: Retained for the legacy SendKeyEvent native key/IME path.
  // Unified input uses SendKeyboardEvent with a resolved portable snapshot.
  ui::KeyEvent TranslateUiKeyEvent(const CefKeyEvent& key_event) const override;
  // DEPRECATED: Legacy SendKeyEvent conversion; use
  // TranslateWebKeyboardInputEvent for unified keyboard input.
  input::NativeWebKeyboardEvent TranslateWebKeyEvent(
      const CefKeyEvent& key_event) const override;

 private:
  void CreateX11HostWindow(const gfx::Rect& rect);
#if CEF_API_ADDED(CEF_NEXT)
  bool CreateWaylandHostWindow(const gfx::Rect& rect);
  void OnWidgetDeleted(base::OnceClosure clear_widget);
#endif

  // True if the host window has been created.
  bool host_window_created_ = false;

#if BUILDFLAG(SUPPORTS_OZONE_X11)
  raw_ptr<CefWindowX11> window_x11_ = nullptr;
#endif

  base::WeakPtrFactory<CefBrowserPlatformDelegateNativeLinux>
      linux_weak_factory_{this};
};

#endif  // CEF_LIBCEF_BROWSER_NATIVE_BROWSER_PLATFORM_DELEGATE_NATIVE_LINUX_H_
