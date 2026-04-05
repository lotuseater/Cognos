cmake_minimum_required(VERSION 3.15)
project(Cognos VERSION 0.1.0 LANGUAGES CXX)

# Upgrading to C++23 as requested
set(CMAKE_CXX_STANDARD 23)
set(CMAKE_CXX_STANDARD_REQUIRED True)

# Core Engine Library
add_library(CognosCore
    src/core/probability.cpp
    src/logic/solver_bridge.cpp
    src/memory/knowledge_base.cpp
    src/llm_bridge/hybrid_evaluator.cpp
    src/orchestration/team_orchestrator.cpp
    src/orchestration/consciousness.cpp
    src/vision/visual_processor.cpp
)
target_include_directories(CognosCore PUBLIC src)

# Training Library
add_library(CognosTraining
    src/training/trainer.cpp
)
target_include_directories(CognosTraining PUBLIC src)

# Runtime Executable
add_executable(CognosEngine tests/main.cpp)
target_link_libraries(CognosEngine PRIVATE CognosCore)

# Training Executable
add_executable(CognosTrainer tests/train.cpp)
target_link_libraries(CognosTrainer PRIVATE CognosTraining CognosCore)


# Final Unified Executable (Interactive Terminal)
add_executable(CognosTerminal src/main.cpp)
target_link_libraries(CognosTerminal PRIVATE CognosCore CognosTraining)

