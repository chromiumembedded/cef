// Copyright (c) 2026 The Chromium Embedded Framework Authors. All rights
// reserved. Use of this source code is governed by a BSD-style license that
// can be found in the LICENSE file.

#include "include/cef_command_handler.h"
#include "include/cef_id_mappers.h"
#include "include/cef_request_context_handler.h"
#include "tests/ceftests/test_handler.h"
#include "tests/gtest/include/gtest/gtest.h"

namespace {

const char kCommandTestUrl[] = "https://tests-command-handler/test.html";

class ChromeCommandTestHandler : public TestHandler, public CefCommandHandler {
 public:
  void RunTest() override {
    SetUseViews(true);
    SetUseAlloyStyle(false, false);
    command_id_ = cef_id_for_command_id_name("IDC_ZOOM_PLUS");
    EXPECT_GT(command_id_, 0);

    AddResource(kCommandTestUrl, "<html><body>Command test</body></html>",
                "text/html");

    // Keep zoom preferences local to this test and avoid notification UI.
    CefRequestContextSettings context_settings;
    auto context = CefRequestContext::CreateContext(context_settings, nullptr);
    CefBrowserSettings settings;
    settings.chrome_zoom_bubble = STATE_DISABLED;
    CreateBrowserWithSettings(kCommandTestUrl, settings, context);
    SetTestTimeout();
  }

  CefRefPtr<CefCommandHandler> GetCommandHandler() override { return this; }

  bool OnChromeCommand(CefRefPtr<CefBrowser> browser,
                       int command_id,
                       cef_window_open_disposition_t disposition) override {
    if (command_id != command_id_) {
      return false;
    }

    EXPECT_TRUE(browser->IsSame(GetBrowser()));
    EXPECT_EQ(CEF_WOD_CURRENT_TAB, disposition);
    EXPECT_LT(command_count_, 2);
    // Handle the first invocation; let the second execute its default Action.
    return ++command_count_ == 1;
  }

  void OnLoadEnd(CefRefPtr<CefBrowser> browser,
                 CefRefPtr<CefFrame> frame,
                 int httpStatusCode) override {
    if (!frame->IsMain()) {
      return;
    }

    EXPECT_FALSE(got_load_end_);
    got_load_end_.yes();
    auto host = browser->GetHost();
    EXPECT_TRUE(host->CanExecuteChromeCommand(command_id_));
    const double initial_zoom = host->GetZoomLevel();

    // Action-backed commands must be intercepted before Action dispatch.
    host->ExecuteChromeCommand(command_id_, CEF_WOD_CURRENT_TAB);
    EXPECT_EQ(1, command_count_);
    EXPECT_DOUBLE_EQ(initial_zoom, host->GetZoomLevel());

    host->ExecuteChromeCommand(command_id_, CEF_WOD_CURRENT_TAB);
    EXPECT_EQ(2, command_count_);
    EXPECT_GT(host->GetZoomLevel(), initial_zoom);

    DestroyTest();
  }

  void DestroyTest() override {
    EXPECT_TRUE(got_load_end_);
    EXPECT_EQ(2, command_count_);
    TestHandler::DestroyTest();
  }

 private:
  int command_id_ = -1;
  int command_count_ = 0;
  TrackCallback got_load_end_;

  IMPLEMENT_REFCOUNTING(ChromeCommandTestHandler);
};

}  // namespace

TEST(CommandHandlerTest, OnChromeCommand) {
  CefRefPtr<ChromeCommandTestHandler> handler = new ChromeCommandTestHandler();
  handler->ExecuteTest();
  ReleaseAndWaitForDestructor(handler);
}
