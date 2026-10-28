// Copyright 2026 The Chromium Embedded Framework Authors. All rights reserved.
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

#include "cef/libcef/browser/native/wayland_util_linux.h"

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

}  // namespace cef_wayland

CEF_EXPORT cef_wayland_display_handle_t cef_get_wayland_display() {
#if BUILDFLAG(SUPPORTS_OZONE_WAYLAND)
  return ui::GetWaylandDisplay();
#else
  return nullptr;
#endif
}

#endif  // CEF_API_ADDED(CEF_NEXT)
