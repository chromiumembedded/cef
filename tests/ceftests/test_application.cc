// Copyright (c) 2026 The Chromium Embedded Framework Authors. All rights
// reserved. Use of this source code is governed by a BSD-style license that
// can be found in the LICENSE file.

#include "tests/ceftests/test_application.h"

#include "include/wrapper/cef_helpers.h"
#include "tests/shared/browser/client_app_browser.h"
#include "tests/shared/browser/main_message_loop.h"

namespace test_application {

CefRefPtr<CefApp> CreateBrowserProcessApp() {
  return new client::ClientAppBrowser();
}

void PopulateSettings(CefRefPtr<CefCommandLine> command_line,
                      CefSettings& settings) {
  client::ClientAppBrowser::PopulateSettings(command_line, settings);
}

void QuitMessageLoop() {
  CEF_REQUIRE_UI_THREAD();
  client::MainMessageLoop* message_loop = client::MainMessageLoop::Get();
  if (message_loop) {
    message_loop->Quit();
  } else {
    CefQuitMessageLoop();
  }
}

}  // namespace test_application
