#pragma once
#include "orchestration/team_orchestrator.h"
#include <string>
#include <memory>

namespace cognos {

// Represents the unified surface-level AI that the user interacts with.
class Consciousness {
    std::unique_ptr<TeamOrchestrator> subconscious;

public:
    Consciousness();
    
    // The single entry point for the user. Hides the internal multi-agent debate.
    std::string interact(const std::string& user_prompt);
};

} // namespace cognos
