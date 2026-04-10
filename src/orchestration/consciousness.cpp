#include "orchestration/consciousness.h"

#include <chrono>
#include <sstream>

namespace cognos {

Consciousness::Consciousness(std::shared_ptr<KnowledgeBase> kb,
                             NativeTrainer* responder,
                             ScreenAnalyzer* vision)
    : kb_(kb ? std::move(kb) : std::make_shared<KnowledgeBase>()),
      responder_(responder),
      vision_(vision) {
    subconscious_ = std::make_unique<TeamOrchestrator>(kb_, responder_, vision_);
    const auto now = std::chrono::time_point_cast<std::chrono::seconds>(std::chrono::system_clock::now());
    session_start_ = now.time_since_epoch().count();
}

std::string Consciousness::interact(const std::string& user_prompt) {
    ++interaction_count_;

    if (interaction_count_ % kDecayInterval == 0) {
        kb_->decay_memories();
    }

    // Pass the raw user_prompt to the orchestrator so retrieval stays focused on
    // the current query. Past turns are already persisted as episodic memories by
    // `maybe_commit_episode` and will be recovered through retrieval when they
    // are semantically relevant, instead of polluting every search with stale terms.
    const MissionReport report = subconscious_->run_mission(user_prompt);
    const std::string& response = report.visible_response;

    conversation_history_.emplace_back(user_prompt, response);
    if (conversation_history_.size() > static_cast<std::size_t>(kContextWindow * 2)) {
        conversation_history_.erase(conversation_history_.begin());
    }

    maybe_commit_episode(user_prompt, response);

    return response;
}

int Consciousness::interaction_count() const {
    return interaction_count_;
}

std::size_t Consciousness::context_window_size() const {
    return conversation_history_.size();
}

std::string Consciousness::build_contextual_prompt(const std::string& user_prompt) const {
    // Retained for diagnostic / display purposes only. Not used for retrieval —
    // see Consciousness::interact for the rationale.
    if (conversation_history_.empty()) {
        return user_prompt;
    }

    std::ostringstream oss;
    const std::size_t start = conversation_history_.size() > static_cast<std::size_t>(kContextWindow)
        ? conversation_history_.size() - static_cast<std::size_t>(kContextWindow)
        : 0;

    oss << "[conversation context]\n";
    for (std::size_t i = start; i < conversation_history_.size(); ++i) {
        const auto& [q, r] = conversation_history_[i];
        oss << "user: " << q.substr(0, 120) << '\n';
        oss << "cognos: " << r.substr(0, 120) << '\n';
    }
    oss << "[current query]\n" << user_prompt;
    return oss.str();
}

void Consciousness::maybe_commit_episode(const std::string& query, const std::string& response) {
    if (interaction_count_ % 3 != 0) {
        return;
    }
    if (response.empty() || response.size() < 20) {
        return;
    }

    MemoryMetadata meta;
    meta.source_type = "conversation";
    meta.source_trust = 0.72;
    meta.salience = 0.65;
    meta.topic = "interaction";

    std::ostringstream summary;
    summary << "Q: " << query.substr(0, 100) << " | A: " << response.substr(0, 200);
    kb_->remember_episode(summary.str(), meta, 17.0);
}

} // namespace cognos
