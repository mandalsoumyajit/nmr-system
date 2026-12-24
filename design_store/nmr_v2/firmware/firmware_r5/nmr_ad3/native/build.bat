@echo off
rem Build nmr_record.dll (WP4's native record helper) with MSVC x64 against the installed WaveForms SDK.
rem Needs Visual Studio or its Build Tools, any edition from 2017 on, with "Desktop development with C++".
setlocal
set SDK=%ProgramFiles(x86)%\Digilent\WaveFormsSDK
if not exist "%SDK%\inc\dwf.h" (echo WaveForms SDK not found in "%SDK%": install WaveForms with its SDK & exit /b 1)
set VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe
if not exist "%VSWHERE%" (echo Visual Studio not found: install it or its Build Tools, with "Desktop development with C++" & exit /b 1)
set VSDIR=
for /f "usebackq delims=" %%i in (`"%VSWHERE%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set VSDIR=%%i
if not defined VSDIR (echo Visual Studio has no C++ compiler: add "Desktop development with C++" in its installer & exit /b 1)
set PATH=%PATH%;%ProgramFiles(x86)%\Microsoft Visual Studio\Installer
call "%VSDIR%\VC\Auxiliary\Build\vcvars64.bat" >nul || exit /b 1
cd /d "%~dp0"
cl /nologo /O2 /fp:precise /W3 /LD /D_USE_MATH_DEFINES /D_CRT_SECURE_NO_WARNINGS /I "%SDK%\inc" nmr_record.c /link /LIBPATH:"%SDK%\lib\x64" dwf.lib avrt.lib /OUT:nmr_record.dll || exit /b 1
del /q nmr_record.obj nmr_record.exp nmr_record.lib 2>nul
echo built %~dp0nmr_record.dll
