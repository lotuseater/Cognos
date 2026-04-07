cmake_minimum_required(VERSION 3.20)
project(Cognos LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 23)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

find_program(SWIPL_EXECUTABLE NAMES swipl swipl.exe REQUIRED)
if(NOT SWIPL_EXECUTABLE)
    message(FATAL_ERROR "Real SWI-Prolog embedding is required, but swipl was not found on PATH.")
endif()

execute_process(
    COMMAND "${SWIPL_EXECUTABLE}" --home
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

file(TO_CMAKE_PATH "${Python3_EXECUTABLE}" COGNOS_PYTHON_EXECUTABLE)
file(TO_CMAKE_PATH "${CMAKE_CURRENT_SOURCE_DIR}/tools/problog_bridge.py" COGNOS_PROBLOG_HELPER)
configure_file(src/common/build_config.h.in ${CMAKE_CURRENT_BINARY_DIR}/generated/build_config.h @ONLY)

add_library(cognos_core
    src/common/storage_paths.cpp
    src/common/text_utils.cpp
    src/core/probability.cpp
    src/logic/problog_bridge.cpp
    src/logic/solver_bridge.cpp
    src/memory/knowledge_base.cpp
    src/orchestration/consciousness.cpp
    src/orchestration/team_orchestrator.cpp
    src/training/trainer.cpp
    src/vision/visual_processor.cpp
)

target_include_directories(cognos_core PUBLIC src ${CMAKE_CURRENT_BINARY_DIR}/generated)
target_link_libraries(cognos_core PUBLIC swipl::libswipl)

add_executable(cognos src/main.cpp)
target_link_libraries(cognos PRIVATE cognos_core)

add_executable(cognos_orchestration_demo tests/main.cpp)
target_link_libraries(cognos_orchestration_demo PRIVATE cognos_core)

add_executable(cognos_training_demo tests/train.cpp)
target_link_libraries(cognos_training_demo PRIVATE cognos_core)

add_executable(cognos_roadmap_smoke tests/roadmap_smoke.cpp)
target_link_libraries(cognos_roadmap_smoke PRIVATE cognos_core)

enable_testing()
add_test(NAME cognos_roadmap_smoke COMMAND cognos_roadmap_smoke)

message(STATUS "Using SWI-Prolog executable: ${SWIPL_EXECUTABLE}")
message(STATUS "Using SWI-Prolog home: ${SWIPL_HOME}")
message(STATUS "Using Python interpreter: ${Python3_EXECUTABLE}")
message(STATUS "Using ProbLog version: ${PROBLOG_VERSION}")
