cmake_minimum_required(VERSION 3.24)

# Identify the runtime sources even in an exported tree without Git metadata.
file(GLOB_RECURSE sources RELATIVE "${SOURCE_DIR}" "${SOURCE_DIR}/include/*" "${SOURCE_DIR}/src/*")
list(FILTER sources INCLUDE REGEX "[.](c|cc|cpp|cu|cuh|h|hpp|inc|inl)$")
list(APPEND sources CMakeLists.txt scripts/write_build_identity.cmake)
list(SORT sources)
set(manifest "")
foreach(path IN LISTS sources)
  file(SHA256 "${SOURCE_DIR}/${path}" digest)
  string(APPEND manifest "${digest}  ${path}\n")
endforeach()
string(SHA256 source_digest "${manifest}")
set(identity "dmg-md ${VERSION} source_sha256=${source_digest}")
if(EXISTS "${SOURCE_DIR}/.git")
  execute_process(COMMAND git -C "${SOURCE_DIR}" rev-parse --verify HEAD
    OUTPUT_VARIABLE revision OUTPUT_STRIP_TRAILING_WHITESPACE
    RESULT_VARIABLE status ERROR_QUIET)
  if(status STREQUAL "0" AND revision MATCHES "^[0-9a-f]+$")
    string(APPEND identity " base_commit=${revision}")
  endif()
endif()
file(CONFIGURE OUTPUT "${OUTPUT_DIR}/build-identity.txt" CONTENT "@identity@\n" @ONLY)
file(CONFIGURE OUTPUT "${OUTPUT_DIR}/dmgmd_build_identity.hpp"
  CONTENT "#pragma once\n#define DMGMD_BUILD_IDENTITY \"@identity@\"\n" @ONLY)
