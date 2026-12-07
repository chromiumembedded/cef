// Copyright 2026 The Chromium Embedded Framework Authors. All rights reserved.
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

#include "cef/libcef/browser/native/ozone_util_linux.h"

#include <string_view>

#include "ui/base/ozone_buildflags.h"
#include "ui/ozone/platform_selection.h"

namespace cef_ozone {

namespace {

bool IsPlatform(std::string_view name) {
  const char* selected = ui::GetOzonePlatformName();
  return selected && name == selected;
}

}  // namespace

bool IsX11() {
#if BUILDFLAG(SUPPORTS_OZONE_X11)
  return IsPlatform("x11");
#else
  return false;
#endif
}

bool IsWayland() {
#if BUILDFLAG(SUPPORTS_OZONE_WAYLAND)
  return IsPlatform("wayland");
#else
  return false;
#endif
}

}  // namespace cef_ozone
