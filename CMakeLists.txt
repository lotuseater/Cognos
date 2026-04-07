cmake_minimum_required(VERSION 3.20)
project(Cognos LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 23)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

add_library(cognos_core
    src/common/storage_paths.cpp
    src/core/probability.cpp
    src/logic/solver_bridge.cpp
    src/memory/knowledge_base.cpp
    src/orchestration/consciousness.cpp
    src/orchestration/team_orchestrator.cpp
    src/training/trainer.cpp
    src/vision/visual_processor.cpp
)

target_include_directories(cognos_core PUBLIC src)

add_executable(cognos src/main.cpp)
target_link_libraries(cognos PRIVATE cognos_core)

add_executable(cognos_orchestration_demo tests/main.cpp)
target_link_libraries(cognos_orchestration_demo PRIVATE cognos_core)

add_executable(cognos_training_demo tests/train.cpp)
target_link_libraries(cognos_training_demo PRIVATE cognos_core)

add_executable(cognos_roadmap_smoke tests/roadmap_smoke.cpp)
target_link_libraries(cognos_roadmap_smoke PRIVATE cognos_core)
