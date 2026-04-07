#pragma once

#include "orchestration/team_orchestrator.h"

#include <memory>
#include <string>

namespace cognos {

class Consciousness {
public:
    explicit Consciousness(std::shared_ptr<KnowledgeBase> kb = nullptr,
                           NativeTrainer* responder = nullptr,
                           ScreenAnalyzer* vision = nullptr);
    [[nodiscard]] std::string interact(const std::string& user_prompt);

private:
    std::shared_ptr<KnowledgeBase> kb_;
    NativeTrainer* responder_;
    ScreenAnalyzer* vision_;
    std::unique_ptr<TeamOrchestrator> subconscious_;
};

} // namespace cognos
