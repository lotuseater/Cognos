#include "orchestration/consciousness.h"

#include <iostream>
#include <sstream>

namespace cognos {

Consciousness::Consciousness() {
    subconscious_ = std::make_unique<TeamOrchestrator>();
}

std::string Consciousness::interact(const std::string& user_prompt) {
    std::streambuf* original_buffer = std::cout.rdbuf();
    std::ostringstream sink;
    std::cout.rdbuf(sink.rdbuf());

    const std::string internal_result = subconscious_->run_mission_silent(user_prompt);

    std::cout.rdbuf(original_buffer);
    if (internal_result == "TASK_COMPLETE") {
        return "I analyzed the objective, validated the plan, and completed the internal workflow.";
    }
    return "I detected a contradiction in the plan and stopped before doing something foolish.";
}

} // namespace cognos
