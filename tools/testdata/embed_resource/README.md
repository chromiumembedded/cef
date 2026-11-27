# Resource editor fixtures

PE binaries are built locally from `fixture.c` and `fixture.rc`; executable
fixtures are not checked in. The EXE entry returns 42; the DLL exports
`fixture_value` and has no entry point. None imports a CRT or SDK library.
`*-empty.bin` have no resource directory. `*-exe.bin` and `*-dll.bin` include
the RC resources and the icon resources emitted by `generate_assets.py`; only
DLLs have seeded config in neutral and English languages. All resource names use
uppercase, as expected by Windows resource-name lookup. The named and numeric
groups share image 1; image 99 is an unrelated orphan. Version information
includes English/French Unicode tables, a second English code page, a
translation list, and a private child block to check preservation.

## Build and run

Building requires Visual Studio C++ x86/x64 and ARM64 build tools and the
Windows SDK. The builder detects the native Windows host architecture (x86, x64,
or ARM64) and locates matching MSVC compilers, linker, and resource compiler,
including when Python runs under emulation. No developer shell or LLVM tools are
needed. From `chromium/src` in PowerShell:

```powershell
$fixtureBuild = Join-Path (Get-Location) 'cef\tmp\resource_fixture_build'
python cef\tools\testdata\embed_resource\build_fixtures.py `
  --output-dir "$fixtureBuild"
if ($LASTEXITCODE -ne 0) { throw 'Fixture build failed' }
$env:CEF_RESOURCE_FIXTURE_DIR = $fixtureBuild
python cef\tools\embed_resource_test.py -v
```

Use `--msvc-dir` to select an MSVC version directory containing `bin`,
`--sdk-version` to select an exact installed SDK version, or `--rc` to select a
resource compiler explicitly. An explicit compiler path takes precedence over
SDK version selection. By default, the builder uses the newest Visual Studio
installation whose default tools support the host and all fixture targets, and
the newest installed Windows SDK resource compiler for the host architecture.
The builder writes all generated assets, intermediates, and nine x86/x64/ARM64
PE fixtures into `--output-dir`, leaving the checked-in sources unchanged.
Rebuild after changing the fixture sources. No Chromium build output or CEF
libraries are needed.

Tests use only the locally built PE files in `CEF_RESOURCE_FIXTURE_DIR`. They
copy these to disposable EXE/DLL names before editing. On Windows, the native
round-trip test executes EXE copies for architectures the host can run and
checks exit code 42; all architectures still receive data-only resource checks.
DLL copies are mapped only as resource data. Test setup runs the Python asset
generator in a temporary directory; ICO, DIB, group data and `.res` files are
not checked in. The tests never invoke a compiler or build PE fixtures
automatically. Without `CEF_RESOURCE_FIXTURE_DIR`, tests requiring PE fixtures
skip with a build instruction; other portable tests still run. An explicitly
configured directory with missing fixtures fails the suite.

Installer E2E tests use their existing CEF build outputs instead of the local PE
fixtures. They also import `generate_assets.py` from this source directory to
generate branding inputs in their own temporary directories; they do not require
`CEF_RESOURCE_FIXTURE_DIR`.

At the start of each direct test run, tests snapshot the source and local
fixture files in memory and compare them afterward to detect accidental changes.
Local Git attributes disable newline conversion to preserve the exact embedded
data bytes.

## Build details

MSVC and SDK discovery live in [msvc_support.py](../../msvc_support.py).
`build_fixtures.py` records the fixture-specific compiler and linker arguments.
It compiles `fixture.c` for x86, x64 and ARM64 without the CRT and compiles
`fixture.rc` with and without `FIXTURE_DLL`. `generate_assets.py` produces
deterministic ICO/DIB and COFF `.res` inputs; PNG uses a fixed stored DEFLATE
stream, without compressor heuristics. The `.res` emitter expresses shared icon
IDs independently of the resource editor under test. PE serialization is
performed by Microsoft's linker. The linker uses `/Brepro` for reproducible
output. Fixed output basenames matter because the export directory includes the
basename.
