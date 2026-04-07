#pragma once

#include "orchestration/team_orchestrator.h"

#include <chrono>
#include <cstdint>
#include <memory>
#include <string>
#include <utility>
#include <vector>

namespace cognos {

class Consciousness {
public:
    explicit Consciousness(std::shared_ptr<KnowledgeBase> kb = nullptr,
                           NativeTrainer* responder = nullptr,
                           ScreenAnalyzer* vision = nullptr);
    [[nodiscard]] std::string interact(const std::string& user_prompt);

    [[nodiscard]] int interaction_count() const;
    [[nodiscard]] std::size_t context_window_size() const;

private:
    std::shared_ptr<KnowledgeBase> kb_;
    NativeTrainer* responder_;
    ScreenAnalyzer* vision_;
    std::unique_ptr<TeamOrchestrator> subconscious_;

    std::vector<std::pair<std::string, std::string>> conversation_history_;
    int interaction_count_ = 0;
    std::int64_t session_start_ = 0;

    static constexpr int kContextWindow = 5;
    static constexpr int kDecayInterval = 10;

    [[nodiscard]] std::string build_contextual_prompt(const std::string& user_prompt) const;
    void maybe_commit_episode(const std::string& query, const std::string& response);
};

} // namespace cognos
