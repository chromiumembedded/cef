// Copyright (c) 2026 The Chromium Embedded Framework Authors. All rights
// reserved. Use of this source code is governed by a BSD-style license that
// can be found in the LICENSE file.

#ifndef CEF_TESTS_CEFTESTS_TEST_APPLICATION_H_
#define CEF_TESTS_CEFTESTS_TEST_APPLICATION_H_
#pragma once

#include "include/cef_app.h"
#include "include/cef_browser.h"
#include "include/cef_client.h"
#include "include/cef_command_line.h"
#include "include/views/cef_browser_view.h"
#include "include/views/cef_window.h"

class TestHandler;

// Application integration points for embedders reusing the shared test harness.
// Link exactly one implementation of each function. Ordinary ceftests uses
// test_application.cc for browser-process setup and quit dispatch, and
// test_browser.cc for the browser creation hook. The latter is also linked by
// the macOS renderer helper, which shares TestHandler but not browser app
// setup.
namespace test_application {

CefRefPtr<CefApp> CreateBrowserProcessApp();
void PopulateSettings(CefRefPtr<CefCommandLine> command_line,
                      CefSettings& settings);

// Called on the UI thread after tests and test-server shutdown complete.
void QuitMessageLoop();

// Called on the UI thread before TestHandler's ordinary Views creation path.
// Return false to use that path unchanged. Return true only when the embedder
// has accepted responsibility for creation using the supplied delegates, which
// preserve TestHandler's window/browser orchestration. The window must contain
// the BrowserView before window_delegate->OnWindowCreated is called.
// Arguments are borrowed for this call; asynchronous implementations must
// retain/copy what they need. Native creation, custom creation in individual
// tests and pooled browser creation do not pass through this hook. Isolated
// fallback creation from the reusable browser harness does use this hook.
bool TryCreateBrowser(TestHandler* handler,
                      CefRefPtr<CefClient> client,
                      const CefString& url,
                      const CefBrowserSettings& settings,
                      CefRefPtr<CefDictionaryValue> extra_info,
                      CefRefPtr<CefRequestContext> request_context,
                      const CefSize& window_size,
                      CefRefPtr<CefBrowserViewDelegate> browser_view_delegate,
                      CefRefPtr<CefWindowDelegate> window_delegate);

}  // namespace test_application

#endif  // CEF_TESTS_CEFTESTS_TEST_APPLICATION_H_
