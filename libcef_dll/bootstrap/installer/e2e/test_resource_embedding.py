# Copyright (c) 2026 The Chromium Embedded Framework Authors. All rights
# reserved. Use of this source code is governed by a BSD-style license that
# can be found in the LICENSE file.
"""Build-artifact resource edits; runtime consumption lives in install/launcher.

Reuse the direct suite's independent readers without altering discovery paths.
All native mappings are released before the next edit/publication.
"""

import importlib.util
import os
import shutil
import subprocess
import sys
from unittest import mock

from e2e_test_base import E2ETestBase, resource_tool

_SPEC = importlib.util.spec_from_file_location(
    '_cef_resource_test_readers',
    os.path.join(os.path.dirname(resource_tool.__file__),
                 'embed_resource_test.py'))
_READERS = importlib.util.module_from_spec(_SPEC)
with mock.patch.dict(sys.modules, {'embed_resource': resource_tool}):
  _SPEC.loader.exec_module(_READERS)


class TestResourceEmbedding(E2ETestBase):

  def test_documented_cli_recipes(self):
    target = os.path.join(self.temp_dir, 'cefclient.exe')
    shutil.copyfile(self.bootstrap_exe, target)
    _READERS.write(
        os.path.join(self.temp_dir, 'config.json'),
        b'{"appid":"...","vmin":"...","abi_hash":"...",'
        b'"enable_explicit_modes":true}')
    os.mkdir(os.path.join(self.temp_dir, 'branding'))
    _READERS.write(
        os.path.join(self.temp_dir, 'branding', 'strings.en-US.json'),
        b'{"210":"My Application Setup","221":"$1 percent",'
        b'"222":"$1\\n\\nError code: $2"}')
    _READERS.write(
        os.path.join(self.temp_dir, 'branding', 'version.json'),
        b'{"file_version":"1.2.3.4","product_version":"1.2.0.0",'
        b'"strings":{"CompanyName":"My Company",'
        b'"FileDescription":"My Application","ProductName":"My Product",'
        b'"OriginalFilename":"MyApp.exe"}}')
    _READERS.write(
        os.path.join(self.temp_dir, 'branding', 'version.de-DE.json'),
        b'{"strings":{"CompanyName":"Meine Firma",'
        b'"FileDescription":"Meine Anwendung","ProductName":"Mein Produkt"}}')
    recipes = [
        ['rcdata', '--input', 'config.json', '--name', 'CEF_INSTALLER_CONFIG'],
        [
            'icon', '--id', '32512', '--input',
            os.path.join(self.generate_resource_assets(), 'multi.ico')
        ],
        [
            'strings', '--language', '1033', '--input',
            os.path.join('branding', 'strings.en-US.json')
        ],
        ['version', '--input',
         os.path.join('branding', 'version.json')],
        [
            'version', '--input',
            os.path.join('branding', 'version.de-DE.json'), '--language',
            '1031', '--codepage', '1200'
        ],
    ]
    for recipe in recipes:
      result = subprocess.run([sys.executable, resource_tool.__file__] +
                              recipe + ['--target', target],
                              cwd=self.temp_dir,
                              capture_output=True,
                              timeout=30)
      self.assertEqual(0, result.returncode, result.stderr)
      self.assertEqual(b'', result.stdout)
      self.assertEqual(b'', result.stderr)
    reader = _READERS.NativeReader(target)
    try:
      reader.icon(32512)
      self.assertEqual('My Application Setup', reader.string(210, 1033))
      self.assertEqual('$1 percent', reader.string(221, 1033))
      self.assertEqual('$1\n\nError code: $2', reader.string(222, 1033))
      self.assertEqual(
          _READERS.read(os.path.join(self.temp_dir, 'config.json')),
          reader.payload(10, 'CEF_INSTALLER_CONFIG', 0))
    finally:
      reader.close()
    version = _READERS.NativeVersion(target)
    self.assertEqual((0x10002, 0x30004, 0x10002, 0), version.fixed()[2:6])
    self.assertEqual('My Company', version.text('CompanyName'))
    self.assertEqual('My Application', version.text('FileDescription'))
    self.assertEqual('My Product', version.text('ProductName'))
    self.assertEqual('MyApp.exe', version.text('OriginalFilename'))
    self.assertEqual('Meine Firma', version.text('CompanyName', 1031, 1200))
    self.assertEqual('Meine Anwendung',
                     version.text('FileDescription', 1031, 1200))
    self.assertEqual('Mein Produkt', version.text('ProductName', 1031, 1200))
    self.assertIn((1031, 1200), version.translations())

  def test_bootstrap_branding_and_config_coexist(self):
    target = os.path.join(self.temp_dir, 'resource-copy.exe')
    shutil.copyfile(self.bootstrap_exe, target)
    before = _READERS.inventory(target)
    original_groups = {
        key: value for key, value in before.items() if key[0] == 14
    }
    selected = set(key for key in original_groups if key[1] == 32512)
    self.assertTrue(selected)
    icon = _READERS.read(
        os.path.join(self.generate_resource_assets(), 'multi.ico'))
    resource_tool.replace_icon(target, 32512, icon)
    after_icon = _READERS.inventory(target)
    self.assertEqual(selected,
                     set(key for key in after_icon if key[:2] == (14, 32512)))
    for key, value in before.items():
      if key[0] not in (3, 14) or key[0] == 14 and key not in selected:
        self.assertEqual(value, after_icon[key], key)
    reader = _READERS.NativeReader(target)
    try:
      reader.icon(32512)
      boundary = [reader.string(number, 1033) for number in (223, 224)]
    finally:
      reader.close()
    patch = {210: 'Branded Setup', 221: '$1 percent', 222: '$1\nError code: $2'}
    resource_tool.update_strings(target, patch, 1033)
    after_strings = _READERS.inventory(target)
    for key, value in after_icon.items():
      if key != (6, 14, 1033):
        self.assertEqual(value, after_strings[key], key)
    reader = _READERS.NativeReader(target)
    try:
      for number, value in patch.items():
        self.assertEqual(value, reader.string(number, 1033))
      self.assertEqual(boundary,
                       [reader.string(number, 1033) for number in (223, 224)])
      reader.icon(32512)
    finally:
      reader.close()
    # Supply the entire new block: sparse blocks mask language fallback.
    resource_tool.update_strings(
        target,
        {number: 'Translated %d' % number for number in range(208, 224)}, 1031)
    after_translation = _READERS.inventory(target)
    self.assertEqual(
        after_strings, {
            key: value
            for key, value in after_translation.items()
            if key != (6, 14, 1031)
        })
    self.embed_config_resource(target, {'appid': 'test', 'vmin': '1.0'})
    final = _READERS.inventory(target)
    self.assertEqual(
        after_translation, {
            key: value
            for key, value in final.items()
            if key[:2] != (10, 'CEF_INSTALLER_CONFIG')
        })
    resource_tool.update_version_info(target, {
        'FileDescription': 'Branded Application',
        'CompanyName': 'Example Company',
    },
                                      file_version='1.2.3.4')
    after_version = _READERS.inventory(target)
    self.assertEqual(
        {
            key: value for key, value in final.items() if key[0] != 16
        }, {
            key: value for key, value in after_version.items() if key[0] != 16
        })
    self.assertEqual('Branded Application',
                     _READERS.NativeVersion(target).text('FileDescription'))
    reader = _READERS.NativeReader(target)
    try:
      reader.icon(32512)
      self.assertEqual('Branded Setup', reader.string(210, 1033))
      self.assertIn(b'"appid": "test"',
                    reader.payload(10, 'CEF_INSTALLER_CONFIG', 0))
    finally:
      reader.close()
