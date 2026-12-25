// Small helpers of ZamineoCamera.exe.
#pragma once
#include <windows.h>
#include <stdint.h>
#include <string>

std::string Utf8(const wchar_t* s);
std::string JsonString(const std::string& utf8);   // with quotes, escaped
std::string HrText(HRESULT hr);                    // "0x8007...."
void PrintLine(const std::string& json);           // one line to stdout, atomic and unbuffered
void PrintError(const char* stage, HRESULT hr, const char* message, HANDLE to = nullptr);

int CmdVcam(int argc, wchar_t** argv);
int CmdSelfTest(int argc, wchar_t** argv);
