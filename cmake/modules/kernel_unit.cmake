# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

# Shared setup for the kernel unit test applications. Include this file
# after find_package(Zephyr COMPONENTS unittest):
#
#   include(${ZEPHYR_SAFETY_MODULE_DIR}/cmake/modules/kernel_unit.cmake)
#
# A kernel unit test builds one kernel source file (for example
# kernel/sem.c) into the test binary. The test source includes the .c file,
# so that the tests can also call its static functions. The kernel itself
# does not start.
#
# The shadow headers in tests/kernel/unit/common/include come before every
# Zephyr include directory. They replace the kernel-internal headers and
# the arch layer with FFF fakes. kernel/include is not on the include path:
# a kernel source that includes a new internal header does not compile
# until the header has a shadow.

if(NOT DEFINED ZEPHYR_SAFETY_MODULE_DIR)
  message(FATAL_ERROR "kernel_unit: the safety module is not known to the build "
                      "(ZEPHYR_SAFETY_MODULE_DIR is not set)")
endif()

set(KERNEL_UNIT_COMMON_DIR ${ZEPHYR_SAFETY_MODULE_DIR}/tests/kernel/unit/common)

# unittest.cmake sets -m32 (or -m64 with M64_MODE) for every host except
# macOS. GCC on an aarch64 host knows neither option, so the build uses the
# native ABI there.
#
# The data model of the build:
# - CONFIG_KERNEL_UNIT_ILP32=y: -m32 for compile and link, on an x86 host
#   only. The build stops on another host.
# - CONFIG_KERNEL_UNIT_CBMC=y without ILP32: -m64 on an x86 host. The CBMC
#   check of the LP64 model needs a 64-bit build.
# - Else: the choice of unittest.cmake (-m32 on an x86 host).
if(CMAKE_HOST_SYSTEM_PROCESSOR MATCHES "^(aarch64|arm64)$")
  if(CONFIG_KERNEL_UNIT_ILP32)
    message(FATAL_ERROR "kernel_unit: CONFIG_KERNEL_UNIT_ILP32 needs an x86 host "
                        "(gcc -m32). Leave the scenarios with the tag ilp32 out "
                        "(twister --exclude-tag ilp32).")
  endif()
  set(CMAKE_C_FLAGS "")
  set(CMAKE_CXX_FLAGS "")
elseif(CONFIG_KERNEL_UNIT_ILP32)
  set(CMAKE_C_FLAGS "-m32")
  set(CMAKE_CXX_FLAGS "-m32")
elseif(CONFIG_KERNEL_UNIT_CBMC)
  set(CMAKE_C_FLAGS "-m64")
  set(CMAKE_CXX_FLAGS "-m64")
endif()

target_include_directories(testbinary BEFORE PRIVATE ${KERNEL_UNIT_COMMON_DIR}/include)

target_sources(testbinary PRIVATE ${KERNEL_UNIT_COMMON_DIR}/fakes/fff_globals.c)

# SHELL: keeps "-T <script>" together; CMake removes a repeated plain -T
# (unittest.cmake adds one for ztest_unittest.ld).
target_link_options(testbinary PRIVATE "SHELL:-T ${KERNEL_UNIT_COMMON_DIR}/kernel_unit.ld")

# Drift guard of the real copies in the shadow headers. A shadow header can
# keep a pure function of a kernel-internal header real, as a copy of its
# text between the markers KERNEL_UNIT_REAL_COPY_BEGIN and
# KERNEL_UNIT_REAL_COPY_END. common/check_real_copies.py examines that each
# copy is still the same as the text of the real header. If not, the
# configuration stops. A change of a shadow header or of a real header runs
# the check again.
file(GLOB KERNEL_UNIT_SHADOW_HEADERS ${KERNEL_UNIT_COMMON_DIR}/include/*.h)
file(GLOB KERNEL_UNIT_REAL_HEADERS ${ZEPHYR_BASE}/kernel/include/*.h)
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
  ${KERNEL_UNIT_SHADOW_HEADERS} ${KERNEL_UNIT_REAL_HEADERS}
  ${KERNEL_UNIT_COMMON_DIR}/check_real_copies.py)
execute_process(
  COMMAND ${PYTHON_EXECUTABLE} ${KERNEL_UNIT_COMMON_DIR}/check_real_copies.py
          ${ZEPHYR_BASE} ${KERNEL_UNIT_SHADOW_HEADERS}
  RESULT_VARIABLE kernel_unit_check_result
  OUTPUT_VARIABLE kernel_unit_check_output
  ERROR_VARIABLE kernel_unit_check_output
)
if(NOT kernel_unit_check_result EQUAL 0)
  message(FATAL_ERROR "kernel_unit: a real copy in a shadow header is not up to date:\n"
                      "${kernel_unit_check_output}")
endif()

# Guard against an undefined macro in #if. The preprocessor gives an
# undefined macro the value 0 without a diagnostic. Thus a removed macro
# (for example Z_MUTEX_PI_ENABLED) removes the tests in its #if blocks, and
# the run passes. With -Werror=undef, the build stops.
target_compile_options(testbinary PRIVATE -Wundef -Werror=undef)

# ztest.c (upstream) has "#if CONFIG_ZTEST_SHUFFLE", and the option is a
# bool. ztest.c is the only source with this warning, so only ztest.c is
# compiled without -Wundef. The source option comes after the target options
# on the command line.
set_source_files_properties(${ZEPHYR_BASE}/subsys/testsuite/ztest/src/ztest.c
  PROPERTIES COMPILE_OPTIONS -Wno-undef)

# zephyr/kernel.h has "#if (K_HEAP_MEM_POOL_SIZE > 0)". In a real build,
# kernel/CMakeLists.txt defines K_HEAP_MEM_POOL_SIZE on the command line.
# The unittest build does not read this file. The harness gives the same
# value as the real build with CONFIG_KERNEL_MEM_POOL, but without the
# requests of the CONFIG_HEAP_MEM_POOL_ADD_SIZE_* options. Without
# CONFIG_KERNEL_MEM_POOL, the value is 0 (the real build has no
# definition, and #if gives it the value 0).
if(CONFIG_KERNEL_MEM_POOL)
  target_compile_definitions(testbinary PRIVATE K_HEAP_MEM_POOL_SIZE=${CONFIG_HEAP_MEM_POOL_SIZE})
else()
  target_compile_definitions(testbinary PRIVATE K_HEAP_MEM_POOL_SIZE=0)
endif()

# Test inventory check. The binary compares its tests and their state (run
# or skip) with the expected set of the twister scenario,
# <application>/inventory/<scenario>.txt. Thus a change that removes a test
# without a diagnostic makes the run fail. See common/test_inventory.py and
# common/src/test_inventory.c.
#
# Twister gives the scenario name in TC_NAME. For a build without twister,
# give it with -DKERNEL_UNIT_SCENARIO=<scenario>. Without a scenario name,
# the check is off.
if(NOT DEFINED KERNEL_UNIT_SCENARIO AND DEFINED TC_NAME)
  # With --detailed-test-id, TC_NAME starts with the path of the application.
  string(REGEX REPLACE "^.*/" "" KERNEL_UNIT_SCENARIO "${TC_NAME}")
endif()
if(CONFIG_KERNEL_UNIT_CBMC)
  message(STATUS "kernel_unit: CBMC scenario, the test inventory check is off")
elseif(NOT "${KERNEL_UNIT_SCENARIO}" STREQUAL "")
  set(kernel_unit_inventory_dir ${CMAKE_CURRENT_SOURCE_DIR}/inventory)
  set(kernel_unit_inventory_file ${kernel_unit_inventory_dir}/${KERNEL_UNIT_SCENARIO}.txt)
  set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
    ${KERNEL_UNIT_COMMON_DIR}/test_inventory.py)
  if(EXISTS ${kernel_unit_inventory_dir})
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${kernel_unit_inventory_dir})
  else()
    message(WARNING "kernel_unit: the application has no expected test inventory "
                    "(${kernel_unit_inventory_dir}). The inventory check is off. "
                    "To make the expected sets, see \"Test inventory\" in README.rst.")
  endif()
  if(EXISTS ${kernel_unit_inventory_file})
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${kernel_unit_inventory_file})
  endif()
  execute_process(
    COMMAND ${PYTHON_EXECUTABLE} ${KERNEL_UNIT_COMMON_DIR}/test_inventory.py gen
            --app-dir ${CMAKE_CURRENT_SOURCE_DIR}
            --scenario ${KERNEL_UNIT_SCENARIO}
            --build-dir ${APPLICATION_BINARY_DIR}
    RESULT_VARIABLE kernel_unit_inventory_result
    OUTPUT_VARIABLE kernel_unit_inventory_output
    ERROR_VARIABLE kernel_unit_inventory_output
  )
  if(NOT kernel_unit_inventory_result EQUAL 0)
    message(FATAL_ERROR "kernel_unit: the expected test inventory is not correct:\n"
                        "${kernel_unit_inventory_output}")
  endif()
  target_sources(testbinary PRIVATE ${KERNEL_UNIT_COMMON_DIR}/src/test_inventory.c)
  set_source_files_properties(${KERNEL_UNIT_COMMON_DIR}/src/test_inventory.c
    PROPERTIES INCLUDE_DIRECTORIES ${APPLICATION_BINARY_DIR}/kernel_unit)
else()
  message(STATUS "kernel_unit: no scenario name (TC_NAME or KERNEL_UNIT_SCENARIO), "
                 "the test inventory check is off")
endif()

# Native gcov backend of the ztest per-test coverage rule (see
# common/Kconfig and common/src/gcov_native.c).
if(CONFIG_ZTEST_COVERAGE_PER_TEST)
  target_sources(testbinary PRIVATE ${KERNEL_UNIT_COMMON_DIR}/src/gcov_native.c)
endif()

# With CONFIG_COVERAGE, the target "coverage" runs the test binary and
# writes a gcovr report of the kernel sources (ZEPHYR_BASE/kernel) to
# <build>/coverage/index.html. The report leaves out ztest, the fakes and
# the test sources. gcovr deletes the .gcda files after the report, so each
# report shows one run.
if(CONFIG_COVERAGE)
  find_program(KERNEL_UNIT_GCOVR gcovr)
  if(KERNEL_UNIT_GCOVR)
    add_custom_target(coverage
      COMMAND $<TARGET_FILE:testbinary>
      COMMAND ${CMAKE_COMMAND} -E make_directory ${APPLICATION_BINARY_DIR}/coverage
      COMMAND ${KERNEL_UNIT_GCOVR}
              --root ${ZEPHYR_BASE}/kernel
              --delete
              --txt
              --html-details ${APPLICATION_BINARY_DIR}/coverage/index.html
              ${APPLICATION_BINARY_DIR}
      DEPENDS testbinary
      WORKING_DIRECTORY ${APPLICATION_BINARY_DIR}
      USES_TERMINAL
    )
  else()
    message(WARNING "kernel_unit: gcovr not found, no target 'coverage'")
  endif()
endif()

# kernel_unit_fakes(<group>...)
#
# Links the FFF fake definitions of each group (common/fakes/<group>.c).
# A group defines the fakes of one or more shadow headers. Do not link a
# group that fakes a function the unit under test defines. For each group,
# the sources get the definition KERNEL_UNIT_FAKE_GROUP_<group>, so that a
# shared header can refer to the fakes of a linked group only.
function(kernel_unit_fakes)
  foreach(group ${ARGN})
    set(src ${KERNEL_UNIT_COMMON_DIR}/fakes/${group}.c)
    if(NOT EXISTS ${src})
      message(FATAL_ERROR "kernel_unit_fakes: no fake group '${group}' (${src})")
    endif()
    target_sources(testbinary PRIVATE ${src})
    target_compile_definitions(testbinary PRIVATE KERNEL_UNIT_FAKE_GROUP_${group}=1)
  endforeach()
endfunction()

# kernel_unit_real_headers(<name>...)
#
# Makes the kernel-internal headers kernel/include/<name>.h real for this
# application. Each other kernel-internal header stays a shadow header (or
# stops the build, if it has no shadow). Thus the application states its
# unit boundary here. Example:
#
#   kernel_unit_real_headers(ksched kthread wait_q)
#
# For each name, the function writes a forwarding header
# <build>/kernel_unit/real_include/<name>.h with one #include of the real
# header. The directory comes before common/include. A forwarding header and
# not a copy: the compiler, its messages and gcov see the real path. The real
# headers use only #include <...> (kernel_offsets.h is the exception), so the
# directory of a real header adds no other real header. For each name, the
# sources get the definition KERNEL_UNIT_REAL_HEADER_<name>.
function(kernel_unit_real_headers)
  set(dir ${APPLICATION_BINARY_DIR}/kernel_unit/real_include)
  file(MAKE_DIRECTORY ${dir})
  # Remove the forwarding headers of names that are not in the list now.
  file(GLOB old_headers ${dir}/*.h)
  foreach(old ${old_headers})
    get_filename_component(old_name ${old} NAME_WE)
    if(NOT old_name IN_LIST ARGN)
      file(REMOVE ${old})
    endif()
  endforeach()
  foreach(name ${ARGN})
    set(src ${ZEPHYR_BASE}/kernel/include/${name}.h)
    if(NOT EXISTS ${src})
      message(FATAL_ERROR "kernel_unit_real_headers: no kernel header '${name}' (${src})")
    endif()
    set(text "/* Generated by kernel_unit_real_headers(): the real header. */\n#include \"${src}\"\n")
    set(dst ${dir}/${name}.h)
    set(old_text "")
    if(EXISTS ${dst})
      file(READ ${dst} old_text)
    endif()
    if(NOT "${old_text}" STREQUAL "${text}")
      file(WRITE ${dst} "${text}")
    endif()
    target_compile_definitions(testbinary PRIVATE KERNEL_UNIT_REAL_HEADER_${name}=1)
  endforeach()
  target_include_directories(testbinary BEFORE PRIVATE ${dir})
endfunction()

# kernel_unit_fakes_ifdef(<feature> <group>...)
#
# Like kernel_unit_fakes(), but only if <feature> is true, for example a
# Kconfig option:
#
#   kernel_unit_fakes_ifdef(CONFIG_OBJ_CORE obj_core)
function(kernel_unit_fakes_ifdef feature)
  if(${${feature}})
    kernel_unit_fakes(${ARGN})
  endif()
endfunction()

# kernel_unit_cbmc(HARNESS <file> FUNCTIONS <fn>... SOURCE_VAR <var>
#                  SOURCE_MACRO <macro> RTC_MACRO <macro> REACH_MACRO <macro>
#                  REFERENCE <source> [MUTANT_DIR <dir>])
#
# The CBMC check of the unit, as a part of the default build. Call it after
# the sources of testbinary, and only if CONFIG_KERNEL_UNIT_CBMC is set.
#
# Flags. The harness compiles as an OBJECT library with the usage
# requirements of testbinary (the include directories, definitions and
# options of the target, copied with generator expressions) and of
# test_interface (linked, as for testbinary). The compiler is goto-cc: the
# property C_COMPILER_LAUNCHER of the library runs common/cbmc_goto_cc.sh,
# which drops the compiler name and runs goto-cc with the same arguments.
# Thus CMake makes the whole command line, as for a source of testbinary.
# The libraries add only the definitions of the harness (<SOURCE_MACRO>,
# <RTC_MACRO>, <REACH_MACRO>). common/check_cbmc_flags.py compares the
# arguments that goto-cc got with the compile command of REFERENCE in
# compile_commands.json, and fails the build if they differ.
#
# Variants. A build has one harness object for each run of the unit source,
# <RTC_MACRO> 0 or 1 and <REACH_MACRO> unset or set (the unit source is
# the cache variable <SOURCE_VAR>). Each FUNCTION gets one CBMC run on each
# object (the entry harness_<fn>). MUTANT_DIR is a folder
# <MUTANT_DIR>/<fn>/<name>.c of changed copies of the unit source. Each
# copy is one more set: its <RTC_MACRO> 0 and 1, without <REACH_MACRO>, and
# the function <fn> only. The variable KERNEL_UNIT_CBMC_MUTANT_DIR (cache)
# overrides MUTANT_DIR.
#
# Result. For each run: <build>/cbmc/<set>/<fn>-<rtc|nortc>[-reach]/ with
# cbmc.txt (the plain log), cbmc.json (--json-ui) and cbmc.rc (the exit
# status of CBMC). The verdict is not made here: the CBMC exit status 10
# (a property fails) is a result. Another status stops the build.
function(kernel_unit_cbmc)
  cmake_parse_arguments(A "" "HARNESS;SOURCE_VAR;SOURCE_MACRO;RTC_MACRO;REACH_MACRO;REFERENCE;MUTANT_DIR"
                        "FUNCTIONS" ${ARGN})
  foreach(req HARNESS SOURCE_VAR SOURCE_MACRO RTC_MACRO REACH_MACRO REFERENCE FUNCTIONS)
    if(NOT A_${req})
      message(FATAL_ERROR "kernel_unit_cbmc: ${req} is missing")
    endif()
  endforeach()
  foreach(tool goto-cc goto-instrument cbmc)
    find_program(KERNEL_UNIT_${tool} ${tool})
    if(NOT KERNEL_UNIT_${tool})
      message(FATAL_ERROR "kernel_unit_cbmc: ${tool} is not installed (CBMC package)")
    endif()
  endforeach()

  # The unit source is an input of the build (a mutant, or another tree).
  set(${A_SOURCE_VAR} ${ZEPHYR_BASE}/kernel/sem.c CACHE FILEPATH
      "The unit source that the CBMC harness includes")
  if(KERNEL_UNIT_CBMC_MUTANT_DIR)
    set(A_MUTANT_DIR ${KERNEL_UNIT_CBMC_MUTANT_DIR})
  endif()

  # compile_commands.json for the flag check
  set(CMAKE_EXPORT_COMPILE_COMMANDS ON)
  set(CMAKE_EXPORT_COMPILE_COMMANDS ON PARENT_SCOPE)
  set_target_properties(testbinary PROPERTIES EXPORT_COMPILE_COMMANDS ON)

  # The options of run.sh, unchanged.
  set(cbmc_options
    --bounds-check --pointer-check --signed-overflow-check --unsigned-overflow-check
    --div-by-zero-check --pointer-primitive-check --unwind 20 --unwinding-assertions)

  # Sets, as "name|source|functions|reach flags" (a comma separates a list).
  string(REPLACE ";" "," functions_text "${A_FUNCTIONS}")
  set(sets "original|${${A_SOURCE_VAR}}|${functions_text}|0,1")
  if(A_MUTANT_DIR)
    foreach(fn ${A_FUNCTIONS})
      file(GLOB found ${A_MUTANT_DIR}/${fn}/*.c)
      list(SORT found)
      foreach(src ${found})
        get_filename_component(name ${src} NAME_WE)
        list(APPEND sets "${name}|${src}|${fn}|0")
      endforeach()
    endforeach()
  endif()

  # One CBMC at a time in a build (Ninja only).
  set_property(GLOBAL APPEND PROPERTY JOB_POOLS kunit_cbmc=1)

  set(all_results)
  set(all_objects)
  foreach(entry ${sets})
    string(REPLACE "|" ";" f "${entry}")
    list(GET f 0 set_name)
    list(GET f 1 set_src)
    list(GET f 2 set_fns)
    list(GET f 3 set_reach)
    string(REPLACE "," ";" set_fns "${set_fns}")
    string(REPLACE "," ";" set_reach "${set_reach}")
    foreach(reach ${set_reach})
      foreach(rtc 0 1)
        set(tag ${set_name}_rtc${rtc}_reach${reach})
        set(lib kunit_cbmc_${tag})
        add_library(${lib} OBJECT ${A_HARNESS})
        target_link_libraries(${lib} PRIVATE test_interface)
        target_include_directories(${lib} PRIVATE $<TARGET_PROPERTY:testbinary,INCLUDE_DIRECTORIES>)
        target_compile_definitions(${lib} PRIVATE $<TARGET_PROPERTY:testbinary,COMPILE_DEFINITIONS>)
        target_compile_options(${lib} PRIVATE $<TARGET_PROPERTY:testbinary,COMPILE_OPTIONS>)
        target_compile_definitions(${lib} PRIVATE
          "${A_SOURCE_MACRO}=\"${set_src}\"" ${A_RTC_MACRO}=${rtc})
        if(reach)
          target_compile_definitions(${lib} PRIVATE ${A_REACH_MACRO})
        endif()
        set(argv_log ${CMAKE_CURRENT_BINARY_DIR}/cbmc/${tag}.args)
        set_target_properties(${lib} PROPERTIES
          C_COMPILER_LAUNCHER "${KERNEL_UNIT_COMMON_DIR}/cbmc_goto_cc.sh;${KERNEL_UNIT_goto-cc};${argv_log}")
        # The object of the library is the goto binary of the harness.
        set(goto_bin $<TARGET_OBJECTS:${lib}>)
        list(APPEND all_objects ${lib})
        set(rtc_name nortc)
        if(rtc)
          set(rtc_name rtc)
        endif()
        foreach(fn ${set_fns})
          set(run ${fn}-${rtc_name})
          if(reach)
            set(run ${run}-reach)
          endif()
          set(out ${CMAKE_CURRENT_BINARY_DIR}/cbmc/${set_name}/${run})
          add_custom_command(OUTPUT ${out}/cbmc.rc
            COMMAND ${CMAKE_COMMAND}
              -DGOTO_BINARY=${goto_bin} -DENTRY=harness_${fn} -DOUT_DIR=${out}
              -DGOTO_INSTRUMENT=${KERNEL_UNIT_goto-instrument} -DCBMC=${KERNEL_UNIT_cbmc}
              "-DCBMC_OPTIONS=${cbmc_options}"
              -P ${ZEPHYR_SAFETY_MODULE_DIR}/cmake/util/kernel_unit_cbmc_run.cmake
            DEPENDS ${lib} ${goto_bin} ${ZEPHYR_SAFETY_MODULE_DIR}/cmake/util/kernel_unit_cbmc_run.cmake
            COMMENT "kernel_unit_cbmc: ${set_name} ${run}"
            JOB_POOL kunit_cbmc
            VERBATIM)
          list(APPEND all_results ${out}/cbmc.rc)
        endforeach()
      endforeach()
    endforeach()
  endforeach()

  # The check that the harness got the flags of testbinary.
  add_custom_command(OUTPUT ${CMAKE_CURRENT_BINARY_DIR}/cbmc/flags.ok
    COMMAND ${PYTHON_EXECUTABLE} ${KERNEL_UNIT_COMMON_DIR}/check_cbmc_flags.py
            --compile-commands ${CMAKE_BINARY_DIR}/compile_commands.json
            --reference ${CMAKE_CURRENT_SOURCE_DIR}/${A_REFERENCE}
            --args-dir ${CMAKE_CURRENT_BINARY_DIR}/cbmc
            --ok ${CMAKE_CURRENT_BINARY_DIR}/cbmc/flags.ok
            --harness-macros ${A_SOURCE_MACRO} ${A_RTC_MACRO} ${A_REACH_MACRO}
    DEPENDS ${all_objects} ${KERNEL_UNIT_COMMON_DIR}/check_cbmc_flags.py
    COMMENT "kernel_unit_cbmc: check the flags of the harness"
    VERBATIM)
  add_custom_target(kernel_unit_cbmc ALL
    DEPENDS ${all_results} ${CMAKE_CURRENT_BINARY_DIR}/cbmc/flags.ok)
endfunction()

# kernel_unit_trace_kconfig(<TLA+ object>)
#
# For a trace scenario (CONFIG_KERNEL_UNIT_TRACE): writes
# <build>/trace_kconfig.json beside the traces. It holds the values in the
# .config of the build of the Kconfig symbols that the @kconfig tags of the
# object and its library modules name (scripts/tla/kconfig_snapshot.py).
# scripts/tla/check_traces.py record keeps the file with the traces, and
# check takes the model constants of the trace configuration from it
# (spec/tla/verification/mc/kconfig.yaml).
function(kernel_unit_trace_kconfig object)
  set(tool ${ZEPHYR_SAFETY_MODULE_DIR}/scripts/tla/kconfig_snapshot.py)
  file(GLOB tla_files ${ZEPHYR_SAFETY_MODULE_DIR}/spec/tla/lib/*.tla
                      ${ZEPHYR_SAFETY_MODULE_DIR}/spec/tla/arch/arm/*.tla
                      ${ZEPHYR_SAFETY_MODULE_DIR}/spec/tla/kernel/*.tla)
  set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
    ${tool} ${ZEPHYR_SAFETY_MODULE_DIR}/doc/_extensions/tla_extract.py ${tla_files})
  execute_process(
    COMMAND ${PYTHON_EXECUTABLE} ${tool} --object ${object} --dotconfig ${DOTCONFIG}
            --out ${APPLICATION_BINARY_DIR}/trace_kconfig.json
    RESULT_VARIABLE result
    OUTPUT_VARIABLE output
    ERROR_VARIABLE output)
  if(NOT result EQUAL 0)
    message(FATAL_ERROR "kernel_unit_trace_kconfig: ${output}")
  endif()
endfunction()
