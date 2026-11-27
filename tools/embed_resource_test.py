# Copyright (c) 2026 The Chromium Embedded Framework Authors. All rights
# reserved. Use of this source code is governed by a BSD-style license that
# can be found in the LICENSE file.

import contextlib
import ctypes
from ctypes import wintypes
import importlib.util
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import embed_resource as tool

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'testdata',
                    'embed_resource')
BIN_DATA = os.environ.get('CEF_RESOURCE_FIXTURE_DIR')
if BIN_DATA:
  BIN_DATA = os.path.abspath(BIN_DATA)
REQUIRES_FIXTURES = unittest.skipUnless(
    BIN_DATA, 'Build local PE fixtures and set CEF_RESOURCE_FIXTURE_DIR; see '
    'tools/testdata/embed_resource/README.md')
CONFIG = 'CEF_INSTALLER_CONFIG'
_FIXTURE_SNAPSHOT = None
_ASSET_TEMP = None
ASSET_DATA = None


def read(path):
  with open(path, 'rb') as source:
    return source.read()


def write(path, data):
  with open(path, 'wb') as output:
    output.write(data)


_MSVC_SPEC = importlib.util.spec_from_file_location(
    'resource_msvc_support',
    os.path.join(os.path.dirname(tool.__file__), 'msvc_support.py'))
msvc_support = importlib.util.module_from_spec(_MSVC_SPEC)
_MSVC_SPEC.loader.exec_module(msvc_support)


def can_execute_fixture(host, arch):
  if host == arch:
    return True
  kernel = ctypes.WinDLL('kernel32', use_last_error=True)
  query = kernel.IsWow64GuestMachineSupported
  query.argtypes = [ctypes.c_ushort, ctypes.POINTER(ctypes.c_int)]
  query.restype = ctypes.c_int32
  supported = ctypes.c_int()
  status = query({
      'x86': 0x014c,
      'x64': 0x8664,
      'arm64': 0xaa64
  }[arch], ctypes.byref(supported))
  if status < 0:
    raise OSError('IsWow64GuestMachineSupported failed: %#x' %
                  (status & 0xffffffff))
  return bool(supported.value)


def _fixture_snapshot():
  return {
      os.path.join(directory, name): read(os.path.join(directory, name))
      for directory in (DATA, BIN_DATA) if directory
      for name in os.listdir(directory)
      if os.path.isfile(os.path.join(directory, name))
  }


def setUpModule():
  global _FIXTURE_SNAPSHOT, _ASSET_TEMP, ASSET_DATA
  if BIN_DATA:
    for arch in msvc_support.ARCHITECTURES:
      for kind in ('empty', 'exe', 'dll'):
        path = os.path.join(BIN_DATA, '%s-%s.bin' % (arch, kind))
        if not os.path.isfile(path):
          raise RuntimeError('Missing locally built fixture: ' + path)
  _FIXTURE_SNAPSHOT = _fixture_snapshot()
  _ASSET_TEMP = tempfile.TemporaryDirectory(prefix='CEF resource assets ')
  try:
    spec = importlib.util.spec_from_file_location(
        'resource_asset_generator', os.path.join(DATA, 'generate_assets.py'))
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)
    generator.generate_assets(_ASSET_TEMP.name)
    ASSET_DATA = _ASSET_TEMP.name
  except BaseException:
    temporary, _ASSET_TEMP = _ASSET_TEMP, None
    _FIXTURE_SNAPSHOT = None
    temporary.cleanup()
    raise


def tearDownModule():
  global _FIXTURE_SNAPSHOT, _ASSET_TEMP, ASSET_DATA
  try:
    after = _fixture_snapshot()
    changed = sorted(name for name in set(_FIXTURE_SNAPSHOT) | set(after)
                     if _FIXTURE_SNAPSHOT.get(name) != after.get(name))
    if changed:
      raise AssertionError('source fixtures changed during tests: %s' % changed)
  finally:
    _FIXTURE_SNAPSHOT = None
    ASSET_DATA = None
    temporary, _ASSET_TEMP = _ASSET_TEMP, None
    if temporary:
      temporary.cleanup()


def inventory(path, entries=None):
  """Independent oracle for trusted compiler fixtures (no production helpers).

  Walk the raw tree to distinguish neutral payloads from language fallback.
  This reader is only used on trusted fixtures and test-owned resource edits.
  """
  data = read(path)
  pe = struct.unpack_from('<I', data, 60)[0]
  count = struct.unpack_from('<H', data, pe + 6)[0]
  optional_size = struct.unpack_from('<H', data, pe + 20)[0]
  optional = pe + 24
  directory = 112 if struct.unpack_from('<H', data,
                                        optional)[0] == 0x20b else 96
  rva = struct.unpack_from('<I', data, optional + directory + 16)[0]
  if not rva:
    return {}
  sections = []
  for index in range(count):
    start = optional + optional_size + 40 * index
    size, address, raw_size, raw = struct.unpack_from('<IIII', data, start + 8)
    sections.append((address, max(size, raw_size), raw))

  def offset(address):
    for start, size, raw in sections:
      if start <= address < start + size:
        return raw + address - start
    raise AssertionError('fixture RVA is unmapped')

  root = offset(rva)
  result = {}

  def visit(relative, keys):
    start = root + relative
    named, numbered = struct.unpack_from('<HH', data, start + 12)
    for index in range(named + numbered):
      key, child = struct.unpack_from('<II', data, start + 16 + 8 * index)
      if key & 0x80000000:
        name = root + (key & 0x7fffffff)
        length = struct.unpack_from('<H', data, name)[0]
        key = data[name + 2:name + 2 + length * 2].decode('utf-16le')
      if len(keys) < 2:
        visit(child & 0x7fffffff, keys + (key,))
      else:
        address, length = struct.unpack_from('<II', data, root + child)
        payload = offset(address)
        result[keys + (key,)] = data[payload:payload + length]
        if entries is not None:
          entries[keys + (key,)] = root + child

  visit(0, ())
  return result


class NativeReader:
  """Shared Win32 resource bindings with independent user32 consumer checks."""

  def __init__(self, path):
    self.path = path
    self.windows = tool._Windows()
    self.kernel = self.windows.dll
    self.user = ctypes.WinDLL('user32', use_last_error=True)
    pointer = ctypes.c_void_p
    declarations = [
        (self.kernel, 'SetThreadUILanguage', [wintypes.WORD], wintypes.WORD),
        (self.kernel, 'GetThreadUILanguage', [], wintypes.WORD),
        (self.user, 'LoadStringW',
         [pointer, wintypes.UINT, wintypes.LPWSTR, ctypes.c_int], ctypes.c_int),
        (self.user, 'LookupIconIdFromDirectoryEx',
         [pointer, wintypes.BOOL, ctypes.c_int, ctypes.c_int,
          wintypes.UINT], ctypes.c_int),
        (self.user, 'CreateIconFromResourceEx', [
            pointer, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, wintypes.UINT
        ], pointer),
        (self.user, 'DestroyIcon', [pointer], wintypes.BOOL),
    ]
    for dll, name, arguments, result in declarations:
      function = getattr(dll, name)
      function.argtypes, function.restype = arguments, result
    self.module = self.kernel.LoadLibraryExW(os.path.abspath(path), None, 0x60)
    if not self.module:
      raise ctypes.WinError(ctypes.get_last_error())

  def close(self):
    if self.module:
      module, self.module = self.module, None
      if not self.kernel.FreeLibrary(module):
        raise ctypes.WinError(ctypes.get_last_error())

  def payload(self, kind, name, language):
    return self.windows.payload(self.module, self.path, kind, name, language)

  def string(self, string_id, language):
    saved = self.kernel.GetThreadUILanguage()
    try:
      if not self.kernel.SetThreadUILanguage(language):
        raise ctypes.WinError(ctypes.get_last_error())
      buffer = ctypes.create_unicode_buffer(65536)
      length = self.user.LoadStringW(self.module, string_id, buffer,
                                     len(buffer))
      return buffer[:length]
    finally:
      self.kernel.SetThreadUILanguage(saved)

  def icon(self, group_id, language=0):
    group = ctypes.create_string_buffer(self.payload(14, group_id, language))
    for size in (16, 32):
      image_id = self.user.LookupIconIdFromDirectoryEx(group, True, size, size,
                                                       0)
      if not image_id:
        raise AssertionError('native icon selection failed')
      data = self.payload(3, image_id, language)
      buffer = ctypes.create_string_buffer(data)
      icon = self.user.CreateIconFromResourceEx(buffer, len(data), True,
                                                0x30000, size, size, 0)
      if not icon:
        raise ctypes.WinError(ctypes.get_last_error())
      if not self.user.DestroyIcon(icon):
        raise ctypes.WinError(ctypes.get_last_error())


class NativeVersion:
  """Independent file-version reader using Windows version.dll APIs."""

  def __init__(self, path):
    library = ctypes.WinDLL('version', use_last_error=True)
    pointer = ctypes.c_void_p
    signatures = {
        'GetFileVersionInfoSizeW':
            ([wintypes.LPCWSTR,
              ctypes.POINTER(wintypes.DWORD)], wintypes.DWORD),
        'GetFileVersionInfoW':
            ([wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
              pointer], wintypes.BOOL),
        'VerQueryValueW': ([
            pointer, wintypes.LPCWSTR,
            ctypes.POINTER(pointer),
            ctypes.POINTER(wintypes.UINT)
        ], wintypes.BOOL),
    }
    for name, (arguments, result) in signatures.items():
      function = getattr(library, name)
      function.argtypes, function.restype = arguments, result
    self.library = library
    ignored = wintypes.DWORD()
    size = library.GetFileVersionInfoSizeW(os.path.abspath(path),
                                           ctypes.byref(ignored))
    if not size:
      raise ctypes.WinError(ctypes.get_last_error())
    self.buffer = ctypes.create_string_buffer(size)
    if not library.GetFileVersionInfoW(os.path.abspath(path), 0, size,
                                       self.buffer):
      raise ctypes.WinError(ctypes.get_last_error())

  def query(self, key):
    address, length = ctypes.c_void_p(), wintypes.UINT()
    if not self.library.VerQueryValueW(self.buffer, key, ctypes.byref(address),
                                       ctypes.byref(length)):
      raise OSError('version query not found: %s' % key)
    return address, length.value

  def fixed(self):
    address, length = self.query('\\')
    if length != 52:
      raise AssertionError('invalid native fixed-version size')
    return struct.unpack('<13I', ctypes.string_at(address, length))

  def text(self, key, language=1033, codepage=1200):
    address, length = self.query('\\StringFileInfo\\%04x%04x\\%s' %
                                 (language, codepage, key))
    return ctypes.wstring_at(address, length).rstrip('\0')

  def translations(self):
    address, length = self.query('\\VarFileInfo\\Translation')
    if length % 4:
      raise AssertionError('invalid native translation-list size')
    return list(struct.iter_unpack('<HH', ctypes.string_at(address, length)))


class PortableTest(unittest.TestCase):

  def test_asset_generation_is_deterministic(self):
    spec = importlib.util.spec_from_file_location(
        'resource_asset_generator', os.path.join(DATA, 'generate_assets.py'))
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)
    with tempfile.TemporaryDirectory() as directory:
      generator.generate_assets(directory)
      self.assertEqual(sorted(os.listdir(ASSET_DATA)),
                       sorted(os.listdir(directory)))
      for name in os.listdir(ASSET_DATA):
        self.assertEqual(read(os.path.join(ASSET_DATA, name)),
                         read(os.path.join(directory, name)), name)

  def test_fixture_execution_requires_native_or_supported_guest(self):
    kernel = mock.Mock()
    with mock.patch.object(ctypes, 'WinDLL', create=True, return_value=kernel):
      self.assertTrue(can_execute_fixture('x64', 'x64'))
      self.assertTrue(can_execute_fixture('arm64', 'arm64'))
      kernel.IsWow64GuestMachineSupported.assert_not_called()
      for host, arch, enabled in (('x86', 'x64', False), ('arm64', 'x64',
                                                          False), ('arm64',
                                                                   'x64', True),
                                  ('arm64', 'x86', True), ('x64', 'x86', False),
                                  ('x64', 'x86', True), ('x64', 'arm64', False),
                                  ('x86', 'arm64', False)):

        def query(machine, supported):
          self.assertEqual({
              'x86': 0x014c,
              'x64': 0x8664,
              'arm64': 0xaa64
          }[arch], machine)
          ctypes.cast(supported, ctypes.POINTER(ctypes.c_int))[0] = enabled
          return 0

        kernel.IsWow64GuestMachineSupported.side_effect = query
        with self.subTest(host=host, arch=arch, enabled=enabled):
          self.assertEqual(enabled, can_execute_fixture(host, arch))
      kernel.IsWow64GuestMachineSupported.side_effect = None
      kernel.IsWow64GuestMachineSupported.return_value = -1
      with self.assertRaisesRegex(OSError,
                                  'IsWow64GuestMachineSupported failed'):
        can_execute_fixture('arm64', 'x64')

  def test_import_is_inert(self):
    with mock.patch.object(ctypes, 'WinDLL', create=True) as native:
      spec = importlib.util.spec_from_file_location('isolated_resource',
                                                    tool.__file__)
      module = importlib.util.module_from_spec(spec)
      spec.loader.exec_module(module)
      native.assert_not_called()

  def test_argument_validation_precedes_mutation(self):
    with mock.patch.object(tool, '_transaction') as transaction:
      for name in (None, 1, '', '#12', 'a\0b', '\ud800'):
        with self.subTest(name=repr(name)), self.assertRaises(
            (TypeError, ValueError)):
          tool.embed_rcdata('missing', name, b'x')
      for payload in ('text', bytearray(b'x'), None):
        with self.assertRaises(TypeError):
          tool.embed_rcdata('missing', 'name', payload)
      with self.assertRaisesRegex(ValueError, 'must not be empty'):
        tool.embed_rcdata('missing', 'name', b'')
      for group in (True, 0, 65536, '#5', ''):
        with self.assertRaises((TypeError, ValueError)):
          tool.replace_icon('missing', group,
                            read(os.path.join(ASSET_DATA, 'multi.ico')))
      for strings, language in [({}, 0), ({
          True: 'a'
      }, 0), ({
          -1: 'a'
      }, 0), ({
          65536: 'a'
      }, 0), ({
          0: 3
      }, 0), ({
          0: '\ud800'
      }, 0), ({
          0: 'a' * 65536
      }, 0), ({
          0: 'a'
      }, True), ({
          0: 'a'
      }, 65536), ([], 0)]:
        with self.assertRaises((TypeError, ValueError)):
          tool.update_strings('missing', strings, language)
      transaction.assert_not_called()

  def test_json_contract(self):
    self.assertEqual({
        0: '',
        65535: 'x'
    }, tool._json_strings(b'{"0":"","65535":"x"}'))
    for data in (b'[]', b'null', b'{"01":"x"}', b'{"-1":"x"}',
                 b'{"1":"x","1":"y"}', b'{"+1":"x"}', b'{"":"x"}',
                 '{"\u0661":"x"}'.encode('utf-8')):
      with self.subTest(data=data), self.assertRaises(ValueError):
        tool._json_strings(data)

  def test_icon_codecs(self):
    images = tool._ico(read(os.path.join(ASSET_DATA, 'multi.ico')))
    self.assertEqual([16, 32], [metadata[0] for metadata, _ in images])
    self.assertTrue(images[1][1].startswith(b'\x89PNG'))
    self.assertEqual([(images[0][0], len(images[0][1]), 1)],
                     tool._group(read(os.path.join(ASSET_DATA,
                                                   'shared.group'))))
    valid = bytearray(read(os.path.join(ASSET_DATA, 'multi.ico')))
    invalid = [b'', valid[:5], valid[:20]]
    for offset, value in [(0, 1), (2, 2), (4, 0), (9, 1), (21, 0xff)]:
      bad = bytearray(valid)
      bad[offset] = value
      invalid.append(bad)
    for data in invalid:
      with self.assertRaises(ValueError):
        tool._ico(bytes(data))
    for data in (b'', b'\0' * 6,
                 read(os.path.join(ASSET_DATA, 'shared.group')) + b'x'):
      with self.assertRaises(ValueError):
        tool._group(data)
    self.assertEqual([2, 4], tool._allocate_ids({1, 3}, 2))
    with self.assertRaisesRegex(ValueError, 'exhausted'):
      tool._allocate_ids(set(range(1, 65536)), 1)

  def test_string_codec(self):
    block = b'\0\0' * 16
    self.assertEqual([b'\0\0'] * 16, tool._string_block(block))
    for bad in (b'', block[:-1], block + b'x', b'\xff\xff' + block):
      with self.assertRaises(ValueError):
        tool._string_block(bad)

  def test_version_validation(self):
    expected = struct.pack('<II', 0x00010002, 0x00030004)
    self.assertEqual(expected, tool._version_number('1.2.3.4'))
    for value in ('1.2.3', '1.2.3.-1', '1.2.3.65536', '1.2.3.\u0661', True):
      with self.assertRaises((TypeError, ValueError)):
        tool._version_number(value)
    with mock.patch.object(tool, '_transaction') as transaction:
      for kwargs in ({}, {
          'strings': {
              'Name': 'bad\0text'
          }
      }, {
          'strings': {
              '': 'value'
          }
      }, {
          'strings': {
              'a\\b': 'value'
          }
      }, {
          'strings': {
              'name': '\ud800'
          }
      }, {
          'strings': {
              'name': 1
          }
      }, {
          'strings': {
              'name': 'x' * 65535
          }
      }, {
          'file_version': '1.2.3.4',
          'language': True
      }, {
          'file_version': '1.2.3.4',
          'resource_id': 0
      }):
        with self.subTest(kwargs=repr(kwargs)[:80]), self.assertRaises(
            (TypeError, ValueError)):
          tool.update_version_info('missing.exe', **kwargs)
      transaction.assert_not_called()
    for raw in (b'[]', b'{"strings":{"Name":"a","Name":"b"}}'):
      with self.assertRaises(ValueError):
        tool._json_object(raw)

  @REQUIRES_FIXTURES
  def test_version_codecs(self):
    expected = struct.pack('<II', 0x00010002, 0x00030004)
    original = inventory(os.path.join(BIN_DATA, 'x64-dll.bin'))[(16, 1, 0)]
    root = tool._version_parse(original)
    self.assertEqual(expected, root['value'][8:16])
    same, matched = tool._version_patch(original, {}, {}, None, None)
    self.assertEqual(original, same)
    self.assertTrue(matched)
    for offset, value in ((0, 65535), (2, 65535), (4, 2), (92, 65535)):
      bad = bytearray(original)
      struct.pack_into('<H', bad, offset, value)
      with self.subTest(offset=offset), self.assertRaises(ValueError):
        tool._version_parse(bytes(bad))
    for bad in (b'', original[:-1], original + b'\0\0'):
      with self.assertRaises(ValueError):
        tool._version_parse(bad)

  @REQUIRES_FIXTURES
  def test_version_translation_codecs(self):
    original = inventory(os.path.join(BIN_DATA, 'x64-dll.bin'))[(16, 1, 0)]
    result, matched = tool._version_patch(
        original, {'CompanyName': 'Neue Firma\0'.encode('utf-16le')}, {}, 1031,
        1200)
    self.assertTrue(matched)
    root = tool._version_parse(result)
    info = next(
        child for child in root['children'] if child['key'] == 'StringFileInfo')
    table = next(
        child for child in info['children'] if child['key'] == '040704b0')
    self.assertEqual(['CompanyName'],
                     [child['key'] for child in table['children']])
    var = next(
        child for child in root['children'] if child['key'] == 'VarFileInfo')
    self.assertEqual([(1033, 1200), (1036, 1200), (1033, 1252), (1031, 1200)],
                     list(struct.iter_unpack('<HH',
                                             var['children'][0]['value'])))
    same, matched = tool._version_patch(
        result, {'companyname': 'Neue Firma\0'.encode('utf-16le')}, {}, 1031,
        1200)
    self.assertEqual(result, same)

  def test_version_cli_validation_and_arguments(self):
    with tempfile.TemporaryDirectory() as directory:
      source = os.path.join(directory, 'version.json')
      target = os.path.join(directory, 'missing.exe')
      arguments = ['version', '--target', target, '--input', source]
      for payload in (b'{"file_version":"1.2"}', b'{"unknown":1}',
                      b'{"strings":{"Name":"a","Name":"b"}}', b'{}', b'[]'):
        write(source, payload)
        with contextlib.redirect_stderr(
            io.StringIO()), self.assertRaises(SystemExit) as raised:
          tool.main(arguments)
        self.assertEqual(2, raised.exception.code)
        self.assertFalse(os.path.exists(target))
      write(source,
            b'{"file_version":"1.2.3.4","strings":{"CompanyName":"Acme"}}')
      with mock.patch.object(tool, 'update_version_info') as update:
        self.assertEqual(
            0,
            tool.main(
                arguments +
                ['--language', '0x409', '--codepage', '1200', '--id', '7']))
      update.assert_called_once_with(target,
                                     language=1033,
                                     codepage=1200,
                                     resource_id=7,
                                     file_version='1.2.3.4',
                                     strings={'CompanyName': 'Acme'})

  @REQUIRES_FIXTURES
  def test_exact_fixture_inventory(self):
    for arch in msvc_support.ARCHITECTURES:
      for kind in ('empty', 'exe', 'dll'):
        path = os.path.join(BIN_DATA, '%s-%s.bin' % (arch, kind))
        resources = inventory(path)
        raw = read(path)
        pe = struct.unpack_from('<I', raw, 60)[0]
        self.assertEqual({
            'x86': 0x014c,
            'x64': 0x8664,
            'arm64': 0xaa64
        }[arch],
                         struct.unpack_from('<H', raw, pe + 4)[0])
        if kind == 'empty':
          self.assertEqual({}, resources)
        else:
          self.assertEqual(read(os.path.join(DATA, 'data.txt')),
                           resources[(10, 7, 0)])
          self.assertEqual({3, 6, 10, 14, 16, 24},
                           set(key[0] for key in resources))
        if kind == 'dll':
          self.assertEqual(b'neutral config', resources[(10, CONFIG, 0)])
          self.assertEqual(b'English config', resources[(10, CONFIG, 1033)])

  def test_cli_statuses_and_unsupported_platform(self):
    for args in ([], ['strings'], ['icon', '--id', '1', '--name', 'x']):
      with contextlib.redirect_stderr(
          io.StringIO()), self.assertRaises(SystemExit) as raised:
        tool.main(args)
      self.assertEqual(2, raised.exception.code)
    output = io.StringIO()
    with contextlib.redirect_stdout(output), self.assertRaises(
        SystemExit) as raised:
      tool.main(['--help'])
    self.assertEqual(0, raised.exception.code)
    self.assertIn('strings', output.getvalue())
    with mock.patch.object(tool.os, 'name', 'posix'):
      with self.assertRaisesRegex(OSError, 'only on Windows'):
        tool.embed_rcdata('missing', 'name', b'x')
    with contextlib.redirect_stderr(io.StringIO()) as errors:
      self.assertEqual(
          1,
          tool.main([
              'rcdata', '--target', 'missing', '--name', 'x', '--input',
              'missing-input-file'
          ]))
    self.assertIn('missing', errors.getvalue())


@unittest.skipUnless(os.name == 'nt', 'Windows resource APIs')
@REQUIRES_FIXTURES
class NativeTest(unittest.TestCase):

  def setUp(self):
    self.temporary = tempfile.TemporaryDirectory(prefix='CEF resource \u00e9 ')
    self.addCleanup(self.temporary.cleanup)
    self.root = self.temporary.name

  def fixture(self, arch='x64', kind='dll'):
    target = os.path.join(
        self.root, arch + ' target.' + ('dll' if kind == 'dll' else 'exe'))
    shutil.copyfile(os.path.join(BIN_DATA, '%s-%s.bin' % (arch, kind)), target)
    return target

  def native(self, path):
    reader = NativeReader(path)
    self.addCleanup(reader.close)
    return reader

  def unchanged(self, target, operation, error=OSError):
    before = read(target)
    siblings = sorted(os.listdir(self.root))
    with self.assertRaises(error):
      operation()
    self.assertEqual(before, read(target))
    self.assertEqual(siblings, sorted(os.listdir(self.root)))

  def test_windows_inventory_matches_raw_fixtures(self):
    for arch in msvc_support.ARCHITECTURES:
      for kind in ('empty', 'exe', 'dll'):
        with self.subTest(arch=arch, kind=kind):
          path = self.fixture(arch, kind)
          self.assertEqual(inventory(path), tool._Windows().resources(path))

  def test_zero_length_resources_are_read_and_preserved_or_edit_rejected(self):
    target = self.fixture()
    entries = {}
    inventory(target, entries)
    raw = bytearray(read(target))
    struct.pack_into('<I', raw, entries[(10, 7, 0)] + 4, 0)
    write(target, raw)
    before = inventory(target)
    self.assertEqual(b'', before[(10, 7, 0)])
    self.assertEqual(before, tool._Windows().resources(target))
    original = read(target)
    try:
      tool.embed_rcdata(target, CONFIG, b'changed config')
    except OSError as error:
      self.assertIn('resource verification failed', str(error))
      self.assertEqual(original, read(target))
    else:
      expected = dict(before)
      for language in (0, 1033):
        expected[10, CONFIG, language] = b'changed config'
      self.assertEqual(expected, inventory(target))

  def test_windows_rejects_invalid_images_without_mutation(self):
    target = os.path.join(self.root, 'invalid.exe')
    for payload in (b'', b'x', b'not a PE image', b'MZ' + bytes(62)):
      write(target, payload)
      self.unchanged(target, lambda: tool.embed_rcdata(target, CONFIG, b'new'))

  def test_reader_native_failures_release_mappings(self):
    target = self.fixture()
    for operation in ('EnumResourceTypesExW', 'EnumResourceNamesExW',
                      'EnumResourceLanguagesExW', 'FindResourceExW',
                      'SizeofResource', 'LoadResource', 'LockResource'):
      native = tool._Windows()
      release = mock.Mock(wraps=native.dll.FreeLibrary)
      native.dll.FreeLibrary = release

      def fail(*args):
        ctypes.set_last_error(5)
        return 0

      setattr(native.dll, operation, fail)
      with self.subTest(operation=operation), self.assertRaisesRegex(
          OSError, operation):
        native.resources(target)
      release.assert_called_once()
      moved = target + '.moved'
      os.replace(target, moved)
      os.replace(moved, target)

  def test_reader_callback_and_cleanup_errors(self):
    target = self.fixture()
    for callback_failure, cleanup_failure in ((True, False), (True, True),
                                              (False, True)):
      native = tool._Windows()
      original_free = native.dll.FreeLibrary

      def free(module):
        self.assertTrue(original_free(module))
        ctypes.set_last_error(5)
        return not cleanup_failure

      native.dll.FreeLibrary = mock.Mock(side_effect=free)
      error = RuntimeError('injected resource callback error')
      with self.subTest(callback=callback_failure, cleanup=cleanup_failure):
        if callback_failure:
          with mock.patch.object(tool.ctypes, 'wstring_at', side_effect=error), \
               self.assertRaises(RuntimeError) as raised:
            native.resources(target)
          self.assertIs(error, raised.exception)
          if cleanup_failure:
            self.assertIn('cleanup failed', str(raised.exception))
        else:
          with self.assertRaisesRegex(OSError, 'FreeLibrary'):
            native.resources(target)
        native.dll.FreeLibrary.assert_called_once()

  def test_rcdata_roundtrips_and_noop(self):
    host = msvc_support.host_architecture()
    for arch in msvc_support.ARCHITECTURES:
      for kind in ('empty', 'exe', 'dll'):
        with self.subTest(arch=arch, kind=kind):
          target = self.fixture(arch, kind)
          before = inventory(target)
          languages = [0, 1033] if kind == 'dll' else [0]
          for payload in (b'English config', b'\0bad JSON\xff',
                          ('\u4e16\u754c' * 3000).encode('utf-8'), b'x'):
            self.assertIsNone(tool.embed_rcdata(target, CONFIG, payload))
            expected = dict(before)
            for language in languages:
              expected[(10, CONFIG, language)] = payload
            self.assertEqual(expected, inventory(target))
            old, mtime = read(target), os.stat(target).st_mtime_ns
            tool.embed_rcdata(target, CONFIG, payload)
            self.assertEqual(old, read(target))
            self.assertEqual(mtime, os.stat(target).st_mtime_ns)
          if kind != 'dll' and can_execute_fixture(host, arch):
            process = subprocess.run([target],
                                     stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE,
                                     timeout=15)
            self.assertEqual(42, process.returncode)

  def test_neutral_and_localized_resources_remain_distinct(self):
    reader = self.native(self.fixture())
    saved_language = reader.kernel.GetThreadUILanguage()
    reader.close()
    try:
      for arch in msvc_support.ARCHITECTURES:
        for ui_language in (1033, 1036, 1031):
          with self.subTest(arch=arch, ui_language=ui_language):
            reader.kernel.SetThreadUILanguage(ui_language)
            target = self.fixture(arch)
            before = inventory(target)
            self.assertEqual(before, tool._Windows().resources(target))
            self.assertEqual(b'neutral config', before[(10, CONFIG, 0)])
            self.assertEqual(b'English config', before[(10, CONFIG, 1033)])
            tool.update_strings(target, {210: 'neutral replacement'}, 0)
            after = inventory(target)
            self.assertEqual(before[(6, 14, 1033)], after[(6, 14, 1033)])
            slots = tool._string_block(after[(6, 14, 0)])
            self.assertEqual('neutral boundary',
                             slots[15][2:].decode('utf-16le'))
            tool.update_strings(target, {210: 'English replacement'}, 1033)
            after_english = inventory(target)
            self.assertEqual(after[(6, 14, 0)], after_english[(6, 14, 0)])
            self.assertEqual(after_english, tool._Windows().resources(target))
            tool.update_strings(target, {32: 'new neutral block'}, 0)
            self.assertEqual([b'\0\0'] * 15,
                             tool._string_block(inventory(target)[(6, 3,
                                                                   0)])[1:])
    finally:
      reader.kernel.SetThreadUILanguage(saved_language)

  def test_case_normalization_and_empty_rejection(self):
    target = self.fixture()
    before = inventory(target)
    tool.embed_rcdata(target, 'MixedCase', b'one')
    tool.embed_rcdata(target, 'mixedcase', b'two')
    self.assertEqual(b'two', inventory(target)[(10, 'MIXEDCASE', 0)])
    self.assertEqual(
        before, {
            key: value
            for key, value in inventory(target).items()
            if key[:2] != (10, 'MIXEDCASE')
        })
    self.unchanged(target, lambda: tool.embed_rcdata(target, 'MixedCase', b''),
                   ValueError)
    tool.replace_icon(target, 'named_group',
                      read(os.path.join(ASSET_DATA, 'multi.ico')))

  def test_version_info_native_fixed_strings_and_noop(self):
    for arch in msvc_support.ARCHITECTURES:
      for kind in ('exe', 'dll'):
        with self.subTest(arch=arch, kind=kind):
          target = self.fixture(arch, kind)
          before = inventory(target)
          fixed_before = NativeVersion(target).fixed()
          root_before = tool._version_parse(before[(16, 1, 0)])
          patch = {
              'CompanyName': 'Acme \u4e16\u754c',
              'FileDescription': 'Branded application',
              'OriginalFilename': 'app.' + kind,
              'LegalCopyright': 'Copyright 2026',
              'ProductVersion': '9.8 release'
          }
          self.assertIsNone(
              tool.update_version_info(target, patch, '2.3.4.65535', '9.8.7.6'))
          after = inventory(target)
          self.assertEqual(
              {
                  key: value
                  for key, value in before.items()
                  if key != (16, 1, 0)
              }, {
                  key: value
                  for key, value in after.items()
                  if key != (16, 1, 0)
              })
          reader = NativeVersion(target)
          fixed_after = reader.fixed()
          self.assertEqual((0x20003, 0x4ffff, 0x90008, 0x70006),
                           fixed_after[2:6])
          self.assertEqual(fixed_before[:2] + fixed_before[6:],
                           fixed_after[:2] + fixed_after[6:])
          for language, codepage in ((1033, 1200), (1036, 1200), (1033, 1252)):
            for key, value in patch.items():
              self.assertEqual(value, reader.text(key, language, codepage))
            self.assertEqual('2.3.4.65535',
                             reader.text('FileVersion', language, codepage))
          root_after = tool._version_parse(after[(16, 1, 0)])
          self.assertEqual([
              child['raw']
              for child in root_before['children']
              if child['key'] != 'StringFileInfo'
          ], [
              child['raw']
              for child in root_after['children']
              if child['key'] != 'StringFileInfo'
          ])
          raw, mtime = read(target), os.stat(target).st_mtime_ns
          tool.update_version_info(target, patch, '2.3.4.65535', '9.8.7.6')
          self.assertEqual(raw, read(target))
          self.assertEqual(mtime, os.stat(target).st_mtime_ns)

  def test_version_language_codepage_and_outer_variants(self):
    target = self.fixture()
    original = inventory(target)[(16, 1, 0)]
    tool._Windows().update(target, {
        (16, 1, 1033): original,
        (16, 7, 0): original
    })
    before = inventory(target)
    tool.update_version_info(target, {'FileDescription': 'Francais'},
                             language=1036,
                             codepage=1200)
    after = inventory(target)
    self.assertEqual('Francais',
                     NativeVersion(target).text('FileDescription', 1036, 1200))
    self.assertEqual('CEF resource fixture',
                     NativeVersion(target).text('FileDescription'))
    self.assertEqual(before[(16, 7, 0)], after[(16, 7, 0)])
    for language in (0, 1033):
      old = tool._version_parse(before[(16, 1, language)])
      new = tool._version_parse(after[(16, 1, language)])
      self.assertEqual(old['value'], new['value'])
      old_tables = old['children'][0]['children']
      new_tables = new['children'][0]['children']
      self.assertEqual(
          [table['raw'] for table in old_tables if table['key'] != '040c04b0'],
          [table['raw'] for table in new_tables if table['key'] != '040c04b0'])
    tool.update_version_info(target, file_version='10.20.30.40')
    for language in (0, 1033):
      fixed = tool._version_parse(inventory(target)[(16, 1, language)])['value']
      self.assertEqual(tool._version_number('10.20.30.40'), fixed[8:16])
    self.unchanged(
        target, lambda: tool.update_version_info(target, {'Name': 'value'},
                                                 language=999), ValueError)

  def test_version_new_translation_native_and_noop(self):
    for arch in msvc_support.ARCHITECTURES:
      for kind in ('exe', 'dll'):
        with self.subTest(arch=arch, kind=kind):
          target = self.fixture(arch, kind)
          before = inventory(target)
          fixed = NativeVersion(target).fixed()
          translations = NativeVersion(target).translations()
          patch = {
              'CompanyName': 'Neue Firma \U0001f600',
              'FileDescription': 'Neue Anwendung',
              'ProductName': 'Neues Produkt'
          }
          tool.update_version_info(target, patch, language=1031, codepage=1200)
          after = inventory(target)
          self.assertEqual(
              {
                  key: value for key, value in before.items() if key[0] != 16
              }, {
                  key: value for key, value in after.items() if key[0] != 16
              })
          native = NativeVersion(target)
          self.assertEqual(fixed, native.fixed())
          self.assertEqual(translations + [(1031, 1200)], native.translations())
          self.assertEqual('CEF fixture company', native.text('CompanyName'))
          for name, value in patch.items():
            self.assertEqual(value, native.text(name, 1031, 1200))
          with self.assertRaises(OSError):
            native.text('FileVersion', 1031, 1200)
          old_root = tool._version_parse(before[(16, 1, 0)])
          new_root = tool._version_parse(after[(16, 1, 0)])
          old_tables = old_root['children'][0]['children']
          new_tables = new_root['children'][0]['children']
          self.assertEqual([table['raw'] for table in old_tables],
                           [table['raw'] for table in new_tables[:-1]])
          self.assertEqual(old_root['children'][2]['raw'],
                           new_root['children'][2]['raw'])
          raw, mtime = read(target), os.stat(target).st_mtime_ns
          tool.update_version_info(target, patch, language=1031, codepage=1200)
          self.assertEqual(raw, read(target))
          self.assertEqual(mtime, os.stat(target).st_mtime_ns)

  def test_version_new_translation_missing_metadata_and_outer_variants(self):
    for missing in ('StringFileInfo', 'VarFileInfo', 'both', 'Translation',
                    'prelisted'):
      with self.subTest(missing=missing):
        target = self.fixture()
        original = inventory(target)[(16, 1, 0)]
        root = tool._version_parse(original)
        children = []
        for child in root['children']:
          if (child['key'] == missing or missing == 'both' and
              child['key'] in ('StringFileInfo', 'VarFileInfo')):
            continue
          if child['key'] == 'VarFileInfo' and missing == 'Translation':
            children.append(
                tool._version_build(
                    'VarFileInfo', 1, b'',
                    [tool._version_build('PrivateVar', 0, b'keep', [])]))
          elif child['key'] == 'VarFileInfo' and missing == 'prelisted':
            children.append(tool._version_add_translation(child, 1031, 1200))
          else:
            children.append(child['raw'])
        modified = tool._version_build(root['key'], root['kind'], root['value'],
                                       children)
        tool._Windows().update(target, {
            (16, 1, 0): modified,
            (16, 1, 1033): modified,
            (16, 7, 0): original
        })
        tool.update_version_info(target, {'FileDescription': 'Neue Anwendung'},
                                 language=1031,
                                 codepage=1200)
        native = NativeVersion(target)
        self.assertEqual('Neue Anwendung',
                         native.text('FileDescription', 1031, 1200))
        self.assertEqual(1, native.translations().count((1031, 1200)))
        resources = inventory(target)
        self.assertEqual(original, resources[(16, 7, 0)])
        for language in (0, 1033):
          changed = tool._version_parse(resources[(16, 1, language)])
          self.assertEqual(root['value'], changed['value'])
          info = next(child for child in changed['children']
                      if child['key'] == 'StringFileInfo')
          self.assertIn('040704b0',
                        [table['key'] for table in info['children']])
          if missing == 'Translation':
            var = next(child for child in changed['children']
                       if child['key'] == 'VarFileInfo')
            self.assertEqual(b'keep', var['children'][0]['value'])

  def test_version_new_translation_failure_preservation(self):
    target = self.fixture()
    for kwargs in ({'language': 1031}, {'codepage': 65001}):
      self.unchanged(
          target,
          lambda: tool.update_version_info(target, {'Name': 'value'}, **kwargs),
          ValueError)
    with mock.patch.object(tool.os,
                           'replace',
                           side_effect=OSError('publication failure')):
      self.unchanged(
          target, lambda: tool.update_version_info(
              target, {'Name': 'value'}, language=1031, codepage=1200))
    root = tool._version_parse(inventory(target)[(16, 1, 0)])
    bad_var = tool._version_build(
        'VarFileInfo', 1, b'',
        [tool._version_build('Translation', 0, b'bad', [])])
    children = [
        bad_var if child['key'] == 'VarFileInfo' else child['raw']
        for child in root['children']
    ]
    malformed = tool._version_build(root['key'], root['kind'], root['value'],
                                    children)
    tool._Windows().update(target, {(16, 1, 0): malformed})
    self.unchanged(
        target, lambda: tool.update_version_info(
            target, {'Name': 'value'}, language=1031, codepage=1200),
        ValueError)

  def test_version_field_names_are_case_insensitive(self):
    target = self.fixture()
    tool.update_version_info(target, {
        'companyname': 'Updated Company',
        'fileversion': 'Custom display'
    },
                             file_version='2.3.4.5')
    native = NativeVersion(target)
    self.assertEqual('Updated Company', native.text('CompanyName'))
    self.assertEqual('Updated Company', native.text('companyname'))
    self.assertEqual('Custom display', native.text('FileVersion'))
    self.unchanged(
        target, lambda: tool.update_version_info(target, {
            'CompanyName': 'one',
            'companyname': 'two'
        }), ValueError)
    root = tool._version_parse(inventory(target)[(16, 1, 0)])
    info = root['children'][0]
    table = info['children'][0]
    # Inject an ambiguous input tree, independently checked through Win32 reads.
    duplicate = tool._version_build('companyname', 1,
                                    'shadow\0'.encode('utf-16le'), [])
    malformed_table = tool._version_build(
        table['key'], 1, b'',
        [child['raw'] for child in table['children']] + [duplicate])
    malformed_info = tool._version_build(
        info['key'], 1, b'',
        [malformed_table] + [child['raw'] for child in info['children'][1:]])
    malformed_root = tool._version_build(
        root['key'], root['kind'], root['value'],
        [malformed_info] + [child['raw'] for child in root['children'][1:]])
    tool._Windows().update(target, {(16, 1, 0): malformed_root})
    self.unchanged(
        target,
        lambda: tool.update_version_info(target, {'CompanyName': 'value'}),
        ValueError)

  def test_version_failure_preservation(self):
    target = self.fixture()
    self.unchanged(
        target, lambda: tool.update_version_info(
            target, file_version='1.2.3.4', resource_id=2), ValueError)
    with mock.patch.object(tool.os,
                           'replace',
                           side_effect=OSError('publication failure')):
      self.unchanged(
          target,
          lambda: tool.update_version_info(target, file_version='2.3.4.5'))
    tool._Windows().update(target, {(16, 1, 0): b'bad version blob'})
    self.unchanged(
        target,
        lambda: tool.update_version_info(target, file_version='1.2.3.4'),
        ValueError)
    target = self.fixture(kind='empty')
    self.unchanged(
        target,
        lambda: tool.update_version_info(target, file_version='1.2.3.4'),
        ValueError)

  def test_strings_native_preservation_and_boundaries(self):
    for arch in msvc_support.ARCHITECTURES:
      target = self.fixture(arch, 'exe')
      before = inventory(target)
      patch = {
          0: 'zero',
          15: '',
          16: '\U0001f600\nNUL\0end',
          210: 'Branded',
          221: '$1 percent',
          222: '$1\nError: $2',
          65535: 'last'
      }
      tool.update_strings(target, patch, 1033)
      after = inventory(target)
      affected = set((6, number // 16 + 1, 1033) for number in patch)
      self.assertEqual({
          k: v for k, v in before.items() if k not in affected
      }, {
          k: v for k, v in after.items() if k not in affected
      })
      reader = self.native(target)
      for number, value in patch.items():
        self.assertEqual(value, reader.string(number, 1033))
      self.assertEqual('English boundary', reader.string(223, 1033))
      self.assertEqual('English next', reader.string(224, 1033))
      reader.close()
      old, mtime = read(target), os.stat(target).st_mtime_ns
      tool.update_strings(target, patch, 1033)
      self.assertEqual(old, read(target))
      self.assertEqual(mtime, os.stat(target).st_mtime_ns)
      tool.update_strings(target, {210: 'Deutsch'}, 1031)
      after_new = inventory(target)
      self.assertEqual(after, {
          k: v for k, v in after_new.items() if k != (6, 14, 1031)
      })
      self.assertEqual([b'\0\0'] * 13,
                       tool._string_block(after_new[(6, 14, 1031)])[3:])

  def test_icons_sharing_native_noop_and_coexistence(self):
    for arch in msvc_support.ARCHITECTURES:
      target = self.fixture(arch)
      before = inventory(target)
      tool.replace_icon(target, 32512,
                        read(os.path.join(ASSET_DATA, 'multi.ico')))
      after = inventory(target)
      # Shared ID 1, unrelated ID 2 and orphan ID 99 survive.
      for key, value in before.items():
        if key[:2] != (14, 32512):
          self.assertEqual(value, after[key], key)
      self.assertEqual([0, 1033],
                       sorted(k[2] for k in after if k[:2] == (14, 32512)))
      reader = self.native(target)
      reader.icon(32512)
      reader.icon(32512, 1033)
      reader.close()
      old, mtime = read(target), os.stat(target).st_mtime_ns
      tool.replace_icon(target, 32512,
                        read(os.path.join(ASSET_DATA, 'multi.ico')))
      self.assertEqual(old, read(target))
      self.assertEqual(mtime, os.stat(target).st_mtime_ns)
      allocated = set(k for k in after if k[0] == 3) - set(
          k for k in before if k[0] == 3)
      tool.replace_icon(target, 32512,
                        read(os.path.join(ASSET_DATA, 'single.ico')))
      self.assertFalse(allocated.intersection(inventory(target)))
      tool.replace_icon(target, 'NAMED_GROUP',
                        read(os.path.join(ASSET_DATA, 'multi.ico')))
      tool.embed_rcdata(target, 'POLICY_ONE', b'one')
      tool.embed_rcdata(target, 'POLICY_TWO', b'two')
      tool.embed_rcdata(target, 'POLICY_ONE',
                        '\u4e16\u754c'.encode('utf-8') * 500)
      tool.update_strings(target, {210: 'coexists'}, 1033)
      self.assertEqual(b'two', inventory(target)[(10, 'POLICY_TWO', 0)])
      for key in ((10, CONFIG, 0), (10, CONFIG, 1033), (24, 1, 0), (16, 1, 0)):
        self.assertEqual(before[key], inventory(target)[key])

  def test_failures_preserve_target_and_owned_cleanup(self):
    target = self.fixture()
    self.unchanged(
        target, lambda: tool.replace_icon(
            target, 'missing', read(os.path.join(ASSET_DATA, 'multi.ico'))),
        ValueError)
    for attribute, replacement in [
        ('update', mock.Mock(side_effect=OSError('injected update'))),
        ('resources', mock.Mock(side_effect=OSError('injected enumeration')))
    ]:
      with mock.patch.object(tool._Windows, attribute, replacement):
        self.unchanged(target,
                       lambda: tool.embed_rcdata(target, CONFIG, b'new'))
    with mock.patch.object(tool.os,
                           'replace',
                           side_effect=OSError('injected publication')):
      self.unchanged(target, lambda: tool.embed_rcdata(target, CONFIG, b'new'))
    real_read = tool._Windows.resources
    calls = []

    def corrupt_verification(windows, path):
      calls.append(path)
      return real_read(windows, path) if len(calls) == 1 else {}

    with mock.patch.object(tool._Windows, 'resources', corrupt_verification):
      self.unchanged(target, lambda: tool.embed_rcdata(target, CONFIG, b'new'))
    malformed = os.path.join(self.root, 'not-pe.exe')
    write(malformed, b'not PE')
    self.unchanged(malformed,
                   lambda: tool.embed_rcdata(malformed, CONFIG, b'new'))
    missing = os.path.join(self.root, 'missing.exe')
    with self.assertRaises(OSError):
      tool.embed_rcdata(missing, CONFIG, b'x')
    self.assertFalse(os.path.exists(missing))
    info = os.lstat(target)
    attributes = mock.Mock(st_mode=info.st_mode, st_file_attributes=0x400)
    with mock.patch.object(tool.os, 'lstat', return_value=attributes):
      self.unchanged(target, lambda: tool.embed_rcdata(target, CONFIG, b'x'))

  def test_native_update_commit_and_discard_faults(self):
    target = self.fixture()
    for method in ('UpdateResourceW', 'EndUpdateResourceW'):
      real_windows = tool._Windows

      def windows():
        instance = real_windows()
        original = getattr(instance.dll, method)

        def fail(*args):
          if method == 'EndUpdateResourceW':
            original(args[0], True)  # consume/discard the real test handle
          ctypes.set_last_error(5)
          return 0

        setattr(instance.dll, method, fail)
        return instance

      with mock.patch.object(tool, '_Windows', side_effect=windows):
        self.unchanged(target,
                       lambda: tool.embed_rcdata(target, CONFIG, b'new'))

  def test_later_native_update_failure_is_atomic_for_branding(self):
    target = self.fixture()
    real_windows = tool._Windows

    def windows():
      instance = real_windows()
      original = instance.dll.UpdateResourceW
      calls = []

      def update(*args):
        calls.append(args)
        if len(calls) == 2:
          ctypes.set_last_error(5)
          return 0
        return original(*args)

      instance.dll.UpdateResourceW = update
      return instance

    with mock.patch.object(tool, '_Windows', side_effect=windows):
      self.unchanged(
          target, lambda: tool.update_strings(target, {
              0: 'first block',
              16: 'second block'
          }, 1033))
      self.unchanged(
          target, lambda: tool.replace_icon(
              target, 32512, read(os.path.join(ASSET_DATA, 'multi.ico'))))

  def test_malformed_existing_branding_and_id_exhaustion_preserve_target(self):
    target = self.fixture()
    with mock.patch.object(tool,
                           '_allocate_ids',
                           side_effect=ValueError('IDs exhausted')):
      self.unchanged(
          target, lambda: tool.replace_icon(
              target, 32512, read(os.path.join(ASSET_DATA, 'multi.ico'))),
          ValueError)
    tool._Windows().update(target, {(6, 14, 1033): b'bad block'})
    self.unchanged(target,
                   lambda: tool.update_strings(target, {210: 'title'}, 1033),
                   ValueError)
    tool._Windows().update(target, {(14, 'NAMED_GROUP', 0): b'bad group'})
    self.unchanged(
        target, lambda: tool.replace_icon(
            target, 32512, read(os.path.join(ASSET_DATA, 'multi.ico'))),
        ValueError)

  def test_cleanup_error_keeps_primary_diagnostic(self):
    target = self.fixture()
    before = read(target)
    owned = []

    def update(instance, path, changes):
      owned.append(path)
      raise OSError('primary update failure')

    try:
      with mock.patch.object(tool._Windows, 'update',
                             update), mock.patch.object(
                                 tool.os,
                                 'unlink',
                                 side_effect=OSError('cleanup failure')):
        with self.assertRaises(OSError) as raised:
          tool.embed_rcdata(target, CONFIG, b'new')
      self.assertIn('primary update failure', str(raised.exception))
      self.assertIn('cleanup failure', str(raised.exception))
      self.assertEqual(before, read(target))
    finally:
      for path in owned:
        if os.path.exists(path):
          os.unlink(path)

  def test_script_only_relocation_all_commands(self):
    relocated = os.path.join(self.root, 'standalone script')
    cwd = os.path.join(self.root, 'other cwd')
    os.mkdir(relocated)
    os.mkdir(cwd)
    script = os.path.join(relocated, 'embed_resource.py')
    shutil.copyfile(tool.__file__, script)
    target = self.fixture(kind='exe')
    write(os.path.join(cwd, 'raw.bin'), b'raw\0bytes\xff')
    write(os.path.join(cwd, 'strings.json'), b'{"210":"Relocated title"}')
    write(
        os.path.join(cwd, 'version.json'),
        b'{"file_version":"2.3.4.5","strings":{"CompanyName":"Relocated Company"}}'
    )
    write(os.path.join(cwd, 'translation.json'),
          b'{"strings":{"CompanyName":"Neue Firma"}}')
    shutil.copyfile(os.path.join(ASSET_DATA, 'multi.ico'),
                    os.path.join(cwd, 'app.ico'))
    commands = [
        ['rcdata', '--name', 'ANY_NAME', '--input', 'raw.bin'],
        ['icon', '--id', '32512', '--input', 'app.ico'],
        ['strings', '--language', '0x409', '--input', 'strings.json'],
        ['version', '--input', 'version.json'],
        [
            'version', '--input', 'translation.json', '--language', '1031',
            '--codepage', '1200'
        ],
    ]
    for arguments in commands:
      result = subprocess.run([sys.executable, script] + arguments +
                              ['--target', target],
                              cwd=cwd,
                              stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE,
                              universal_newlines=True,
                              timeout=30)
      self.assertEqual(0, result.returncode, result.stderr)
      self.assertEqual('', result.stdout)
      self.assertEqual('', result.stderr)
      self.assertEqual(b'raw\0bytes\xff',
                       inventory(target)[(10, 'ANY_NAME', 0)])
    reader = self.native(target)
    self.assertEqual('Relocated title', reader.string(210, 1033))
    reader.icon(32512)
    reader.close()
    self.assertEqual('Relocated Company',
                     NativeVersion(target).text('CompanyName'))
    self.assertEqual((0x20003, 0x40005), NativeVersion(target).fixed()[2:4])
    self.assertEqual('Neue Firma',
                     NativeVersion(target).text('CompanyName', 1031, 1200))
    self.assertIn((1031, 1200), NativeVersion(target).translations())
    write(os.path.join(cwd, 'strings.json'), b'{"210":"a","210":"b"}')
    result = subprocess.run([sys.executable, script] + commands[2] +
                            ['--target', target],
                            cwd=cwd,
                            stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE,
                            universal_newlines=True,
                            timeout=30)
    self.assertEqual(2, result.returncode)
    self.assertIn('duplicate', result.stderr)

  @unittest.skipUnless(os.environ.get('CEF_RESOURCE_HACKER_PATH'),
                       'optional Resource Hacker comparison')
  def test_resource_hacker_byte_equivalence(self):
    hacker = os.environ['CEF_RESOURCE_HACKER_PATH']
    # Specify neutral explicitly: an omitted LANGUAGE is compiler-dependent.
    write(os.path.join(self.root, 'payload.bin'), b'comparison\0\xff bytes')
    write(os.path.join(self.root, 'comparison.rc'),
          b'LANGUAGE 0, 0\nCOMPARISON RCDATA "payload.bin"\n')

    def run(arguments):
      result = subprocess.run(
          [hacker] + arguments +
          ['-log', os.path.join(self.root, 'resource-hacker.log')],
          cwd=self.root,
          stdout=subprocess.PIPE,
          stderr=subprocess.PIPE,
          universal_newlines=True,
          timeout=30)
      self.assertEqual(0, result.returncode, result.stderr)

    run([
        '-open', 'comparison.rc', '-save', 'comparison.res', '-action',
        'compile'
    ])
    for arch in msvc_support.ARCHITECTURES:
      for kind in ('exe', 'dll'):
        with self.subTest(arch=arch, kind=kind):
          target = self.fixture(arch, kind)
          reference = os.path.join(self.root, 'reference.' + kind)
          shutil.copyfile(target, reference)
          run([
              '-open', reference, '-save', reference, '-action', 'addoverwrite',
              '-res', 'comparison.res', '-mask', 'RCDATA,COMPARISON,'
          ])
          tool.embed_rcdata(target, 'COMPARISON', b'comparison\0\xff bytes')
          self.assertEqual(inventory(reference), inventory(target))
          # Both editors preserve resource payloads and code, but use different
          # PE checksums, directory metadata and padding/layout. Characterize
          # full-file equality without making those incidental bytes an API.
          self.assertEqual(self._code_sections(reference),
                           self._code_sections(target))
          sys.stderr.write('%s %s: full PE byte equality=%s; '
                           'all resource/code bytes equal\n' %
                           (arch, kind, read(reference) == read(target)))
    # Characterize the original LANGUAGE-unspecified recipe independently of
    # our deliberate all-language replacement policy.
    write(os.path.join(self.root, 'comparison.rc'),
          b'CEF_INSTALLER_CONFIG RCDATA "payload.bin"\n')
    run([
        '-open', 'comparison.rc', '-save', 'comparison.res', '-action',
        'compile'
    ])
    for kind in ('exe', 'dll'):
      target = self.fixture('x64', kind)
      before = inventory(target)
      run([
          '-open', target, '-save', target, '-action', 'addoverwrite', '-res',
          'comparison.res', '-mask', 'RCDATA,CEF_INSTALLER_CONFIG,'
      ])
      after = inventory(target)
      self.assertEqual(
          {
              k: v for k, v in before.items() if k[:2] != (10, CONFIG)
          }, {
              k: v for k, v in after.items() if k[:2] != (10, CONFIG)
          })
      reader = self.native(target)
      for key, value in after.items():
        if key[:2] == (10, CONFIG) and key[2] != 0:
          self.assertEqual(value, reader.payload(*key))
      reader.close()
      variants = {
          key[2]: value.hex()
          for key, value in after.items()
          if key[:2] == (10, CONFIG)
      }
      self.assertIn(
          b'comparison\0\xff bytes',
          [value for key, value in after.items() if key[:2] == (10, CONFIG)])
      sys.stderr.write('Resource Hacker default recipe %s variants=%s\n' %
                       (kind, variants))

  @staticmethod
  def _code_sections(path):
    data = read(path)
    pe = struct.unpack_from('<I', data, 60)[0]
    count = struct.unpack_from('<H', data, pe + 6)[0]
    table = pe + 24 + struct.unpack_from('<H', data, pe + 20)[0]
    sections = {}
    for index in range(count):
      entry = table + index * 40
      name = data[entry:entry + 8].rstrip(b'\0')
      if name != b'.rsrc':
        size, rva, raw_size, raw = struct.unpack_from('<IIII', data, entry + 8)
        sections[name] = data[raw:raw + min(size, raw_size)]
    return sections


if __name__ == '__main__':
  unittest.main()
