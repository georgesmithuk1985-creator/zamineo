#!/usr/bin/env bash
# Builds native/bin/ZamineoVCam.dll and native/bin/ZamineoCamera.exe. Usage: ./build.sh
# Needs LLVM_MINGW=/path/to/llvm-mingw. Optional: OUT=other/folder, SAN=address (test build only).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

: "${LLVM_MINGW:?llvm-mingw not set}"
CXX="$LLVM_MINGW/bin/x86_64-w64-mingw32-clang++"
RC="$LLVM_MINGW/bin/x86_64-w64-mingw32-windres"
OBJ=obj
if [ -n "${OUT:-}" ]; then OBJ="$OUT/obj"; else OUT=bin; fi
mkdir -p "$OUT" "$OBJ"

# ssse3: guaranteed on every Windows 11 PC (it needs SSE4.2)
FLAGS=(-std=c++17 -O2 -mssse3 -Wall -Wextra -Wno-missing-field-initializers -DUNICODE -D_UNICODE
       -D_WIN32_WINNT=0x0A00 -DNTDDI_VERSION=0x0A00000B -DNOMINMAX -fno-exceptions -fno-rtti
       -fno-threadsafe-statics)
CFG=-mguard=cf                       # Control Flow Guard, as in Windows' own binaries
LINK=(-static -s "$CFG" -Wl,--dynamicbase,--nxcompat,--high-entropy-va)
if [ -n "${SAN:-}" ]; then
  FLAGS+=("-fsanitize=$SAN" -g -O1 -DPRINTIVO_SAN)
  LINK=("-fsanitize=$SAN" -g)
else
  FLAGS+=("$CFG")
fi

"$RC" -DPV_FILETYPE=VFT_DLL -DPV_DESC='\"Zamineo Virtual Camera\"' -DPV_FILE='\"ZamineoVCam.dll\"' src/version.rc "$OBJ/dll.res.o"
"$RC" -DPV_FILETYPE=VFT_APP -DPV_DESC='\"Zamineo Camera\"' -DPV_FILE='\"ZamineoCamera.exe\"' src/version.rc "$OBJ/exe.res.o"

pids=()
for f in picture vcam helper selftest; do
  "$CXX" "${FLAGS[@]}" -c "src/$f.cpp" -o "$OBJ/$f.o" & pids+=($!)
done
for p in "${pids[@]}"; do wait "$p"; done

"$CXX" -shared "${LINK[@]}" -o "$OUT/ZamineoVCam.dll" "$OBJ/vcam.o" "$OBJ/picture.o" "$OBJ/dll.res.o" src/vcam.def \
  -lmfplat -lmfuuid -lole32 -ladvapi32
"$CXX" -municode -mconsole "${LINK[@]}" -o "$OUT/ZamineoCamera.exe" "$OBJ/helper.o" "$OBJ/selftest.o" "$OBJ/picture.o" "$OBJ/exe.res.o" \
  -lmfplat -lmfreadwrite -lmf -lmfuuid -lole32 -loleaut32 -ladvapi32 -luser32 -lshell32 -luuid
ls -l "$OUT/ZamineoVCam.dll" "$OUT/ZamineoCamera.exe"
