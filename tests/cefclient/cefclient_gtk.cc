// Copyright (c) 2013 The Chromium Embedded Framework Authors. All rights
// reserved. Use of this source code is governed by a BSD-style license that
// can be found in the LICENSE file.

#if defined(CEF_TESTS_USE_X11)
#include <X11/Xlib.h>
#include <gdk/gdkx.h>
#endif
#include <gtk/gtk.h>
#if defined(GDK_WINDOWING_WAYLAND)
#include <gdk/gdkwayland.h>
#endif
#undef Success     // Definition conflicts with cef_message_router.h
#undef RootWindow  // Definition conflicts with root_window.h

#include <fcntl.h>
#include <stdlib.h>
#include <unistd.h>
#include <wayland-client.h>

#include <memory>
#include <string>

#include "include/base/cef_logging.h"
#include "include/cef_app.h"
#include "include/cef_command_line.h"
#include "include/wrapper/cef_helpers.h"
#include "tests/cefclient/browser/main_context_impl.h"
#include "tests/cefclient/browser/main_message_loop_multithreaded_gtk.h"
#include "tests/cefclient/browser/test_runner.h"
#include "tests/shared/browser/client_app_browser.h"
#include "tests/shared/browser/main_message_loop_external_pump.h"
#include "tests/shared/browser/main_message_loop_std.h"
#include "tests/shared/browser/osr_gl_linux.h"
#include "tests/shared/browser/util_linux.h"
#include "tests/shared/common/client_app_other.h"
#include "tests/shared/common/client_switches.h"
#include "tests/shared/renderer/client_app_renderer.h"

namespace client {
namespace {

#if defined(CEF_TESTS_USE_X11)
int XErrorHandlerImpl(Display* display, XErrorEvent* event) {
  LOG(WARNING) << "X error received: " << "type " << event->type << ", "
               << "serial " << event->serial << ", " << "error_code "
               << static_cast<int>(event->error_code) << ", " << "request_code "
               << static_cast<int>(event->request_code) << ", " << "minor_code "
               << static_cast<int>(event->minor_code);
  return 0;
}

int XIOErrorHandlerImpl(Display* display) {
  return 0;
}
#endif  // defined(CEF_TESTS_USE_X11)

void TerminationSignalHandler(int signatl) {
  LOG(ERROR) << "Received termination signal: " << signatl;
  MainContext::Get()->GetRootWindowManager()->CloseAllWindows(true);
}

NO_STACK_PROTECTOR
int RunMain(int argc, char* argv[]) {
  // Create a copy of |argv| on Linux because Chromium mangles the value
  // internally (see issue #620).
  CefScopedArgArray scoped_arg_array(argc, argv);
  char** argv_copy = scoped_arg_array.array();

  CefMainArgs main_args(argc, argv);

  // Parse command-line arguments.
  CefRefPtr<CefCommandLine> command_line = CefCommandLine::CreateCommandLine();
  command_line->InitFromArgv(argc, argv);

  // Create a ClientApp of the correct type.
  CefRefPtr<CefApp> app;
  ClientApp::ProcessType process_type = ClientApp::GetProcessType(command_line);
  if (process_type == ClientApp::BrowserProcess) {
    app = new ClientAppBrowser();
  } else if (process_type == ClientApp::RendererProcess ||
             process_type == ClientApp::ZygoteProcess) {
    // On Linux the zygote process is used to spawn other process types. Since
    // we don't know what type of process it will be give it the renderer
    // client.
    app = new ClientAppRenderer();
  } else if (process_type == ClientApp::OtherProcess) {
    app = new ClientAppOther();
  }

  // Execute the secondary process, if any.
  int exit_code = CefExecuteProcess(main_args, app, nullptr);
  if (exit_code >= 0) {
    return exit_code;
  }

  // Create the main context object.
  auto context = std::make_unique<MainContextImpl>(command_line, true);

#if !defined(CEF_TESTS_USE_X11)
  // Native parent windows and OSR rendering with the X11 Ozone platform
  // require X11 support.
  if (!IsRunningOnWayland(command_line)) {
    LOG(ERROR) << "The X11 Ozone platform requires cef_use_x11=true. Run with "
                  "--ozone-platform=wayland.";
    return 1;
  }
#endif  // !defined(CEF_TESTS_USE_X11)

  // Windowed browsers on Wayland are created inside the GTK window's surface,
  // which requires CEF to share GTK's Wayland connection.
  const bool use_wayland_parent =
      !context->UseViewsGlobal() &&
      !command_line->HasSwitch(switches::kOffScreenRenderingEnabled) &&
      IsRunningOnWayland(command_line);

  // Off-screen rendering draws with OpenGL via EGL, which is loaded at runtime.
  if (command_line->HasSwitch(switches::kOffScreenRenderingEnabled) &&
      !gl::GetApi()) {
    LOG(ERROR) << "Off-screen rendering requires EGL and OpenGL 3.3 "
                  "(libEGL.so.1). See the previous error for details.";
    return 1;
  }

  // Off-screen rendering uses GtkGLArea on Wayland. Chromium disables GDK's
  // OpenGL support while initializing GTK unless GDK_GL is already set, and an
  // empty value keeps the default behavior.
  if (command_line->HasSwitch(switches::kOffScreenRenderingEnabled)) {
    setenv("GDK_GL", "", /*overwrite=*/0);
  }

  CefSettings settings;

// When generating projects with CMake the CEF_USE_SANDBOX value will be defined
// automatically. Pass -DUSE_SANDBOX=OFF to the CMake command-line to disable
// use of the sandbox.
#if !defined(CEF_USE_SANDBOX)
  settings.no_sandbox = true;
#endif

  // Populate the settings based on command line arguments.
  context->PopulateSettings(&settings);

  if (use_wayland_parent) {
#if defined(GDK_WINDOWING_WAYLAND) && CEF_API_ADDED(CEF_NEXT)
    // The connection must exist before CefInitialize, so GTK is initialized
    // first in this mode.
    gdk_set_allowed_backends("wayland");
    gtk_init(&argc, &argv_copy);
    GdkDisplay* display = gdk_display_get_default();
    if (!display || !GDK_IS_WAYLAND_DISPLAY(display)) {
      LOG(ERROR) << "Failed to open a Wayland display with GTK.";
      return 1;
    }
    settings.wayland_display = gdk_wayland_display_get_wl_display(display);

    // GTK opened this connection before CefExecuteProcess spawned the
    // zygote. Without CLOEXEC the socket fd leaks into forked child
    // processes, which then race the browser process for responses on the
    // same connection.
    wl_display* wl = static_cast<wl_display*>(settings.wayland_display);
    const int wl_fd = wl_display_get_fd(wl);
    int flags = fcntl(wl_fd, F_GETFD);
    if (flags == -1 || fcntl(wl_fd, F_SETFD, flags | FD_CLOEXEC) == -1) {
      LOG(ERROR) << "Failed to set FD_CLOEXEC on the Wayland display fd.";
      return 1;
    }
#else
    LOG(ERROR) << "Native parent windows on Wayland are not supported by this "
                  "build. Run with --ozone-platform=x11 (uses XWayland) or "
                  "without --use-native.";
    return 1;
#endif
  }

  // Create the main message loop object.
  std::unique_ptr<MainMessageLoop> message_loop;
  if (settings.multi_threaded_message_loop) {
    message_loop.reset(new MainMessageLoopMultithreadedGtk);
  } else if (settings.external_message_pump) {
    message_loop = MainMessageLoopExternalPump::Create();
  } else {
    message_loop.reset(new MainMessageLoopStd);
  }

  // Initialize the CEF browser process. May return false if initialization
  // fails or if early exit is desired (for example, due to process singleton
  // relaunch behavior).
  if (!context->Initialize(main_args, settings, app, nullptr)) {
    return CefGetExitCode();
  }

  // Use the GDK backend that matches the Ozone platform. Chromium already
  // initializes GTK with the matching backend unless GtkUi is disabled (for
  // example, with multi-threaded message loop mode). The global command line
  // includes switches added during CEF initialization.
  if (!use_wayland_parent) {
    gdk_set_allowed_backends(
        IsRunningOnWayland(CefCommandLine::GetGlobalCommandLine()) ? "wayland"
                                                                   : "x11");

    // The Chromium sandbox requires that there only be a single thread during
    // initialization. Therefore initialize GTK after CEF.
    gtk_init(&argc, &argv_copy);
  }

  // Install xlib error handlers so that the application won't be terminated
  // on non-fatal errors. Must be done after initializing GTK.
#if defined(CEF_TESTS_USE_X11)
  if (GDK_IS_X11_DISPLAY(gdk_display_get_default())) {
    XSetErrorHandler(XErrorHandlerImpl);
    XSetIOErrorHandler(XIOErrorHandlerImpl);
  }
#endif

  // Install a signal handler so we clean up after ourselves.
  signal(SIGINT, TerminationSignalHandler);
  signal(SIGTERM, TerminationSignalHandler);

  // Register scheme handlers.
  test_runner::RegisterSchemeHandlers();

  auto window_config = std::make_unique<RootWindowConfig>();
  window_config->always_on_top =
      command_line->HasSwitch(switches::kAlwaysOnTop);
  window_config->with_osr =
      settings.windowless_rendering_enabled ? true : false;

  // Create the first window.
  context->GetRootWindowManager()->CreateRootWindow(std::move(window_config));

  // Run the message loop. This will block until Quit() is called.
  int result = message_loop->Run();

  // Shut down CEF.
  context->Shutdown();

  // Release objects in reverse order of creation.
  message_loop.reset();
  context.reset();

  return result;
}

}  // namespace
}  // namespace client

// Program entry point function.
NO_STACK_PROTECTOR
int main(int argc, char* argv[]) {
  return client::RunMain(argc, argv);
}
