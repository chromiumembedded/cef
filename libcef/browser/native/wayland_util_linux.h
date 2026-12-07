// Copyright 2026 The Chromium Embedded Framework Authors. All rights reserved.
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

#ifndef CEF_LIBCEF_BROWSER_NATIVE_WAYLAND_UTIL_LINUX_H_
#define CEF_LIBCEF_BROWSER_NATIVE_WAYLAND_UTIL_LINUX_H_
#pragma once

#include "cef/include/internal/cef_linux.h"
#include "ui/gfx/native_ui_types.h"

namespace cef_wayland {

#if CEF_API_ADDED(CEF_NEXT)
// Hands the client's Wayland connection to Ozone. Must run before Ozone
// starts, which happens during CefInitialize. May be called from any thread.
void SetExternalDisplay(cef_wayland_display_handle_t display);

// Returns false, after logging the reason, if a windowed browser cannot be
// created with the parent named by |window_info| on the active Ozone platform.
bool HasUsableParent(const CefWindowInfo& window_info);

// Names the client's surface with a gfx::AcceleratedWidget, which is how a
// parent is passed to views. Ozone resolves it while the widget is
// initialized, so it only needs to outlive views::Widget::Init().
class ScopedParentSurface {
 public:
  ScopedParentSurface(cef_wayland_surface_handle_t parent,
                      cef_xdg_surface_handle_t xdg_parent);
  ScopedParentSurface(const ScopedParentSurface&) = delete;
  ScopedParentSurface& operator=(const ScopedParentSurface&) = delete;
  ~ScopedParentSurface();

  gfx::AcceleratedWidget widget() const { return widget_; }

 private:
  gfx::AcceleratedWidget widget_ = gfx::kNullAcceleratedWidget;
};
#endif

}  // namespace cef_wayland

#endif  // CEF_LIBCEF_BROWSER_NATIVE_WAYLAND_UTIL_LINUX_H_
