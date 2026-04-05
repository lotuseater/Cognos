cmake_minimum_required(VERSION 3.15)
project(Cognos VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED True)

# Core Library
add_library(CognosCore
    src/core/probability.cpp
    src/logic/solver_bridge.cpp
    src/memory/knowledge_base.cpp
    src/llm_bridge/hybrid_evaluator.cpp
    src/orchestration/team_orchestrator.cpp
    src/orchestration/consciousness.cpp
)
target_include_directories(CognosCore PUBLIC src)

# Executable Prototype
add_executable(CognosEngine tests/main.cpp)
target_link_libraries(CognosEngine PRIVATE CognosCore)
