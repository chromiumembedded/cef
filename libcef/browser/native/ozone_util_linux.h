// Copyright 2026 The Chromium Embedded Framework Authors. All rights reserved.
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

#ifndef CEF_LIBCEF_BROWSER_NATIVE_OZONE_UTIL_LINUX_H_
#define CEF_LIBCEF_BROWSER_NATIVE_OZONE_UTIL_LINUX_H_
#pragma once

namespace cef_ozone {

// The SUPPORTS_OZONE_* build flags only say which platforms were compiled in.
// These report the platform selected at runtime and must only be called after
// Ozone has been initialized.
bool IsX11();
bool IsWayland();

}  // namespace cef_ozone

#endif  // CEF_LIBCEF_BROWSER_NATIVE_OZONE_UTIL_LINUX_H_
