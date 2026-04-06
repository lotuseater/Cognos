cmake_minimum_required(VERSION 3.20)
project(Cognos VERSION 2.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 23)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

if(MSVC)
    add_compile_options(/W4 /permissive-)
else()
    add_compile_options(-Wall -Wextra -Wpedantic)
endif()

add_library(cognos_core
    src/common/storage_paths.cpp
    src/core/probability.cpp
    src/llm_bridge/hybrid_evaluator.cpp
    src/logic/solver_bridge.cpp
    src/memory/knowledge_base.cpp
    src/orchestration/consciousness.cpp
    src/orchestration/team_orchestrator.cpp
    src/training/trainer.cpp
    src/vision/visual_processor.cpp
)

target_include_directories(cognos_core PUBLIC src)

add_executable(cognos_terminal src/main.cpp)
target_link_libraries(cognos_terminal PRIVATE cognos_core)

add_executable(cognos_orchestration_demo tests/main.cpp)
target_link_libraries(cognos_orchestration_demo PRIVATE cognos_core)

add_executable(cognos_training_demo tests/train.cpp)
target_link_libraries(cognos_training_demo PRIVATE cognos_core)

include(CTest)
if(BUILD_TESTING)
    add_test(NAME orchestration_demo COMMAND cognos_orchestration_demo)
endif()
