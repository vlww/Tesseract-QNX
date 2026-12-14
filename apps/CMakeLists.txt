cmake_minimum_required(VERSION 3.16)
project(tesseract_qnx_apps C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# Installed by scripts/build.sh into the staging prefix.
find_package(Tesseract CONFIG REQUIRED)
find_package(Leptonica CONFIG REQUIRED)
find_package(Threads REQUIRED)

# Static Leptonica needs its codecs on the link line.
set(PNG_LIBRARY "" CACHE FILEPATH "libpng (static)")
set(ZLIB_LIBRARY "" CACHE FILEPATH "zlib (static)")
set(CODEC_LIBS ${PNG_LIBRARY} ${ZLIB_LIBRARY})
if(NOT CMAKE_SYSTEM_NAME STREQUAL "QNX")
  list(APPEND CODEC_LIBS m)  # QNX has libm inside libc
endif()

add_library(ocrcommon STATIC
  common/ocr_engine.cpp
  common/rt.cpp
  common/http_server.cpp)
# The installed Tesseract/Leptonica configs export their include directories as
# variables rather than on the imported targets.
target_include_directories(ocrcommon PUBLIC common ${Tesseract_INCLUDE_DIRS} ${Leptonica_INCLUDE_DIRS})
target_link_libraries(ocrcommon PUBLIC Tesseract::libtesseract leptonica ${CODEC_LIBS} Threads::Threads)
if(CMAKE_SYSTEM_NAME STREQUAL "QNX")
  # BSD sockets live in libsocket on QNX (io-sock stack).
  target_link_libraries(ocrcommon PUBLIC socket)
endif()

add_executable(linecheck linecheck/linecheck.cpp)
target_link_libraries(linecheck PRIVATE ocrcommon)

add_executable(ocrbench ocrbench/ocrbench.cpp)
target_link_libraries(ocrbench PRIVATE ocrcommon)

install(TARGETS linecheck ocrbench RUNTIME DESTINATION bin)

# The resource manager uses the QNX resmgr/dispatch API, so it only exists on QNX.
if(CMAKE_SYSTEM_NAME STREQUAL "QNX")
  add_executable(ocrfs ocrfs/ocrfs.c)
  target_link_libraries(ocrfs PRIVATE ocrcommon)
  set_target_properties(ocrfs PROPERTIES LINKER_LANGUAGE CXX)
  install(TARGETS ocrfs RUNTIME DESTINATION bin)
endif()
