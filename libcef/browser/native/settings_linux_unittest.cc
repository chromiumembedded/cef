// Copyright 2026 The Chromium Embedded Framework Authors. All rights reserved.
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

#include <cstring>
#include <vector>

#include "cef/include/cef_base.h"
#include "testing/gtest/include/gtest/gtest.h"

#if CEF_API_ADDED(CEF_NEXT)

namespace {

// Size of cef_settings_t before |wayland_display| was appended. |size| is the
// only thing that tells CEF an application was built against that layout, so
// copying the new member without consulting it reads past what the caller owns.
constexpr size_t kSizeBeforeWaylandDisplay =
    offsetof(cef_settings_t, wayland_display);

constexpr uintptr_t kPoison = 0x0badc0de0badc0deULL;

// A cef_settings_t truncated to the older layout, with a recognizable pattern
// in the memory right after it standing in for whatever the application keeps
// next to the struct.
class TruncatedSettings {
 public:
  TruncatedSettings() : storage_(sizeof(cef_settings_t) * 2, 0) {
    auto* poison = reinterpret_cast<uintptr_t*>(storage_.data() +
                                                kSizeBeforeWaylandDisplay);
    *poison = kPoison;
    get()->size = kSizeBeforeWaylandDisplay;
  }

  cef_settings_t* get() {
    return reinterpret_cast<cef_settings_t*>(storage_.data());
  }

 private:
  std::vector<uint8_t> storage_;
};

}  // namespace

TEST(CefSettingsLinuxTest, CopyingAnOlderStructDoesNotReadPastIt) {
  TruncatedSettings older;
  older.get()->no_sandbox = 1;

  CefSettings target;
  target = *older.get();

  EXPECT_TRUE(target.no_sandbox);
  EXPECT_EQ(target.wayland_display, nullptr);
  EXPECT_NE(reinterpret_cast<uintptr_t>(target.wayland_display), kPoison);
}

// A reused target must not keep the previous value when a smaller struct is
// assigned over it.
TEST(CefSettingsLinuxTest, CopyingAnOlderStructClearsWhatItCannotSet) {
  CefSettings target;
  target.wayland_display = reinterpret_cast<cef_wayland_display_handle_t>(0x42);

  TruncatedSettings older;
  target = *older.get();

  EXPECT_EQ(target.wayland_display, nullptr);
}

TEST(CefSettingsLinuxTest, CopyingACurrentStructKeepsTheDisplay) {
  CefSettings source;
  source.wayland_display = reinterpret_cast<cef_wayland_display_handle_t>(0x99);

  CefSettings target;
  target = source;

  EXPECT_EQ(target.wayland_display,
            reinterpret_cast<cef_wayland_display_handle_t>(0x99));
}

#endif  // CEF_API_ADDED(CEF_NEXT)
