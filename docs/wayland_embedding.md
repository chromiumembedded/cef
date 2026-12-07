# Wayland window embedding

On Linux, an application can host a windowed CEF browser inside its own
Wayland surface. The application and CEF must share a Wayland connection:
surfaces on different connections cannot form a subsurface relationship.

## Set up the connection

Create the application's `wl_display` before calling `CefInitialize` and set
`CefSettings.wayland_display` to that connection. Keep it alive until after
`CefShutdown`. CEF uses a separate event queue and does not disconnect the
application's display; the application remains responsible for dispatching its
own events.

This embedding path requires the Wayland Ozone platform and a windowed browser.
X11 and windowless rendering use different paths.

## Create and resize the browser

Set `CefWindowInfo.parent_wayland_surface` to the host `wl_surface` on the
shared connection before creating a windowed browser. Set `bounds` in
density-independent pixels relative to that surface. Keep the parent surface
alive until the browser is destroyed.

When the application layout changes, call `CefBrowserHost::SetWindowBounds`
with the new bounds. The browser does not automatically follow changes to the
parent surface's size or position. This method does not apply to windowless
or Views-hosted browsers.

## Menu popups

The application can also set `CefWindowInfo.parent_xdg_surface` to the
`xdg_surface` associated with its parent `wl_surface`. Keep it alive until the
browser is destroyed. Its window geometry origin must match the `wl_surface`
origin. With this optional parent, menus can use `xdg_popup`.

Without an `xdg_surface`, menus fall back to subsurfaces. Those popups are
clipped to the host and do not grab input.

## Example

The GTK `cefclient` implementation demonstrates sharing the display and
providing a parent surface in
[`cefclient_gtk.cc`](../tests/cefclient/cefclient_gtk.cc) and
[`browser_window_std_gtk.cc`](../tests/cefclient/browser/browser_window_std_gtk.cc).
It does not provide an `xdg_surface`, so its menus use the subsurface fallback.
