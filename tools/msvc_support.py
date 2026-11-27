# Copyright (c) 2026 The Chromium Embedded Framework Authors. All rights
# reserved. Use of this source code is governed by a BSD-style license that
# can be found in the LICENSE file.
"""Discover host-native MSVC and Windows SDK tools for selected targets.

Importing this module does not inspect the host or installed tools. Discovery
requires Windows and supports native x86, x64 and ARM64 hosts, including when
Python runs under emulation. Callers choose their target architecture sequence.
"""

import ctypes
import os
import subprocess

ARCHITECTURES = ('x86', 'x64', 'arm64')


def host_architecture():
  """Identify native Windows architecture even when Python runs emulated."""
  kernel = ctypes.WinDLL('kernel32', use_last_error=True)
  kernel.GetCurrentProcess.argtypes = []
  kernel.GetCurrentProcess.restype = ctypes.c_void_p
  query = kernel.IsWow64Process2
  query.argtypes = [
      ctypes.c_void_p,
      ctypes.POINTER(ctypes.c_ushort),
      ctypes.POINTER(ctypes.c_ushort)
  ]
  query.restype = ctypes.c_int
  process, native = ctypes.c_ushort(), ctypes.c_ushort()
  if not query(kernel.GetCurrentProcess(), ctypes.byref(process),
               ctypes.byref(native)):
    raise ctypes.WinError(ctypes.get_last_error())
  host = {0x014c: 'x86', 0x8664: 'x64', 0xaa64: 'arm64'}.get(native.value)
  if not host:
    raise RuntimeError('Unsupported Windows host architecture: %#x' %
                       native.value)
  return host


def find_msvc(host, architectures):
  """Locate the newest VS default tools supporting this host and all targets."""
  installer = os.path.join(os.environ.get('ProgramFiles(x86)',
                                          ''), 'Microsoft Visual Studio',
                           'Installer', 'vswhere.exe')
  if not os.path.isfile(installer):
    raise RuntimeError('Visual Studio Installer not found; install the C++ '
                       'build tools or select their directory with --msvc-dir')
  installations = subprocess.check_output([
      installer, '-products', '*', '-sort', '-property', 'installationPath',
      '-utf8'
  ]).decode('utf-8').splitlines()
  for installation in installations:
    try:
      with open(
          os.path.join(installation, 'VC', 'Auxiliary', 'Build',
                       'Microsoft.VCToolsVersion.default.txt')) as source:
        version = source.read().strip()
      tools = os.path.join(installation, 'VC', 'Tools', 'MSVC', version)
      find_msvc_tools(tools, host, architectures)
      return tools
    except (OSError, RuntimeError):
      continue
  raise RuntimeError('Install Visual Studio C++ tools hosted on %s with %s '
                     'targets or select an MSVC directory with --msvc-dir' %
                     (host, '/'.join(architectures)))


def _is_sdk_version(value):
  return isinstance(value, str) and all(part and all('0' <= char <= '9'
                                                     for char in part)
                                        for part in value.split('.'))


def _sdk_version(value):
  if not _is_sdk_version(value):
    raise ValueError('SDK version must contain dot-separated numbers')
  return value


def find_sdk_tool(tool_name, host, sdk_version=None):
  """Find a host tool in an exact SDK version, or the newest providing it."""
  if sdk_version is not None:
    sdk_version = _sdk_version(sdk_version)
  import winreg
  with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                      r'SOFTWARE\Microsoft\Windows Kits\Installed Roots', 0,
                      winreg.KEY_READ | winreg.KEY_WOW64_32KEY) as key:
    root = winreg.QueryValueEx(key, 'KitsRoot10')[0]
  binaries = os.path.join(root, 'bin')
  versions = [sdk_version] if sdk_version is not None else [
      name for name in os.listdir(binaries) if _is_sdk_version(name)
  ]
  if sdk_version is None:
    versions.sort(key=lambda name: tuple(map(int, name.split('.'))),
                  reverse=True)
  for version in versions:
    tool = os.path.join(binaries, version, host, tool_name)
    if os.path.isfile(tool):
      return tool
  version_detail = ' in SDK ' + sdk_version if sdk_version is not None else ''
  raise RuntimeError('Cannot find Windows SDK %s tool %s%s' %
                     (host, tool_name, version_detail))


def find_msvc_tools(msvc, host, architectures):
  tools = {}
  for arch in architectures:
    directory = os.path.join(msvc, 'bin', 'Host' + host, arch)
    tools[arch] = (os.path.join(directory,
                                'cl.exe'), os.path.join(directory, 'link.exe'))
    for executable in tools[arch]:
      if not os.path.isfile(executable):
        raise RuntimeError('Missing MSVC tool: ' + executable)
  return tools


def add_arguments(parser):
  """Add optional MSVC directory, SDK version and resource compiler overrides."""
  parser.add_argument('--msvc-dir',
                      help='MSVC version directory containing bin; '
                      'default: discover using Visual Studio Installer')
  parser.add_argument('--rc',
                      help='Path to rc.exe; default: newest installed '
                      'Windows SDK resource compiler for the host architecture')
  parser.add_argument('--sdk-version',
                      type=_sdk_version,
                      help='Exact Windows SDK version; default: newest with '
                      'the requested tool for the host architecture')


def find_toolchain(architectures, msvc_dir=None, rc=None, sdk_version=None):
  """Return ({target: (cl_path, link_path)}, rc_path) for selected targets.

  An explicit rc path takes precedence over sdk_version.
  """
  if os.name != 'nt':
    raise RuntimeError('MSVC tool discovery requires Windows')
  host = host_architecture()
  msvc = os.path.abspath(msvc_dir or find_msvc(host, architectures))
  rc = os.path.abspath(rc or find_sdk_tool('rc.exe', host, sdk_version))
  tools = find_msvc_tools(msvc, host, architectures)
  if not os.path.isfile(rc):
    raise RuntimeError('Missing Windows SDK resource compiler: ' + rc)
  return tools, rc
