# Injected into Tesseract's CMake project by scripts/build.sh
# (CMAKE_PROJECT_INCLUDE), so we don't have to override CMAKE_CXX_FLAGS and
# lose the toolchain's flags.
#
# Tesseract creates Leptonica bitmap fonts for its debug images whenever a
# TessBaseAPI is constructed. Leptonica stores those fonts TIFF-encoded, and
# this port builds Leptonica without libtiff (only PNG is needed on the
# target), so every start printed "Error in pixReadMemTiff ... bmfCreate".
# The fonts are only used to annotate debug images, which we never write.
add_compile_definitions(TESSERACT_DISABLE_DEBUG_FONTS)
