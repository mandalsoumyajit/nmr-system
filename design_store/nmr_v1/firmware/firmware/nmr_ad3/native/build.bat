@echo off
rem Build nmr_record.dll (WP4's native record helper) with MSVC x64 against the installed WaveForms SDK.
setlocal
set SDK=%ProgramFiles(x86)%\Digilent\WaveFormsSDK
set VCVARS=%ProgramFiles%\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\vcvars64.bat
if not exist "%VCVARS%" set VCVARS=%ProgramFiles(x86)%\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat
call "%VCVARS%" >nul || exit /b 1
cd /d "%~dp0"
cl /nologo /O2 /fp:precise /W3 /LD /D_USE_MATH_DEFINES /D_CRT_SECURE_NO_WARNINGS /I "%SDK%\inc" nmr_record.c /link /LIBPATH:"%SDK%\lib\x64" dwf.lib avrt.lib /OUT:nmr_record.dll || exit /b 1
del /q nmr_record.obj nmr_record.exp nmr_record.lib 2>nul
echo built %~dp0nmr_record.dll
