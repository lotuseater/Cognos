cmake_minimum_required(VERSION 3.20)
project(Cognos LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 23)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

if(MSVC)
    add_compile_options(/FS /EHsc /utf-8)
endif()

include(CTest)
option(COGNOS_TESTS_ONLY "Build focused regression tests without SWI-Prolog, ProbLog, SQLite or model files" OFF)

if(BUILD_TESTING)
    add_executable(cognos_command_catalog_test tests/command_catalog_test.cpp
        src/common/command_catalog.cpp src/common/text_utils.cpp src/common/storage_paths.cpp)
    target_include_directories(cognos_command_catalog_test PRIVATE src)
    add_test(NAME cognos_command_catalog_test COMMAND cognos_command_catalog_test)
    set_tests_properties(cognos_command_catalog_test PROPERTIES
        WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}")

    add_executable(cognos_evidence_fusion_test
        tests/evidence_fusion_test.cpp src/orchestration/evidence_fusion.cpp)
    target_include_directories(cognos_evidence_fusion_test PRIVATE src)
    add_test(NAME cognos_evidence_fusion_test COMMAND cognos_evidence_fusion_test)

    add_executable(cognos_local_model_output_test
        tests/local_model_output_test.cpp src/runtime/local_model_output.cpp)
    target_include_directories(cognos_local_model_output_test PRIVATE src)
    add_test(NAME cognos_local_model_output_test COMMAND cognos_local_model_output_test)

    add_executable(cognos_json_utils_test tests/json_utils_test.cpp)
    target_include_directories(cognos_json_utils_test PRIVATE src)
    add_test(NAME cognos_json_utils_test COMMAND cognos_json_utils_test)

    find_package(Python3 QUIET COMPONENTS Interpreter)
    if(Python3_Interpreter_FOUND)
        add_test(NAME cognos_setup_local_llm_test
            COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_setup_local_llm.py")
    else()
        message(STATUS "Python3 is unavailable; skipping offline model-setup regression tests")
    endif()
endif()

if(COGNOS_TESTS_ONLY)
    if(NOT BUILD_TESTING)
        message(FATAL_ERROR "COGNOS_TESTS_ONLY requires BUILD_TESTING=ON")
    endif()
    return()
endif()

find_program(SWIPL_CLI_EXECUTABLE NAMES swipl.exe swipl REQUIRED)
if(NOT SWIPL_CLI_EXECUTABLE)
    message(FATAL_ERROR "Real SWI-Prolog embedding is required, but swipl was not found on PATH.")
endif()

execute_process(
    COMMAND "${SWIPL_CLI_EXECUTABLE}" --home
    RESULT_VARIABLE SWIPL_HOME_STATUS
    OUTPUT_VARIABLE SWIPL_HOME
    OUTPUT_STRIP_TRAILING_WHITESPACE
    ERROR_VARIABLE SWIPL_HOME_ERROR
)
if(NOT SWIPL_HOME_STATUS EQUAL 0 OR SWIPL_HOME STREQUAL "")
    message(FATAL_ERROR "SWI-Prolog was found, but 'swipl --home' failed: ${SWIPL_HOME_ERROR}")
endif()

set(SWIPL_CMAKE_CANDIDATES
    "${SWIPL_HOME}/lib/cmake/swipl/SWIPLConfig.cmake"
    "${SWIPL_HOME}/../lib/cmake/swipl/SWIPLConfig.cmake"
    "${SWIPL_HOME}/lib/cmake/swipl/swiplConfig.cmake"
    "${SWIPL_HOME}/../lib/cmake/swipl/swiplConfig.cmake"
    "${SWIPL_HOME}/cmake/swipl.cmake"
    "${SWIPL_HOME}/lib/cmake/swipl/swipl.cmake"
    "${SWIPL_HOME}/../lib/cmake/swipl/swipl.cmake"
)

unset(SWIPL_CMAKE_FILE)
foreach(candidate IN LISTS SWIPL_CMAKE_CANDIDATES)
    if(EXISTS "${candidate}")
        set(SWIPL_CMAKE_FILE "${candidate}")
        break()
    endif()
endforeach()

if(NOT SWIPL_CMAKE_FILE)
    message(FATAL_ERROR "SWI-Prolog was found, but its CMake integration file was not found. Checked: ${SWIPL_CMAKE_CANDIDATES}")
endif()

if(SWIPL_CMAKE_FILE MATCHES "[Ss][Ww][Ii][Pp][Ll]Config\\.cmake$")
    get_filename_component(SWIPL_CMAKE_DIR "${SWIPL_CMAKE_FILE}" DIRECTORY)
    find_package(SWIPL CONFIG REQUIRED PATHS "${SWIPL_CMAKE_DIR}" NO_DEFAULT_PATH)
else()
    include("${SWIPL_CMAKE_FILE}")
endif()

find_package(Python3 REQUIRED COMPONENTS Interpreter)
find_package(SQLite3 REQUIRED)
execute_process(
    COMMAND "${Python3_EXECUTABLE}" -c "import problog; print(getattr(problog, '__version__', 'unknown'))"
    RESULT_VARIABLE PROBLOG_STATUS
    OUTPUT_VARIABLE PROBLOG_VERSION
    OUTPUT_STRIP_TRAILING_WHITESPACE
    ERROR_VARIABLE PROBLOG_ERROR
)
if(NOT PROBLOG_STATUS EQUAL 0)
    message(FATAL_ERROR "ProbLog is required, but importing it with ${Python3_EXECUTABLE} failed. Configure with -DPython3_EXECUTABLE=<venv python> if needed. Import error: ${PROBLOG_ERROR}")
endif()

get_filename_component(SWIPL_BIN_DIR "${SWIPL_CLI_EXECUTABLE}" DIRECTORY)
get_filename_component(SQLITE3_LIBRARY_DIR "${SQLite3_LIBRARY}" DIRECTORY)
get_filename_component(SQLITE3_PACKAGE_DIR "${SQLite3_INCLUDE_DIR}" DIRECTORY)
set(SQLITE3_RUNTIME_DLL "")
if(WIN32)
    set(SQLITE3_RUNTIME_CANDIDATES
        "${SQLite3_PACKAGE_DIR}/bin/sqlite3.dll"
        "${SQLite3_PACKAGE_DIR}/debug/bin/sqlite3.dll"
        "${SQLite3_LIBRARY_DIR}/../bin/sqlite3.dll"
        "${SQLite3_LIBRARY_DIR}/../debug/bin/sqlite3.dll"
    )
    foreach(candidate IN LISTS SQLITE3_RUNTIME_CANDIDATES)
        if(EXISTS "${candidate}")
            set(SQLITE3_RUNTIME_DLL "${candidate}")
            break()
        endif()
    endforeach()
endif()
set(SWIPL_RUNTIME_ARTIFACTS)
if(WIN32)
    set(SWIPL_RUNTIME_ARTIFACTS
        "${SWIPL_BIN_DIR}/libswipl.dll"
        "${SWIPL_BIN_DIR}/libgcc_s_seh-1.dll"
        "${SWIPL_BIN_DIR}/libwinpthread-1.dll"
        "${SWIPL_BIN_DIR}/libgmp-10.dll"
        "${SWIPL_BIN_DIR}/zlib1.dll"
    )

    foreach(artifact IN LISTS SWIPL_RUNTIME_ARTIFACTS)
        if(NOT EXISTS "${artifact}")
            message(FATAL_ERROR "Required SWI-Prolog runtime artifact was not found: ${artifact}")
        endif()
    endforeach()
endif()

file(MAKE_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/generated")
set(COGNOS_SWIPL_HOME_FILE "${CMAKE_CURRENT_BINARY_DIR}/generated/swipl.home")
file(WRITE "${COGNOS_SWIPL_HOME_FILE}" "${SWIPL_HOME}\n")

file(TO_CMAKE_PATH "${Python3_EXECUTABLE}" COGNOS_PYTHON_EXECUTABLE)
file(TO_CMAKE_PATH "${CMAKE_CURRENT_SOURCE_DIR}/tools/problog_bridge.py" COGNOS_PROBLOG_HELPER)
configure_file(src/common/build_config.h.in ${CMAKE_CURRENT_BINARY_DIR}/generated/build_config.h @ONLY)

function(cognos_prepare_runtime target)
    if(WIN32)
        add_custom_command(
            TARGET ${target}
            POST_BUILD
            COMMAND ${CMAKE_COMMAND} -E copy_if_different
                    $<TARGET_RUNTIME_DLLS:${target}>
                    $<TARGET_FILE_DIR:${target}>
            COMMAND_EXPAND_LISTS
            VERBATIM
        )

        if(NOT SQLITE3_RUNTIME_DLL STREQUAL "")
            add_custom_command(
                TARGET ${target}
                POST_BUILD
                COMMAND ${CMAKE_COMMAND} -E copy_if_different
                        "${SQLITE3_RUNTIME_DLL}"
                        "$<TARGET_FILE_DIR:${target}>"
                VERBATIM
            )
        endif()

        foreach(artifact IN LISTS SWIPL_RUNTIME_ARTIFACTS)
            add_custom_command(
                TARGET ${target}
                POST_BUILD
                COMMAND ${CMAKE_COMMAND} -E copy_if_different
                        "${artifact}"
                        "$<TARGET_FILE_DIR:${target}>"
                VERBATIM
            )
        endforeach()

        add_custom_command(
            TARGET ${target}
            POST_BUILD
            COMMAND ${CMAKE_COMMAND} -E copy_if_different
                    "${COGNOS_SWIPL_HOME_FILE}"
                    "$<TARGET_FILE_DIR:${target}>/swipl.home"
            VERBATIM
        )

        set(_cognos_debugger_path "PATH=${SWIPL_BIN_DIR}")
        if(NOT SQLITE3_PACKAGE_DIR STREQUAL "")
            set(_cognos_debugger_path "${_cognos_debugger_path};${SQLITE3_PACKAGE_DIR}/bin")
        endif()
        set(_cognos_debugger_path "${_cognos_debugger_path};%PATH%")
        set_property(TARGET ${target} APPEND PROPERTY VS_DEBUGGER_ENVIRONMENT "${_cognos_debugger_path}")
    endif()
endfunction()

add_library(cognos_core
    src/common/command_catalog.cpp
    src/common/source_identity.cpp
    src/common/storage_paths.cpp
    src/common/text_utils.cpp
    src/corpus/corpus_store.cpp
    src/core/probability.cpp
    src/logic/problog_bridge.cpp
    src/logic/solver_bridge.cpp
    src/memory/knowledge_base.cpp
    src/orchestration/consciousness.cpp
    src/orchestration/evidence_fusion.cpp
    src/orchestration/team_orchestrator.cpp
    src/runtime/local_model_output.cpp
    src/runtime/local_model_runtime.cpp
    src/training/adapter_manager.cpp
    src/training/corpus_audit.cpp
    src/training/corpus_ingestor.cpp
    src/training/eval_runner.cpp
    src/training/memory_consolidator.cpp
    src/training/reliable_knowledge.cpp
    src/training/self_knowledge.cpp
    src/training/trainer.cpp
    src/vision/perception_replay.cpp
    src/vision/scene_bridge.cpp
    src/vision/vision_backend.cpp
    src/vision/visual_processor.cpp
)

target_include_directories(cognos_core PUBLIC src ${CMAKE_CURRENT_BINARY_DIR}/generated)
target_link_libraries(cognos_core PUBLIC swipl::libswipl SQLite3::SQLite3)

add_executable(cognos src/main.cpp)
target_link_libraries(cognos PRIVATE cognos_core)
cognos_prepare_runtime(cognos)

add_executable(cognos_orchestration_demo tests/main.cpp)
target_link_libraries(cognos_orchestration_demo PRIVATE cognos_core)
cognos_prepare_runtime(cognos_orchestration_demo)

# Optional real-model experiment driver. It is not a CTest case and never
# downloads weights or starts inference during an ordinary build/test run.
add_executable(cognos_coding_benchmark tools/coding_benchmark.cpp)
target_link_libraries(cognos_coding_benchmark PRIVATE cognos_core)
cognos_prepare_runtime(cognos_coding_benchmark)

add_executable(cognos_training_demo tests/train.cpp)
target_link_libraries(cognos_training_demo PRIVATE cognos_core)
cognos_prepare_runtime(cognos_training_demo)

add_executable(cognos_roadmap_smoke tests/roadmap_smoke.cpp)
target_link_libraries(cognos_roadmap_smoke PRIVATE cognos_core)
cognos_prepare_runtime(cognos_roadmap_smoke)

if(BUILD_TESTING)
    add_test(NAME cognos_roadmap_smoke COMMAND cognos_roadmap_smoke)
    if(UNIX)
        add_test(NAME cognos_runtime_prompt_transport
            COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/test_runtime_prompt_transport.py"
                --binary "$<TARGET_FILE:cognos_coding_benchmark>")
    endif()
endif()
if(WIN32 AND BUILD_TESTING)
    set(_cognos_test_env "PATH=path_list_prepend:${SWIPL_BIN_DIR}")
    if(NOT SQLITE3_PACKAGE_DIR STREQUAL "")
        set(_cognos_test_env "${_cognos_test_env};PATH=path_list_prepend:${SQLITE3_PACKAGE_DIR}/bin")
    endif()
    set_tests_properties(cognos_roadmap_smoke PROPERTIES
        ENVIRONMENT_MODIFICATION "${_cognos_test_env}"
    )
endif()

message(STATUS "Using SWI-Prolog executable: ${SWIPL_CLI_EXECUTABLE}")
message(STATUS "Using SWI-Prolog home: ${SWIPL_HOME}")
message(STATUS "Using Python interpreter: ${Python3_EXECUTABLE}")
message(STATUS "Using ProbLog version: ${PROBLOG_VERSION}")
