@echo off
rem Configure and build every plugin. Run from any shell; sets up MSVC x64 itself.
setlocal
for /f "usebackq delims=" %%i in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSDIR=%%i"
call "%VSDIR%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
if not defined VCPKG_ROOT for /f "delims=" %%i in ('where vcpkg') do set "VCPKG_ROOT=%%~dpi..\apps\vcpkg\current"
cd /d "%~dp0"
cmake --preset release || exit /b 1
cmake --build --preset release %* || exit /b 1
cmake --install build --prefix dist || exit /b 1
