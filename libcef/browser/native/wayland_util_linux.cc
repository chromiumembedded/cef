// Copyright 2026 The Chromium Embedded Framework Authors. All rights reserved.
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

#include "cef/libcef/browser/native/wayland_util_linux.h"

#include "base/logging.h"
#include "cef/libcef/browser/native/ozone_util_linux.h"
#include "ui/base/ozone_buildflags.h"

#if BUILDFLAG(SUPPORTS_OZONE_WAYLAND)
#include "ui/ozone/platform/wayland/wayland_embedder.h"
#endif

#if CEF_API_ADDED(CEF_NEXT)

namespace cef_wayland {

void SetExternalDisplay(cef_wayland_display_handle_t display) {
#if BUILDFLAG(SUPPORTS_OZONE_WAYLAND)
  ui::SetExternalWaylandDisplay(static_cast<wl_display*>(display));
#endif
}

bool HasUsableParent(const CefWindowInfo& window_info) {
  const bool is_wayland = cef_ozone::IsWayland();
  if (!is_wayland && !window_info.parent_wayland_surface) {
    return true;
  }
  if (!is_wayland) {
    LOG(ERROR) << "CefWindowInfo.parent_wayland_surface requires the Wayland "
                  "Ozone platform. Use parent_window with X11.";
    return false;
  }
  if (!window_info.parent_wayland_surface) {
    LOG(ERROR) << "A windowed browser on Wayland requires "
                  "CefWindowInfo.parent_wayland_surface. parent_window is "
                  "only used with X11.";
    return false;
  }
#if BUILDFLAG(SUPPORTS_OZONE_WAYLAND)
  wl_display* external = ui::GetExternalWaylandDisplay();
  if (!external || ui::GetWaylandDisplay() != external) {
    LOG(ERROR) << "CefWindowInfo.parent_wayland_surface requires "
                  "CefSettings.wayland_display to be the connection that owns "
                  "the surface.";
    return false;
  }
#endif
  return true;
}

ScopedParentSurface::ScopedParentSurface(cef_wayland_surface_handle_t parent,
                                         cef_xdg_surface_handle_t xdg_parent) {
#if BUILDFLAG(SUPPORTS_OZONE_WAYLAND)
  widget_ =
      ui::RegisterForeignWaylandSurface(static_cast<wl_surface*>(parent));
  if (widget_ != gfx::kNullAcceleratedWidget && xdg_parent) {
    ui::RegisterForeignXdgSurface(static_cast<wl_surface*>(parent),
                                  static_cast<xdg_surface*>(xdg_parent));
  }
#endif
}

ScopedParentSurface::~ScopedParentSurface() {
#if BUILDFLAG(SUPPORTS_OZONE_WAYLAND)
  if (widget_ != gfx::kNullAcceleratedWidget) {
    ui::UnregisterForeignWaylandSurface(widget_);
  }
#endif
}

}  // namespace cef_wayland

CEF_EXPORT cef_wayland_display_handle_t cef_get_wayland_display() {
#if BUILDFLAG(SUPPORTS_OZONE_WAYLAND)
  return ui::GetWaylandDisplay();
#else
  return nullptr;
#endif
}

#endif  // CEF_API_ADDED(CEF_NEXT)
