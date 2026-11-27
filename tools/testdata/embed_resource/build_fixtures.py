# Copyright (c) 2026 The Chromium Embedded Framework Authors. All rights
# reserved. Use of this source code is governed by a BSD-style license that
# can be found in the LICENSE file.
"""Build local PE test fixtures from source using MSVC and the Windows SDK."""

import argparse
import importlib.util
import os
import subprocess
import sys

from generate_assets import generate_assets

# Load this checkout's shared tool discovery without changing sys.path.
_SUPPORT_SPEC = importlib.util.spec_from_file_location(
    '_cef_fixture_msvc_support',
    os.path.abspath(
        os.path.join(os.path.dirname(__file__), '..', '..', 'msvc_support.py')))
msvc_support = importlib.util.module_from_spec(_SUPPORT_SPEC)
_SUPPORT_SPEC.loader.exec_module(msvc_support)


def main():
  parser = argparse.ArgumentParser(description=__doc__)
  msvc_support.add_arguments(parser)
  parser.add_argument('--output-dir', required=True)
  args = parser.parse_args()
  source = os.path.dirname(os.path.abspath(__file__))
  output = os.path.abspath(args.output_dir)
  if os.path.normcase(output) == os.path.normcase(source):
    parser.error('--output-dir must differ from the source fixture directory')

  def path(name):
    return os.path.join(output, name)

  def run(command):
    subprocess.check_call(command, cwd=source)

  try:
    tools, rc = msvc_support.find_toolchain(msvc_support.ARCHITECTURES,
                                            args.msvc_dir, args.rc,
                                            args.sdk_version)
    os.makedirs(output, exist_ok=True)
    generate_assets(output)
    for kind in ('exe', 'dll'):
      command = [rc, '/nologo', '/fo', path(kind + '.res')]
      if kind == 'dll':
        command += ['/d', 'FIXTURE_DLL']
      run(command + ['fixture.rc'])
    for arch in msvc_support.ARCHITECTURES:
      compiler, linker = tools[arch]
      obj = path(arch + '.obj')
      run([
          compiler, '/nologo', '/c', '/O1', '/GS-', '/Zl', 'fixture.c',
          '/Fo' + obj
      ])
      for kind in ('empty', 'exe', 'dll'):
        name = arch + '-' + kind
        command = [
            linker, '/nologo', '/nodefaultlib', '/Brepro', '/manifest:no',
            '/machine:' + arch, '/out:' + path(name + '.bin'), obj,
            '/implib:' + path(name + '.lib')
        ]
        if kind == 'dll':
          command += ['/dll', '/noentry']
        else:
          command += ['/subsystem:console', '/entry:entry']
        if kind != 'empty':
          command += [path(kind + '.res'), path('icons.res')]
        run(command)
  except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
    parser.exit(1, 'Fixture build failed: %s\n' % error)
  print('Built PE fixtures in ' + output)
  return 0


if __name__ == '__main__':
  sys.exit(main())
