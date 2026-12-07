// Copyright 2026 The Chromium Embedded Framework Authors. All rights reserved.
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

#include <vector>

#include "cef/include/cef_base.h"
#include "testing/gtest/include/gtest/gtest.h"

#if CEF_API_ADDED(CEF_NEXT)

namespace {

// Size of cef_window_info_t before |parent_wayland_surface| was appended.
constexpr size_t kSizeBeforeWaylandSurface =
    offsetof(cef_window_info_t, parent_wayland_surface);

constexpr uintptr_t kPoison = 0x0badc0de0badc0deULL;

// A cef_window_info_t truncated to the older layout, followed by a recognizable
// pattern standing in for whatever the application keeps next to the struct.
class TruncatedWindowInfo {
 public:
  TruncatedWindowInfo() : storage_(sizeof(cef_window_info_t) * 2, 0) {
    auto* poison = reinterpret_cast<uintptr_t*>(storage_.data() +
                                                kSizeBeforeWaylandSurface);
    *poison = kPoison;
    get()->size = kSizeBeforeWaylandSurface;
  }

  cef_window_info_t* get() {
    return reinterpret_cast<cef_window_info_t*>(storage_.data());
  }

 private:
  std::vector<uint8_t> storage_;
};

}  // namespace

TEST(CefWindowInfoLinuxTest, CopyingAnOlderStructDoesNotReadPastIt) {
  TruncatedWindowInfo older;
  older.get()->parent_window = 0x1234;

  CefWindowInfo target;
  target = *older.get();

  EXPECT_EQ(target.parent_window, static_cast<cef_window_handle_t>(0x1234));
  EXPECT_EQ(target.parent_wayland_surface, nullptr);
}

// A reused target must not keep the previous value when a smaller struct is
// assigned over it.
TEST(CefWindowInfoLinuxTest, CopyingAnOlderStructClearsWhatItCannotSet) {
  CefWindowInfo target;
  target.parent_wayland_surface =
      reinterpret_cast<cef_wayland_surface_handle_t>(0x42);

  TruncatedWindowInfo older;
  target = *older.get();

  EXPECT_EQ(target.parent_wayland_surface, nullptr);
}

TEST(CefWindowInfoLinuxTest, CopyingACurrentStructKeepsTheSurface) {
  CefWindowInfo source;
  source.parent_wayland_surface =
      reinterpret_cast<cef_wayland_surface_handle_t>(0x99);

  CefWindowInfo target;
  target = source;

  EXPECT_EQ(target.parent_wayland_surface,
            reinterpret_cast<cef_wayland_surface_handle_t>(0x99));
}

TEST(CefWindowInfoLinuxTest, CopyingStructWithoutXdgParentClearsIt) {
  CefWindowInfo source;
  source.size = offsetof(cef_window_info_t, parent_xdg_surface);
  source.parent_xdg_surface =
      reinterpret_cast<cef_xdg_surface_handle_t>(0x42);
  CefWindowInfo target;
  target.parent_xdg_surface =
      reinterpret_cast<cef_xdg_surface_handle_t>(0x99);
  target = *static_cast<cef_window_info_t*>(&source);
  EXPECT_EQ(target.parent_xdg_surface, nullptr);
}

TEST(CefWindowInfoLinuxTest, CopyingCurrentStructKeepsXdgParent) {
  CefWindowInfo source;
  source.parent_xdg_surface =
      reinterpret_cast<cef_xdg_surface_handle_t>(0x99);
  CefWindowInfo target;
  target = source;
  EXPECT_EQ(target.parent_xdg_surface, source.parent_xdg_surface);
}

#endif  // CEF_API_ADDED(CEF_NEXT)
