# Embedding Resources with Python

The standalone [Python utility](embed_resource.py) uses only the standard
library and Windows resource APIs. The script can be downloaded and used
independently of a CEF/Chromium checkout.

The examples run on Windows from an application staging directory containing
`embed_resource.py` and `MyApp.exe`, a copy of `bootstrap.exe` renamed for your
application. Input files are relative to that directory. Adjust the script,
input, and target paths as needed. See the [build integration
guide](../libcef_dll/bootstrap/installer/README.md#build-integration)
for configuration and branding requirements.

Targets must be ordinary writable EXE/DLL files, not symlinks/reparse points,
and should not be running or mapped. Each command edits a sibling copy, verifies
its resource contents, and replaces the target only on success. Unrelated
resources are preserved; identical edits preserve bytes and mtime. On failure
before publication the target remains unchanged. **Edit resources before final
Authenticode signing**; editing invalidates existing signatures and the utility
does not sign files.

Windows can drop pre-existing zero-byte resource entries while rewriting a PE.
If that would remove an unrelated resource, verification rejects the edit and
preserves the original target.

## Configuration or other named RCDATA

1. Create `config.json`. Use the same `appid`, `vmin`, and `abi_hash` as the
   client DLL's config so the exe registers/unregisters the same application.
   `appid` and `vmin` are required — the config parse fails without them.
   ```json
   {
     "appid": "...",
     "vmin": "...",
     "abi_hash": "...",
     "enable_explicit_modes": true
   }
   ```

2. Embed the file bytes without RC/RES compilation:
   ```powershell
   python embed_resource.py rcdata `
     --input config.json `
     --target MyApp.exe `
     --name CEF_INSTALLER_CONFIG
   ```

The tool does not validate JSON, change encoding, or append bytes; the installer
validates the config when reading it. Empty input is rejected before mutation
because Windows rejects zero-byte resource updates (the installer also treats an
empty config as missing). Any named RCDATA resource can be embedded with
`--name`; names cannot be empty, contain NUL, or begin with `#`. New resources
use neutral language 0. Replacement updates every existing language of that name
so stale localized config cannot win lookup; other resources and language IDs
remain unchanged. Names are normalized to uppercase before lookup/update,
matching Windows resource-name conventions; use uppercase identifiers in RC
source as well.

## Existing icon group

Use an ICO file containing the desired sizes. Select the existing group
explicitly: the bootstrap's `IDI_APPLICATION` is numeric ID 32512. For example,
with your icon saved as `branding/app.ico`:

```powershell
python embed_resource.py icon `
  --target MyApp.exe `
  --id 32512 --input branding\app.ico
```

Use `--name GROUP_NAME` instead of `--id` for a named group. Every language of
the selected group is replaced, preserving group identity; other groups and
shared images are retained. Both BMP/DIB and PNG-backed ICO entries are
supported. Replacement cannot force Explorer's icon cache to refresh or override
icons selected by application window code, shortcuts, or AppUserModelID.

## Localized string tables

Create `branding/strings.en-US.json` as a UTF-8 JSON object with unique,
canonical decimal string-ID keys and string values:

```json
{
  "210": "My Application Setup",
  "221": "$1 percent",
  "222": "$1\n\nError code: $2"
}
```

```powershell
python embed_resource.py strings `
  --target MyApp.exe `
  --language 1033 --input branding\strings.en-US.json
```

Language is required and accepts decimal or `0x` hexadecimal IDs. Only the
selected language and supplied slots are patched. See
[installer_resources.h](../libcef_dll/bootstrap/installer/installer_resources.h)
for authoritative IDs. Preserve `$1` for percent format 221 and both `$1` and
`$2` for error format 222. The generic tool permits counted NUL text, but
installer translations must not contain NUL: the installer rejects them and
falls back.

An empty value writes an empty slot, indistinguishable from a missing string.
New blocks start with empty slots; no other language is copied implicitly.
Supply every desired string in each block for a new localization, since Windows
fallback occurs at block (16-string) granularity and sparse new blocks can mask
fallback text. Unmodified slots, blocks and languages remain exact. This edits
`RT_STRING`, not the StringTable inside version information.

## File and version information

Create `branding/version.json` as a UTF-8 JSON object:

```json
{
  "file_version": "1.2.3.4",
  "product_version": "1.2.0.0",
  "strings": {
    "CompanyName": "My Company",
    "FileDescription": "My Application",
    "ProductName": "My Product",
    "OriginalFilename": "MyApp.exe"
  }
}
```

```powershell
python embed_resource.py version `
  --target MyApp.exe `
  --input branding\version.json
```

The existing numeric `RT_VERSION` resource ID defaults to 1; use `--id` to
select another. An existing resource is required. Each supplied numeric version
has exactly four decimal components in 0..65535. Numeric changes update every
outer resource language and set the displayed `FileVersion`/`ProductVersion`
strings in every existing translation table. An explicit string with either name
overrides that displayed default, for example `"ProductVersion": "1.2 beta"`.
File properties do not change compiled CEF/API compatibility.

The `strings` object adds or replaces text fields in version-info StringTables,
including `InternalName`, `LegalCopyright` and `Comments`. Field names are
matched case-insensitively; duplicate aliases are rejected in both patches and
existing version trees. Existing field spelling is preserved. Omitted fields are
retained. Text must be valid Unicode without NUL. By default the supplied text
applies to all existing tables. To patch a translation only, add `--language
1033 --codepage 1200`; each optional filter accepts decimal or `0x` hexadecimal
and matches the table identity. Filters apply to explicit text patches; numeric
versions and their displayed defaults still update everywhere. With both
`--language` and `--codepage`, a missing table is created from the supplied
fields and added to the version resource's translation list. Without both IDs, a
text patch matching no existing table fails without changing the target. The
outer resource language and inner StringTable language are separate; all outer
variants of the selected ID are inspected so language fallback cannot hide stale
metadata.

### Adding a version-info translation

For example, create `branding/version.de-DE.json`:

```json
{
  "strings": {
    "CompanyName": "Meine Firma",
    "FileDescription": "Meine Anwendung",
    "ProductName": "Mein Produkt"
  }
}
```

```powershell
python embed_resource.py version `
  --target MyApp.exe `
  --input branding\version.de-DE.json --language 1031 --codepage 1200
```

Supply every field wanted in the new translation; another language's fields are
not copied. Existing translations and numeric versions remain unchanged unless
explicitly patched. Missing StringFileInfo and VarFileInfo containers are
created inside the existing version resource as needed.

## General usage and testing

Unmodified tables, existing translation-list entries, other fixed information
(flags, file type/OS, dates), unknown child blocks and unrelated resources are
preserved. Invalid input, malformed version resources and size overflows fail
safely. The same temporary-copy, no-op, signing-order and failure rules apply as
for other edits. At least one nonempty text patch or numeric version is
required; each JSON field is optional, duplicate or unknown top-level keys are
rejected.

PE resource enumeration and reading use Win32 APIs. An independent raw PE
reader in the tests verifies resource contents and preservation, including
distinct neutral and localized entries.

Commands emit no success output. Exit codes are 0 for success, 2 for invalid
arguments/input, and 1 for operational failures (with target/error details on
stderr). Import and `--help` work on other platforms; editing requires Windows.
The importable APIs are `embed_rcdata(path, name, bytes)`, `replace_icon(path,
group_id, ico_bytes)`, `update_strings(path, {integer_id: text}, language)`, and
`update_version_info(path, strings=None, file_version=None,
product_version=None, language=None, codepage=None, resource_id=1)`; they return
`None`, raise `TypeError`/`ValueError` for invalid arguments, and `OSError` for
edit failures. The standalone tool and direct tests support Python 3.6 or newer.

The direct tests in `cef/tools/embed_resource_test.py` use locally compiled
x86/x64/ARM64 PE fixtures. Build them and set `CEF_RESOURCE_FIXTURE_DIR`
following the [fixture README](testdata/embed_resource/README.md). Tests
requiring these fixtures skip when the directory is not configured; installer
E2E tests use their existing build outputs instead. The direct native tests
execute temporary EXE fixture copies to verify that resource editing preserves
executable behavior.

The optional Resource Hacker comparison in `cef/tools/embed_resource_test.py`
runs when `CEF_RESOURCE_HACKER_PATH` points to an available
`ResourceHacker.exe`. It compares every resource payload and non-resource
section's meaningful contents byte for byte on standalone x86/x64/ARM64 EXE/DLL
fixtures, and reports whole-file equality separately. PE checksums, resource
directory metadata, padding and layout can differ between editors. Resource
Hacker is never a runtime or mandatory-test dependency.

No RC compiler, PNG/SVG-to-ICO conversion, cursor editing, or new
version-resource creation is provided. Use build-time RC integration or a
broader resource editor for unsupported changes.