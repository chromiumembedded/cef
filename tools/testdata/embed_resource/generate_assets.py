# Copyright (c) 2026 The Chromium Embedded Framework Authors. All rights
# reserved. Use of this source code is governed by a BSD-style license that
# can be found in the LICENSE file.
"""Write deterministic ICO/DIB and COFF .res inputs beside the output .res.

Used by test setup and the local PE builder. The linker produces every PE
fixture. A separate .res expresses icon groups sharing the same RT_ICON ID.
"""

import os
import struct
import sys
import zlib


def generate_assets(root, resource_path=None):
  """Write test assets into an existing caller-owned directory."""

  def write(name, data):
    with open(os.path.join(root, name), 'wb') as output:
      output.write(data)

  def chunk(kind, data):
    return (struct.pack('>I', len(data)) + kind + data +
            struct.pack('>I',
                        zlib.crc32(kind + data) & 0xffffffff))

  image = (struct.pack('<IiiHHIIiiII', 40, 16, 32, 1, 32, 0, 1024, 0, 0, 0, 0) +
           bytes([0, 128, 255, 255]) * 256 + bytes(64))
  # Fixed stored DEFLATE block avoids zlib compressor-version drift.
  pixels = (b'\0' + bytes([255, 128, 0, 255]) * 32) * 32
  compressed = (b'\x78\x01\x01' + struct.pack('<HH', len(pixels),
                                              len(pixels) ^ 65535) + pixels +
                struct.pack('>I',
                            zlib.adler32(pixels) & 0xffffffff))
  png = (b'\x89PNG\r\n\x1a\n' +
         chunk(b'IHDR', struct.pack('>IIBBBBB', 32, 32, 8, 6, 0, 0, 0)) +
         chunk(b'IDAT', compressed) + chunk(b'IEND', b''))
  write('image.dib', image)
  metadata = struct.pack('<BBBBHH', 16, 16, 0, 0, 1, 32)
  groups = {}
  for name, image_id in [('shared.group', 1), ('other.group', 2)]:
    groups[name] = (struct.pack('<HHH', 0, 1, 1) + metadata +
                    struct.pack('<IH', len(image), image_id))
    write(name, groups[name])
  for name, entries in [('multi.ico', [(16, image), (32, png)]),
                        ('single.ico', [(16, image)])]:
    offset = 6 + len(entries) * 16
    directory = b''
    for size, payload in entries:
      directory += struct.pack('<BBBBHHII', size, size, 0, 0, 1, 32,
                               len(payload), offset)
      offset += len(payload)
    write(
        name,
        struct.pack('<HHH', 0, 1, len(entries)) + directory +
        b''.join(payload for _, payload in entries))

  def identifier(value):
    if isinstance(value, int):
      return struct.pack('<HH', 65535, value)
    return value.encode('utf-16le') + b'\0\0'

  def align(data):
    return data + bytes((-len(data)) % 4)

  def resource(kind, name, language, data):
    header = align(identifier(kind) + identifier(name))
    header += struct.pack('<IHHII', 0, 0x1030, language, 0, 0)
    return (struct.pack('<II', len(data),
                        len(header) + 8) + header + align(data))

  resources = resource(0, 0, 0, b'')
  for language in (0, 1033):
    resources += resource(3, 1, language, image)
    resources += resource(14, 32512, language, groups['shared.group'])
  for image_id in (2, 99):
    resources += resource(3, image_id, 0, image)
  resources += resource(14, 'NAMED_GROUP', 0, groups['shared.group'])
  resources += resource(14, 32513, 0, groups['other.group'])
  with open(resource_path or os.path.join(root, 'icons.res'), 'wb') as output:
    output.write(resources)


if __name__ == '__main__':
  resource_path = os.path.abspath(sys.argv[1])
  generate_assets(os.path.dirname(resource_path), resource_path)
