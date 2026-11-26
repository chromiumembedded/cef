// Copyright (c) 2026 The Chromium Embedded Framework Authors. All rights
// reserved. Use of this source code is governed by a BSD-style license that
// can be found in the LICENSE file.

#include "tests/ceftests/test_application.h"

namespace test_application {

bool TryCreateBrowser(TestHandler* handler,
                      CefRefPtr<CefClient> client,
                      const CefString& url,
                      const CefBrowserSettings& settings,
                      CefRefPtr<CefDictionaryValue> extra_info,
                      CefRefPtr<CefRequestContext> request_context,
                      const CefSize& window_size,
                      CefRefPtr<CefBrowserViewDelegate> browser_view_delegate,
                      CefRefPtr<CefWindowDelegate> window_delegate) {
  // Keep the ordinary TestHandler creation path, including its Views delegates.
  return false;
}

}  // namespace test_application
