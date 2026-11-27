# Copyright (c) 2026 The Chromium Embedded Framework Authors. All rights
# reserved. Use of this source code is governed by a BSD-style license that
# can be found in the LICENSE file.

import argparse
import contextlib
import ctypes
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import msvc_support as support


def write(path, data):
  with open(path, 'wb') as output:
    output.write(data)


class MsvcSupportTest(unittest.TestCase):

  def test_native_host_detection(self):
    kernel = mock.Mock()
    with mock.patch.object(support.ctypes,
                           'WinDLL',
                           create=True,
                           return_value=kernel):
      for guest, native, expected in ((0, 0x014c, 'x86'), (0x014c, 0x8664,
                                                           'x64'),
                                      (0, 0xaa64, 'arm64'), (0x014c, 0xaa64,
                                                             'arm64'),
                                      (0x8664, 0xaa64, 'arm64'), (0, 0, None)):

        def query(handle, process, host):
          ctypes.cast(process, ctypes.POINTER(ctypes.c_ushort))[0] = guest
          ctypes.cast(host, ctypes.POINTER(ctypes.c_ushort))[0] = native
          return 1

        kernel.IsWow64Process2.side_effect = query
        with self.subTest(guest=guest, native=native):
          if expected:
            self.assertEqual(expected, support.host_architecture())
          else:
            with self.assertRaisesRegex(RuntimeError,
                                        'Unsupported Windows host'):
              support.host_architecture()

  def test_arm64_tool_discovery(self):
    with tempfile.TemporaryDirectory() as directory:
      expected = {}
      for arch in support.ARCHITECTURES:
        root = os.path.join(directory, 'bin', 'Hostarm64', arch)
        os.makedirs(root)
        expected[arch] = tuple(
            os.path.join(root, name) for name in ('cl.exe', 'link.exe'))
        for path in expected[arch]:
          write(path, b'')
      self.assertEqual(
          expected,
          support.find_msvc_tools(directory, 'arm64', support.ARCHITECTURES))
      os.remove(expected['arm64'][0])
      self.assertEqual({'x86': expected['x86']},
                       support.find_msvc_tools(directory, 'arm64', ('x86',)))
      with self.assertRaisesRegex(RuntimeError, 'Missing MSVC tool'):
        support.find_msvc_tools(directory, 'arm64', support.ARCHITECTURES)
      with self.assertRaisesRegex(RuntimeError, 'Missing MSVC tool'):
        support.find_msvc_tools(directory, 'x64', support.ARCHITECTURES)

  def test_sdk_tool_selection_by_name_host_and_version(self):
    with tempfile.TemporaryDirectory() as directory:
      tools = {}
      for version, host, name in (('10.0.9.0', 'arm64',
                                   'rc.exe'), ('10.0.10.0', 'arm64', 'rc.exe'),
                                  ('10.0.11.0', 'x64',
                                   'rc.exe'), ('10.0.12.0', 'arm64', 'mt.exe'),
                                  ('10.0.13.0', 'arm64', 'signtool.exe')):
        root = os.path.join(directory, 'bin', version, host)
        os.makedirs(root)
        path = os.path.join(root, name)
        write(path, b'')
        tools[host, name] = path
      invalid_directory = os.path.join(directory, 'bin', '\u00b2', 'arm64')
      os.makedirs(invalid_directory)
      write(os.path.join(invalid_directory, 'rc.exe'), b'')
      registry = mock.MagicMock()
      registry.QueryValueEx.return_value = (directory, 1)
      with mock.patch.dict(sys.modules, {'winreg': registry}):
        for (host, name), path in tools.items():
          self.assertEqual(path, support.find_sdk_tool(name, host))
        self.assertEqual(
            os.path.join(directory, 'bin', '10.0.9.0', 'arm64', 'rc.exe'),
            support.find_sdk_tool('rc.exe', 'arm64', sdk_version='10.0.9.0'))
        with self.assertRaisesRegex(RuntimeError, 'in SDK 10.0.11.0'):
          support.find_sdk_tool('rc.exe', 'arm64', sdk_version='10.0.11.0')
        with self.assertRaisesRegex(RuntimeError, 'in SDK 10.0.99.0'):
          support.find_sdk_tool('mt.exe', 'arm64', sdk_version='10.0.99.0')
        for invalid in ('', '../10.0.9.0', 'latest', '\u00b2', '\u0661', 10):
          with self.subTest(version=invalid), self.assertRaises(ValueError):
            support.find_sdk_tool('rc.exe', 'arm64', sdk_version=invalid)
        with self.assertRaisesRegex(RuntimeError,
                                    'Windows SDK x86 tool rc.exe'):
          support.find_sdk_tool('rc.exe', 'x86')
        with self.assertRaisesRegex(RuntimeError,
                                    'Windows SDK arm64 tool missing.exe'):
          support.find_sdk_tool('missing.exe', 'arm64')

  def test_selects_matching_vs_installation(self):
    with tempfile.TemporaryDirectory() as directory:
      installer = os.path.join(directory, 'Microsoft Visual Studio',
                               'Installer', 'vswhere.exe')
      os.makedirs(os.path.dirname(installer))
      write(installer, b'')
      installations, toolsets = [], {}
      for host in ('x64', 'arm64'):
        installation = os.path.join(directory, 'VS ' + host)
        installations.append(installation)
        config = os.path.join(installation, 'VC', 'Auxiliary', 'Build',
                              'Microsoft.VCToolsVersion.default.txt')
        os.makedirs(os.path.dirname(config))
        write(config, b'14.0\n')
        toolsets[host] = os.path.join(installation, 'VC', 'Tools', 'MSVC',
                                      '14.0')
        for arch in support.ARCHITECTURES:
          root = os.path.join(toolsets[host], 'bin', 'Host' + host, arch)
          os.makedirs(root)
          for name in ('cl.exe', 'link.exe'):
            write(os.path.join(root, name), b'')
      with mock.patch.dict(os.environ, {'ProgramFiles(x86)': directory}), \
           mock.patch.object(support.subprocess, 'check_output',
                             return_value='\n'.join(installations).encode('utf-8')):
        self.assertEqual(toolsets['arm64'],
                         support.find_msvc('arm64', support.ARCHITECTURES))
        self.assertEqual(toolsets['x64'],
                         support.find_msvc('x64', support.ARCHITECTURES))
        with self.assertRaisesRegex(RuntimeError, 'hosted on x86'):
          support.find_msvc('x86', support.ARCHITECTURES)

  def test_invalid_sdk_version_cli(self):
    parser = argparse.ArgumentParser()
    support.add_arguments(parser)
    for version in ('../bad', 'latest', '\u00b2', '\u0661'):
      with self.subTest(version=version), contextlib.redirect_stderr(
          io.StringIO()), self.assertRaises(SystemExit) as raised:
        parser.parse_args(['--sdk-version', version])
      self.assertEqual(2, raised.exception.code)

  def test_import_is_inert(self):
    with mock.patch.object(ctypes, 'WinDLL', create=True) as native, \
         mock.patch.object(subprocess, 'check_output') as process:
      spec = importlib.util.spec_from_file_location('isolated_msvc_support',
                                                    support.__file__)
      module = importlib.util.module_from_spec(spec)
      spec.loader.exec_module(module)
      native.assert_not_called()
      process.assert_not_called()

  def test_toolchain_overrides_and_target_subset(self):
    parser = argparse.ArgumentParser()
    support.add_arguments(parser)
    args = parser.parse_args(['--msvc-dir', 'local MSVC', '--rc', 'SDK rc.exe'])
    tools = {'arm64': ('compiler.exe', 'linker.exe')}
    with mock.patch.object(os, 'name', 'nt'), \
         mock.patch.object(support, 'host_architecture', return_value='arm64'), \
         mock.patch.object(support, 'find_msvc') as find_msvc, \
         mock.patch.object(support, 'find_sdk_tool') as find_sdk_tool, \
         mock.patch.object(support, 'find_msvc_tools', return_value=tools) as find_tools, \
         mock.patch.object(os.path, 'isfile', return_value=True):
      actual, rc = support.find_toolchain(('arm64',), args.msvc_dir, args.rc)
    self.assertEqual(tools, actual)
    self.assertEqual(os.path.abspath(args.rc), rc)
    find_tools.assert_called_once_with(os.path.abspath(args.msvc_dir), 'arm64',
                                       ('arm64',))
    find_msvc.assert_not_called()
    find_sdk_tool.assert_not_called()

  def test_non_windows_discovery_fails_before_native_calls(self):
    with mock.patch.object(os, 'name', 'posix'), \
         mock.patch.object(support, 'host_architecture') as host:
      with self.assertRaisesRegex(RuntimeError, 'requires Windows'):
        support.find_toolchain(('x64',))
      host.assert_not_called()

  def test_toolchain_forwards_sdk_version(self):
    parser = argparse.ArgumentParser()
    support.add_arguments(parser)
    args = parser.parse_args(['--sdk-version', '10.0.10.0'])
    with mock.patch.object(os, 'name', 'nt'), \
         mock.patch.object(support, 'host_architecture', return_value='arm64'), \
         mock.patch.object(support, 'find_msvc', return_value='MSVC'), \
         mock.patch.object(support, 'find_sdk_tool', return_value='rc.exe') as sdk, \
         mock.patch.object(support, 'find_msvc_tools', return_value={}), \
         mock.patch.object(os.path, 'isfile', return_value=True):
      support.find_toolchain(('arm64',), sdk_version=args.sdk_version)
    sdk.assert_called_once_with('rc.exe', 'arm64', '10.0.10.0')


if __name__ == '__main__':
  unittest.main()
