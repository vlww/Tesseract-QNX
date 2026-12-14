# CMake toolchain file for QNX SDP 8.0 (QNX OS 8.0).
#
# Usage:
#   source ~/qnx800/qnxsdp-env.sh
#   cmake -DCMAKE_TOOLCHAIN_FILE=cmake/qnx-toolchain.cmake -DQNX_ARCH=x86_64 ...
#
# QNX_ARCH is the QNX CPU variant directory name: x86_64 or aarch64le.
# It follows the conventions of the QNX ports (github.com/qnx-ports/build-files):
# compile with qcc/q++, select the GCC variant with -V, and search for target
# headers and libraries only in the SDP target tree and our staging prefix.

if("$ENV{QNX_HOST}" STREQUAL "" OR "$ENV{QNX_TARGET}" STREQUAL "")
  message(FATAL_ERROR
    "QNX_HOST/QNX_TARGET are not set. Run 'source <sdp>/qnxsdp-env.sh' first.")
endif()

if(NOT QNX_ARCH)
  set(QNX_ARCH "$ENV{QNX_ARCH}")
endif()
if(NOT QNX_ARCH)
  set(QNX_ARCH x86_64)
endif()
set(QNX_ARCH "${QNX_ARCH}" CACHE STRING "QNX CPU variant: x86_64 or aarch64le")
# CMake re-reads this file for its compiler checks (try_compile) in a fresh
# project; without this they would not see QNX_ARCH and silently use x86_64.
list(APPEND CMAKE_TRY_COMPILE_PLATFORM_VARIABLES QNX_ARCH QNX_CPU_FLAGS)

if(QNX_ARCH STREQUAL "x86_64")
  set(_qnx_gcc_variant gcc_ntox86_64)
  set(_qnx_tool_prefix ntox86_64)
elseif(QNX_ARCH STREQUAL "aarch64le")
  set(_qnx_gcc_variant gcc_ntoaarch64le)
  set(_qnx_tool_prefix ntoaarch64)
else()
  message(FATAL_ERROR "Unsupported QNX_ARCH '${QNX_ARCH}' (use x86_64 or aarch64le)")
endif()

file(TO_CMAKE_PATH "$ENV{QNX_HOST}" QNX_HOST)
file(TO_CMAKE_PATH "$ENV{QNX_TARGET}" QNX_TARGET)
if(CMAKE_HOST_WIN32)
  set(_exe ".exe")
endif()

set(QNX TRUE)
set(CMAKE_SYSTEM_NAME QNX)
set(CMAKE_SYSTEM_VERSION 8.0.0)
# Tesseract's CMakeLists picks its SIMD kernels from CMAKE_SYSTEM_PROCESSOR
# ("x86_64" -> SSE/AVX/FMA, "aarch64*" -> NEON), so keep the QNX names.
set(CMAKE_SYSTEM_PROCESSOR ${QNX_ARCH})

set(CMAKE_C_COMPILER   "${QNX_HOST}/usr/bin/qcc${_exe}")
set(CMAKE_CXX_COMPILER "${QNX_HOST}/usr/bin/q++${_exe}")
# CMake passes CMAKE_<LANG>_COMPILER_TARGET to qcc/q++ as -V<variant>
# (documented for QNX qcc), including during compiler detection.
set(CMAKE_C_COMPILER_TARGET   ${_qnx_gcc_variant})
set(CMAKE_CXX_COMPILER_TARGET ${_qnx_gcc_variant})
set(CMAKE_AR     "${QNX_HOST}/usr/bin/${_qnx_tool_prefix}-ar${_exe}"     CACHE FILEPATH "archiver")
set(CMAKE_RANLIB "${QNX_HOST}/usr/bin/${_qnx_tool_prefix}-ranlib${_exe}" CACHE FILEPATH "ranlib")
set(CMAKE_STRIP  "${QNX_HOST}/usr/bin/${_qnx_tool_prefix}-strip${_exe}"  CACHE FILEPATH "strip")

# _QNX_SOURCE exposes the full QNX/POSIX API set in the SDP headers, as the
# QNX ports do for every library. The -V variant is repeated in the flags
# because some projects run the compiler themselves with only the flags (libpng
# generates pnglibconf.h that way); without it qcc falls back to its default
# variant, x86_64.
set(CMAKE_C_FLAGS_INIT   "-V${_qnx_gcc_variant} -D_QNX_SOURCE")
set(CMAKE_CXX_FLAGS_INIT "-V${_qnx_gcc_variant} -D_QNX_SOURCE")

# Optional: tune for a specific CPU, e.g. on a Raspberry Pi 5 (Cortex-A76)
#   -DQNX_CPU_FLAGS="-mcpu=cortex-a76"
# which also lets Tesseract use the NEON dot-product kernel (see docs/PORTING.md).
if(QNX_CPU_FLAGS)
  string(APPEND CMAKE_C_FLAGS_INIT   " ${QNX_CPU_FLAGS}")
  string(APPEND CMAKE_CXX_FLAGS_INIT " ${QNX_CPU_FLAGS}")
endif()

# Search the SDP target tree (headers are shared, libraries are per CPU) plus
# anything the caller adds (our staging prefix, via CMAKE_PREFIX_PATH).
list(APPEND CMAKE_FIND_ROOT_PATH "${QNX_TARGET}" "${QNX_TARGET}/${QNX_ARCH}")
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY BOTH)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE BOTH)
set(CMAKE_FIND_ROOT_PATH_MODE_PACKAGE BOTH)

# Binaries are copied to the target by hand; no build-tree RPATHs.
set(CMAKE_SKIP_RPATH TRUE CACHE BOOL "")
