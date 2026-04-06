#pragma once

#include "orchestration/team_orchestrator.h"

#include <memory>
#include <string>

namespace cognos {

class Consciousness {
public:
    Consciousness();
    [[nodiscard]] std::string interact(const std::string& user_prompt);

private:
    std::unique_ptr<TeamOrchestrator> subconscious_;
};

} // namespace cognos
