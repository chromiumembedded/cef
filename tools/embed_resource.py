# Copyright (c) 2026 The Chromium Embedded Framework Authors. All rights
# reserved. Use of this source code is governed by a BSD-style license that
# can be found in the LICENSE file.
"""Offline Windows PE resource edits. Edit before Authenticode signing.

Each operation publishes a verified sibling copy atomically. Targets must be
ordinary writable files, not running or mapped. ACLs, hard-link identity,
alternate streams, signed overlays and concurrent edits are outside this API.
Import and --help work on other platforms. No CEF-specific schema is assumed.
Windows may drop pre-existing zero-byte resource entries during rewriting;
verification rejects such an edit and leaves the original target unchanged.
"""

import argparse
import contextlib
from collections.abc import Mapping
import ctypes
from ctypes import wintypes
import json
import os
import shutil
import stat
import struct
import sys
import tempfile


def _name(value):
  if not isinstance(value, str):
    raise TypeError('resource name must be str')
  if not value or '\0' in value or value.startswith('#'):
    raise ValueError('resource name must be nonempty, without NUL or leading #')
  # Windows canonicalizes resource names on update. Canonicalize before
  # exact-key lookup too, so mixed-case callers get the same stable identity.
  value = value.upper()
  if len(value.encode('utf-16le')) // 2 > 65535:
    raise ValueError('resource name exceeds 65535 UTF-16 code units')
  return value


def _integer(value, minimum=0):
  if isinstance(value, bool) or not isinstance(value, int):
    raise TypeError('resource ID/language must be an integer')
  if not minimum <= value <= 65535:
    raise ValueError('resource ID/language out of range')
  return value


def _payload(value):
  if not isinstance(value, bytes):
    raise TypeError('payload must be bytes')
  if len(value) > 0xffffffff:
    raise ValueError('payload exceeds DWORD size')
  return value


def _target(value):
  path = os.path.abspath(os.fsdecode(os.fspath(value)))
  if '\0' in path:
    raise ValueError('target path contains NUL')
  return path


class _Windows:
  """Lazy, explicitly typed Win32 bindings; no target code is executed."""

  _signatures = None
  callbacks = None

  def __init__(self):
    if os.name != 'nt':
      raise OSError('resource editing is supported only on Windows')
    self.dll = ctypes.WinDLL('kernel32', use_last_error=True)
    for name, (arguments, result) in self._get_signatures().items():
      function = getattr(self.dll, name)
      function.argtypes = arguments
      function.restype = result

  @classmethod
  def _get_signatures(cls):
    if cls._signatures is not None:
      return cls._signatures
    pointer = ctypes.c_void_p
    cls.callbacks = (ctypes.WINFUNCTYPE(wintypes.BOOL, pointer, pointer,
                                        ctypes.c_ssize_t),
                     ctypes.WINFUNCTYPE(wintypes.BOOL, pointer, pointer,
                                        pointer, ctypes.c_ssize_t),
                     ctypes.WINFUNCTYPE(wintypes.BOOL, pointer, pointer,
                                        pointer, wintypes.WORD,
                                        ctypes.c_ssize_t))
    signatures = {
        'LoadLibraryExW': ([wintypes.LPCWSTR, pointer,
                            wintypes.DWORD], pointer),
        'FreeLibrary': ([pointer], wintypes.BOOL),
        'EnumResourceTypesExW': ([
            pointer, cls.callbacks[0], ctypes.c_ssize_t, wintypes.DWORD,
            wintypes.WORD
        ], wintypes.BOOL),
        'EnumResourceNamesExW': ([
            pointer, pointer, cls.callbacks[1], ctypes.c_ssize_t,
            wintypes.DWORD, wintypes.WORD
        ], wintypes.BOOL),
        'EnumResourceLanguagesExW': ([
            pointer, pointer, pointer, cls.callbacks[2], ctypes.c_ssize_t,
            wintypes.DWORD, wintypes.WORD
        ], wintypes.BOOL),
        'FindResourceExW': ([pointer, pointer, pointer,
                             wintypes.WORD], pointer),
        'SizeofResource': ([pointer, pointer], wintypes.DWORD),
        'LoadResource': ([pointer, pointer], pointer),
        'LockResource': ([pointer], pointer),
        'BeginUpdateResourceW': ([wintypes.LPCWSTR, wintypes.BOOL], pointer),
        'UpdateResourceW': (
            [pointer, pointer, pointer, wintypes.WORD, pointer,
             wintypes.DWORD], wintypes.BOOL),
        'EndUpdateResourceW': ([pointer, wintypes.BOOL], wintypes.BOOL),
    }
    cls._signatures = signatures
    return signatures

  def error(self, operation, path):
    code = ctypes.get_last_error()
    return OSError(
        code, '%s failed for %s (Windows error %d): %s' %
        (operation, path, code, ctypes.FormatError(code)), path)

  @staticmethod
  def resource(value):
    if isinstance(value, int):
      return ctypes.c_void_p(value)
    return ctypes.cast(ctypes.c_wchar_p(value), ctypes.c_void_p)

  @contextlib.contextmanager
  def _mapped(self, path):
    module = self.dll.LoadLibraryExW(path, None, 0x20 | 0x40)
    if not module:
      raise self.error('LoadLibraryExW', path)
    try:
      yield module
    finally:
      if not self.dll.FreeLibrary(module):
        cleanup = self.error('FreeLibrary', path)
        if sys.exc_info()[0] is None:
          raise cleanup
        _cleanup_error(sys.exc_info()[1], cleanup)

  def _enumerate(self, module, path, keys=()):
    """Copy identifiers inside callbacks; propagate callback errors afterward."""
    values, errors = [], []

    def collect(*args):
      try:
        value = args[-2] or 0
        if len(keys) < 2 and value > 65535:
          value = ctypes.wstring_at(value)
        values.append(value)
        return True
      except BaseException as error:
        errors.append(error)
        return False

    operation = ('EnumResourceTypesExW', 'EnumResourceNamesExW',
                 'EnumResourceLanguagesExW')[len(keys)]
    callback = self.callbacks[len(keys)](collect)
    identifiers = [self.resource(key) for key in keys]
    ctypes.set_last_error(0)
    # RESOURCE_ENUM_LN restricts lookup to this file, excluding companion MUI.
    ok = getattr(self.dll, operation)(module, *identifiers, callback, 0, 1, 0)
    error = ctypes.get_last_error()
    if errors:
      raise errors[0]
    if not ok and error not in (1812, 1813, 1814, 1815):
      ctypes.set_last_error(error)
      raise self.error(operation, path)
    return values

  def resources(self, path):
    result = {}
    with self._mapped(path) as module:
      for kind in self._enumerate(module, path):
        for name in self._enumerate(module, path, (kind,)):
          for language in self._enumerate(module, path, (kind, name)):
            key = (kind, name, language)
            result[key] = self.payload(module, path, *key)
    return result

  def payload(self, module, path, kind, name, language):
    entry = self.dll.FindResourceExW(module, self.resource(kind),
                                     self.resource(name), language)
    if not entry:
      raise self.error('FindResourceExW', path)
    ctypes.set_last_error(0)
    size = self.dll.SizeofResource(module, entry)
    if not size:
      if ctypes.get_last_error():
        raise self.error('SizeofResource', path)
      return b''
    loaded = self.dll.LoadResource(module, entry)
    if not loaded:
      raise self.error('LoadResource', path)
    address = self.dll.LockResource(loaded)
    if not address:
      raise OSError('LockResource failed for %s' % path)
    return ctypes.string_at(address, size)

  def update(self, path, changes):
    handle = self.dll.BeginUpdateResourceW(path, False)
    if not handle:
      raise self.error('BeginUpdateResourceW', path)
    try:
      for (resource_type, name, language), payload in changes.items():
        # NULL + zero means deletion; nonempty updates use a real buffer.
        buffer = None if payload is None else ctypes.create_string_buffer(
            payload)
        if not self.dll.UpdateResourceW(handle, self.resource(resource_type),
                                        self.resource(name), language, buffer,
                                        0 if payload is None else len(payload)):
          raise self.error('UpdateResourceW', path)
      consumed = handle
      handle = None
      if not self.dll.EndUpdateResourceW(consumed, False):
        raise self.error('EndUpdateResourceW(commit)', path)
    finally:
      if handle and not self.dll.EndUpdateResourceW(handle, True):
        cleanup = self.error('EndUpdateResourceW(discard)', path)
        if sys.exc_info()[0] is None:
          raise cleanup
        _cleanup_error(sys.exc_info()[1], cleanup)


def _cleanup_error(primary, cleanup):
  # Python 3.6 has no add_note. Keep the primary exception's type and details.
  primary.args = primary.args + ('cleanup failed: %s' % cleanup,)
  if isinstance(primary, OSError):
    primary.strerror = '%s; cleanup failed: %s' % (primary.strerror or
                                                   primary, cleanup)


def _transaction(target, prepare):
  windows = _Windows()
  info = os.lstat(target)
  if (not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode) or
      getattr(info, 'st_file_attributes', 0) & 0x400):
    raise OSError('target must be an ordinary file, not a reparse point: %s' %
                  target)
  if not info.st_mode & stat.S_IWRITE:
    raise OSError('target is not writable: %s' % target)
  descriptor, temporary = tempfile.mkstemp(prefix='.%s.' %
                                           os.path.basename(target),
                                           suffix='.tmp',
                                           dir=os.path.dirname(target))
  try:
    os.close(descriptor)
    shutil.copyfile(target, temporary)
    before = windows.resources(temporary)
    changes = prepare(before)
    changes = {
        key: value
        for key, value in changes.items()
        if key not in before or before[key] != value
    }
    if not changes:
      return
    expected = dict(before)
    for key, value in changes.items():
      if value is None:
        expected.pop(key, None)
      else:
        expected[key] = value
    windows.update(temporary, changes)
    if windows.resources(temporary) != expected:
      raise OSError('resource verification failed for %s' % target)
    os.replace(temporary, target)
  except OSError as error:
    error.args = error.args + ('target: %s' % target,)
    if error.strerror:
      error.strerror += '; target: %s' % target
    raise
  finally:
    primary = sys.exc_info()[1]
    if os.path.exists(temporary):
      try:
        os.unlink(temporary)
      except OSError as cleanup:
        if primary is None:
          raise
        _cleanup_error(primary, cleanup)


def embed_rcdata(target_path, resource_name, payload):
  """Replace every language of named RCDATA, or add neutral language 0.

  Payload is exact nonempty bytes. Windows rejects zero-byte updates; an empty
  payload raises ValueError (the installer treats empty config as missing).
  Return None. Invalid arguments raise TypeError/ValueError; edits raise OSError.
  """
  target = _target(target_path)
  name = _name(resource_name)
  _payload(payload)
  if not payload:
    raise ValueError('RCDATA payload must not be empty (Windows error 87)')

  def prepare(resources):
    languages = sorted(key[2] for key in resources if key[:2] == (10, name))
    return {(10, name, language): payload for language in languages or [0]}

  _transaction(target, prepare)


def _ico(data):
  _payload(data)
  if len(data) < 6:
    raise ValueError('truncated ICO header')
  reserved, kind, count = struct.unpack_from('<HHH', data)
  end = 6 + count * 16
  if reserved or kind != 1 or not count or end > len(data):
    raise ValueError('invalid ICO directory')
  images = []
  for index in range(count):
    offset = 6 + index * 16
    metadata = data[offset:offset + 8]
    length, start = struct.unpack_from('<II', data, offset + 8)
    if metadata[3] or not length or start < end or start + length > len(data):
      raise ValueError('invalid ICO image bounds/reserved field')
    images.append((metadata, data[start:start + length]))
  return images


def _group(data):
  if len(data) < 6:
    raise ValueError('truncated icon group')
  reserved, kind, count = struct.unpack_from('<HHH', data)
  if reserved or kind != 1 or not count or len(data) != 6 + count * 14:
    raise ValueError('invalid icon group directory')
  entries = []
  for index in range(count):
    offset = 6 + index * 14
    length, image_id = struct.unpack_from('<IH', data, offset + 8)
    if data[offset + 3] or not length or not image_id:
      raise ValueError('invalid icon group entry')
    entries.append((data[offset:offset + 8], length, image_id))
  return entries


def _allocate_ids(used, count):
  result = []
  for value in range(1, 65536):
    if value not in used:
      result.append(value)
      if len(result) == count:
        return result
  raise ValueError('icon image resource IDs exhausted')


def replace_icon(target_path, group_id, ico_bytes):
  """Replace an existing numeric/named group in every language using ICO bytes."""
  target = _target(target_path)
  group_id = _name(group_id) if isinstance(group_id, str) else _integer(
      group_id, 1)
  images = _ico(ico_bytes)

  def prepare(resources):
    selected = {
        key: value
        for key, value in resources.items()
        if key[:2] == (14, group_id)
    }
    if not selected:
      raise ValueError('icon group does not exist: %s' % group_id)
    groups = {
        key: _group(value) for key, value in resources.items() if key[0] == 14
    }
    identical = True
    for key in selected:
      entries = groups[key]
      actual = [(metadata, resources.get((3, image_id, key[2])))
                for metadata, length, image_id in entries]
      if actual != images or any(
          len(payload) != entry[1]
          for (_, payload), entry in zip(actual, entries)
          if payload is not None):
        identical = False
    if identical:
      return {}
    used = set(key[1] for key in resources if key[0] == 3)
    # Also avoid dangling references in other groups.
    used.update(entry[2] for entries in groups.values() for entry in entries)
    ids = _allocate_ids(used, len(images))
    group = struct.pack('<HHH', 0, 1, len(images)) + b''.join(
        metadata + struct.pack('<IH', len(payload), image_id)
        for (metadata, payload), image_id in zip(images, ids))
    changes = {}
    retained = set(entry[2] for key, entries in groups.items()
                   if key not in selected for entry in entries)
    old = set(entry[2] for key in selected for entry in groups[key])
    for key in resources:
      if key[0] == 3 and key[1] in old - retained:
        changes[key] = None
    for key in selected:
      changes[key] = group
      for (_, payload), image_id in zip(images, ids):
        changes[(3, image_id, key[2])] = payload
    return changes

  _transaction(target, prepare)


def _string_block(data):
  slots = []
  offset = 0
  for index in range(16):
    if offset + 2 > len(data):
      raise ValueError('truncated string block')
    length, = struct.unpack_from('<H', data, offset)
    end = offset + 2 + length * 2
    if end > len(data):
      raise ValueError('truncated string block text')
    slots.append(data[offset:end])
    offset = end
  if offset != len(data):
    raise ValueError('trailing string block bytes')
  return slots


def update_strings(target_path, strings, language):
  """Patch integer string IDs only in explicit language; new slots are empty.

  Text uses counted UTF-16, including NUL. Installer translations reject NUL.
  New languages need complete blocks to avoid masking Windows fallback text.
  """
  target = _target(target_path)
  _integer(language)
  if not isinstance(strings, Mapping):
    raise TypeError('strings must be a mapping')
  if not strings:
    raise ValueError('strings must not be empty')
  encoded = {}
  for string_id, text in strings.items():
    _integer(string_id)
    if not isinstance(text, str):
      raise TypeError('string values must be str')
    try:
      payload = text.encode('utf-16le')
    except UnicodeError:
      raise ValueError('string contains unpaired surrogate')
    if len(payload) // 2 > 65535:
      raise ValueError('string exceeds 65535 UTF-16 code units')
    encoded[string_id] = struct.pack('<H', len(payload) // 2) + payload

  def prepare(resources):
    blocks = {}
    for string_id, value in encoded.items():
      key = (6, string_id // 16 + 1, language)
      if key not in blocks:
        blocks[key] = _string_block(resources.get(key, b'\0\0' * 16))
      blocks[key][string_id % 16] = value
    return {key: b''.join(slots) for key, slots in blocks.items()}

  _transaction(target, prepare)


def _version_number(value):
  if not isinstance(value, str):
    raise TypeError('version must be a four-part decimal string')
  parts = value.split('.')
  if (len(parts) != 4 or any(not part or any(char not in '0123456789'
                                             for char in part)
                             for part in parts)):
    raise ValueError('version must contain four decimal components')
  numbers = [int(part) for part in parts]
  if any(number > 65535 for number in numbers):
    raise ValueError('version components must be in 0..65535')
  return struct.pack('<II', numbers[0] << 16 | numbers[1],
                     numbers[2] << 16 | numbers[3])


def _version_text(value, description):
  if not isinstance(value, str):
    raise TypeError('%s must be str' % description)
  if '\0' in value:
    raise ValueError('%s must not contain NUL' % description)
  try:
    return value.encode('utf-16le') + b'\0\0'
  except UnicodeError:
    raise ValueError('%s contains an unpaired surrogate' % description)


def _version_parse(data):
  """Parse bounded, DWORD-aligned VERSIONINFO nodes, preserving raw subtrees."""

  def parse(start, limit, depth):
    if depth > 16 or start + 6 > limit:
      raise ValueError('invalid version-info node bounds/depth')
    length, value_length, kind = struct.unpack_from('<HHH', data, start)
    end = start + length
    if length < 8 or end > limit or kind not in (0, 1):
      raise ValueError('invalid version-info node header')
    offset = start + 6
    while offset + 2 <= end and data[offset:offset + 2] != b'\0\0':
      offset += 2
    if offset + 2 > end:
      raise ValueError('unterminated version-info key')
    try:
      key = data[start + 6:offset].decode('utf-16le')
    except UnicodeError:
      raise ValueError('invalid version-info key encoding')
    offset = (offset + 2 + 3) & ~3
    size = value_length * (2 if kind else 1)
    if offset + size > end:
      # Empty containers may omit the final alignment padding.
      if size or offset - end > 3:
        raise ValueError('truncated version-info value')
      offset = end
    value = data[offset:offset + size]
    offset += size
    children = []
    names = set()
    while offset < end:
      aligned = (offset + 3) & ~3
      if aligned >= end:
        if any(data[offset:end]):
          raise ValueError('invalid version-info trailing padding')
        break
      child, offset = parse(aligned, end, depth + 1)
      identity = child['key'].casefold()
      if identity in names:
        raise ValueError('duplicate version-info key')
      names.add(identity)
      children.append(child)
    return dict(key=key,
                kind=kind,
                value=value,
                children=children,
                raw=data[start:end]), end

  root, end = parse(0, len(data), 0)
  if root['key'] != 'VS_VERSION_INFO' or root['kind'] != 0 or end != len(data):
    raise ValueError('invalid VS_VERSION_INFO root')
  return root


def _version_build(key, kind, value, children):
  data = b'\0' * 6 + _version_text(key, 'version-info key')
  data += b'\0' * (-len(data) % 4)
  data += value
  for child in children:
    data += b'\0' * (-len(data) % 4) + child
  units = len(value) // (2 if kind else 1)
  if len(data) > 65535 or units > 65535:
    raise ValueError('version-info node exceeds WORD size')
  return struct.pack('<HHH', len(data), units, kind) + data[6:]


def _version_add_translation(info, language, codepage):
  """Append a discovery pair, preserving other VarFileInfo children verbatim."""
  if info is not None and info['value']:
    raise ValueError('invalid VarFileInfo container')
  children = []
  found = False
  pair = struct.pack('<HH', language, codepage)
  for child in info['children'] if info is not None else []:
    if child['key'].casefold() != 'translation':
      children.append(child['raw'])
      continue
    found = True
    if child['kind'] != 0 or child['children'] or len(child['value']) % 4:
      raise ValueError('invalid version Translation list')
    value = child['value']
    if (language, codepage) not in list(struct.iter_unpack('<HH', value)):
      value += pair
    children.append(child['raw'] if value == child['value'] else _version_build(
        child['key'], 0, value, []))
  if not found:
    children.append(_version_build('Translation', 0, pair, []))
  if info is None:
    return _version_build('VarFileInfo', 1, b'', children)
  if children == [child['raw'] for child in info['children']]:
    return info['raw']
  return _version_build(info['key'], info['kind'], b'', children)


def _version_patch(data, strings, versions, language, codepage):
  root = _version_parse(data)
  fixed = root['value']
  if versions:
    if len(fixed) != 52 or struct.unpack_from('<I', fixed)[0] != 0xfeef04bd:
      raise ValueError('version resource lacks valid VS_FIXEDFILEINFO')
    fixed = bytearray(fixed)
    for key, (binary, text) in versions.items():
      offset = 8 if key == 'FileVersion' else 16
      fixed[offset:offset + 8] = binary
    fixed = bytes(fixed)
  matched = False
  create = bool(strings) and language is not None and codepage is not None
  created = False
  has_string_info = False
  defaults = {
      name.casefold(): (name, _version_text(text, name))
      for name, (_, text) in versions.items()
  }
  requested = dict(defaults)
  requested.update({
      name.casefold(): (name, value) for name, value in strings.items()
  })

  def new_table():
    return _version_build('%04x%04x' % (language, codepage), 1, b'', [
        _version_build(name, 1, value, [])
        for name, value in requested.values()
    ])

  root_children = []
  for info in root['children']:
    if info['key'].casefold() != 'stringfileinfo':
      root_children.append(info['raw'])
      continue
    if info['value'] or info['kind'] != 1:
      raise ValueError('invalid StringFileInfo container')
    has_string_info = True
    tables = []
    identities = set()
    for table in info['children']:
      key = table['key']
      if (len(key) != 8 or
          any(char not in '0123456789abcdefABCDEF' for char in key) or
          table['value'] or table['kind'] != 1):
        raise ValueError('invalid version string-table key/container')
      identity = (int(key[:4], 16), int(key[4:], 16))
      if identity in identities:
        raise ValueError('duplicate version language/code-page table')
      identities.add(identity)
      selected = ((language is None or language == identity[0]) and
                  (codepage is None or codepage == identity[1]))
      matched = matched or selected
      patch = dict(requested if selected else defaults)
      entries = []
      for entry in table['children']:
        name = entry['key']
        if (entry['kind'] != 1 or entry['children'] or entry['value'] and
            (not entry['value'].endswith(b'\0\0') or len(entry['value']) % 2)):
          raise ValueError('invalid version string entry')
        _, value = patch.pop(name.casefold(), (name, entry['value']))
        entries.append(entry['raw'] if value ==
                       entry['value'] else _version_build(name, 1, value, []))
      entries.extend(
          _version_build(name, 1, value, []) for name, value in patch.values())
      raw = _version_build(key, 1, b'', entries)
      tables.append(table['raw'] if entries ==
                    [entry['raw'] for entry in table['children']] else raw)
    if create and (language, codepage) not in identities:
      tables.append(new_table())
      matched = created = True
    root_children.append(info['raw'] if tables ==
                         [table['raw'] for table in info['children']
                         ] else _version_build(info['key'], 1, b'', tables))
  if create and not has_string_info:
    root_children.append(_version_build('StringFileInfo', 1, b'',
                                        [new_table()]))
    matched = created = True
  if created:
    for index, info in enumerate(root['children']):
      if info['key'].casefold() == 'varfileinfo':
        root_children[index] = _version_add_translation(info, language,
                                                        codepage)
        break
    else:
      root_children.append(_version_add_translation(None, language, codepage))
  if fixed == root['value'] and root_children == [
      child['raw'] for child in root['children']
  ]:
    return data, matched
  return _version_build(root['key'], root['kind'], fixed,
                        root_children), matched


def update_version_info(target_path,
                        strings=None,
                        file_version=None,
                        product_version=None,
                        language=None,
                        codepage=None,
                        resource_id=1):
  """Patch existing RT_VERSION resources, retaining identity and translations.

  Numeric versions are four-part decimal strings and update every resource
  language and displayed FileVersion/ProductVersion. Explicit string values
  override those defaults in existing selected language/code-page tables.
  Filters apply to string-table identities, not outer resource languages.
  With explicit language and codepage, a text patch creates a missing table
  from supplied fields and adds its Translation discovery pair. No fields are
  copied from another language. No new RT_VERSION resource is created. Other
  fixed fields, unknown children and unrelated resources remain unchanged.
  """
  target = _target(target_path)
  _integer(resource_id, 1)
  if language is not None:
    _integer(language)
  if codepage is not None:
    _integer(codepage)
  if strings is None:
    strings = {}
  if not isinstance(strings, Mapping):
    raise TypeError('version strings must be a mapping')
  encoded = {}
  identities = set()
  for key, text in strings.items():
    if not isinstance(key, str) or not key or '\\' in key:
      raise ValueError(
          'version string names must be nonempty without backslash')
    _version_text(key, 'version string name')
    if key.casefold() in identities:
      raise ValueError('duplicate case-insensitive version string name')
    identities.add(key.casefold())
    encoded[key] = _version_text(text, 'version string value')
    _version_build(key, 1, encoded[key], [])
  versions = {}
  for name, value in (('FileVersion', file_version), ('ProductVersion',
                                                      product_version)):
    if value is not None:
      versions[name] = (_version_number(value),
                        '.'.join(str(int(part)) for part in value.split('.')))
  if not encoded and not versions:
    raise ValueError('at least one version field is required')

  def prepare(resources):
    selected = {
        key: value
        for key, value in resources.items()
        if key[:2] == (16, resource_id)
    }
    if not selected:
      raise ValueError('version resource does not exist: %s' % resource_id)
    changes = {}
    matched = False
    for key, value in selected.items():
      changes[key], found = _version_patch(value, encoded, versions, language,
                                           codepage)
      matched = matched or found
    if encoded and not matched:
      raise ValueError('no existing version string table matches the selection')
    return changes

  _transaction(target, prepare)


def _json_object(data):

  def pairs(entries):
    result = {}
    for key, value in entries:
      if key in result:
        raise ValueError('duplicate JSON key: %s' % key)
      result[key] = value
    return result

  result = json.loads(data.decode('utf-8'), object_pairs_hook=pairs)
  if not isinstance(result, dict):
    raise ValueError('input JSON must be an object')
  return result


def _json_strings(data):

  def pairs(entries):
    result = {}
    for key, value in entries:
      if any(ord(char) > 127 for char in key):
        raise ValueError('string ID must be canonical decimal')
      if not key.isdigit() or str(int(key)) != key:
        raise ValueError('string ID must be canonical decimal')
      number = int(key)
      if number in result:
        raise ValueError('duplicate string ID')
      result[number] = value
    return result

  result = json.loads(data.decode('utf-8'), object_pairs_hook=pairs)
  if not isinstance(result, dict):
    raise ValueError('strings JSON must be an object')
  return result


def _number(value):
  return int(value, 16 if value.lower().startswith('0x') else 10)


def main(argv=None):
  parser = argparse.ArgumentParser(description=__doc__)
  commands = parser.add_subparsers(dest='command')
  for command in ('rcdata', 'icon', 'strings', 'version'):
    child = commands.add_parser(command)
    child.add_argument('--target', required=True)
    child.add_argument('--input', required=True)
    if command == 'icon':
      group = child.add_mutually_exclusive_group(required=True)
      group.add_argument('--id', type=_number)
      group.add_argument('--name')
    elif command == 'rcdata':
      child.add_argument('--name', required=True)
    elif command == 'strings':
      child.add_argument('--language', type=_number, required=True)
    else:
      child.add_argument('--id', type=_number, default=1)
      child.add_argument('--language', type=_number)
      child.add_argument('--codepage', type=_number)
  args = parser.parse_args(argv)
  if args.command is None:
    parser.error('a subcommand is required')
  try:
    with open(args.input, 'rb') as source:
      data = source.read()
    if args.command == 'rcdata':
      embed_rcdata(args.target, args.name, data)
    elif args.command == 'icon':
      replace_icon(args.target, args.id if args.id is not None else args.name,
                   data)
    elif args.command == 'strings':
      update_strings(args.target, _json_strings(data), args.language)
    else:
      patch = _json_object(data)
      if set(patch) - {'strings', 'file_version', 'product_version'}:
        raise ValueError('unknown version JSON field')
      update_version_info(args.target,
                          language=args.language,
                          codepage=args.codepage,
                          resource_id=args.id,
                          **patch)
  except (TypeError, ValueError) as error:
    parser.error(str(error))
  except OSError as error:
    print('%s: %s' % (args.target, error), file=sys.stderr)
    return 1
  return 0


if __name__ == '__main__':
  sys.exit(main())
