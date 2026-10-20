@echo off
rem Build ad3_record.exe with MSVC x64 against the installed WaveForms SDK.
setlocal
set SDK=%ProgramFiles(x86)%\Digilent\WaveFormsSDK
set VCVARS=%ProgramFiles%\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\vcvars64.bat
if not exist "%VCVARS%" set VCVARS=%ProgramFiles(x86)%\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat
call "%VCVARS%" >nul || exit /b 1
cd /d "%~dp0"
cl /nologo /O2 /W3 /D_USE_MATH_DEFINES /D_CRT_SECURE_NO_WARNINGS /I "%SDK%\inc" ad3_record.c /link /LIBPATH:"%SDK%\lib\x64" dwf.lib avrt.lib /OUT:ad3_record.exe || exit /b 1
del /q ad3_record.obj 2>nul
echo built %~dp0ad3_record.exe
