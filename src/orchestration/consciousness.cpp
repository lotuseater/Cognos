#include "orchestration/consciousness.h"

namespace cognos {

Consciousness::Consciousness(std::shared_ptr<KnowledgeBase> kb,
                             NativeTrainer* responder,
                             ScreenAnalyzer* vision)
    : kb_(kb ? std::move(kb) : std::make_shared<KnowledgeBase>()),
      responder_(responder),
      vision_(vision) {
    subconscious_ = std::make_unique<TeamOrchestrator>(kb_, responder_, vision_);
}

std::string Consciousness::interact(const std::string& user_prompt) {
    kb_->decay_memories();
    const MissionReport report = subconscious_->run_mission(user_prompt);
    return report.visible_response;
}

} // namespace cognos
