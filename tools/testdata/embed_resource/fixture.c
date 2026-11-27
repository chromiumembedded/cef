// Copyright (c) 2026 The Chromium Embedded Framework Authors. All rights
// reserved. Use of this source code is governed by a BSD-style license that
// can be found in the LICENSE file.

// No CRT, SDK headers, or imports. Returning from the process entry point
// gives the native smoke test a recognizable exit status.
int entry(void) {
  return 42;
}

__declspec(dllexport) int fixture_value(void) {
  return 42;
}
