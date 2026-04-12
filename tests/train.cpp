#include "common/storage_paths.h"
#include "memory/knowledge_base.h"
#include "training/trainer.h"
#include "vision/visual_processor.h"

#include <filesystem>
#include <iostream>
#include <memory>

using namespace cognos;

namespace {

void seed_demo_facts(const std::shared_ptr<KnowledgeBase>& kb) {
    MemoryMetadata semantic_meta;
    semantic_meta.source_type = "bootstrap";
    semantic_meta.source_trust = 0.9;
    semantic_meta.salience = 0.82;
    semantic_meta.topic = "identity";

    kb->assert_structured_fact("assistant_identity",
                               "You are Cognos, a native C++23 neuro-symbolic assistant.",
                               MemoryKind::Semantic,
                               semantic_meta,
                               {},
                               28.0);
    kb->remember_example("who are you?",
                         "You are Cognos, a native C++23 neuro-symbolic assistant.",
                         {},
                         28.0,
                         semantic_meta);

    MemoryMetadata planner_meta;
    planner_meta.source_type = "bootstrap";
    planner_meta.source_trust = 0.88;
    planner_meta.salience = 0.78;
    planner_meta.topic = "planning";

    kb->assert_structured_fact("htn_planner_definition",
                               "A Hierarchical Task Network planner decomposes a task into smaller actionable steps.",
                               MemoryKind::Procedural,
                               planner_meta,
                               {},
                               26.0);
    kb->remember_example("what is an HTN planner?",
                         "A Hierarchical Task Network planner decomposes a task into smaller actionable steps.",
                         {},
                         26.0,
                         planner_meta);

    MemoryMetadata visual_meta = semantic_meta;
    visual_meta.source_type = "bootstrap_visual";
    visual_meta.topic = "visual_reasoning";
    kb->remember_example("analyze_visual_features: R:0.10 G:0.10 B:0.90 E:0.90 L:0.37 C:0.80 A:0.02 X:0.90 Y:0.70",
                         "This looks like a mostly blue interface element with strong edge density.",
                         {0.10F, 0.10F, 0.90F, 0.90F, 0.37F, 0.80F, 0.02F, 0.90F, 0.70F},
                         24.0,
                         visual_meta);
    kb->remember_example("analyze_visual_features: R:0.95 G:0.20 B:0.20 E:0.78 L:0.45 C:0.75 A:0.01 X:0.94 Y:0.12",
                         "This looks like a compact red alert or close control near the upper-right corner.",
                         {0.95F, 0.20F, 0.20F, 0.78F, 0.45F, 0.75F, 0.01F, 0.94F, 0.12F},
                         24.0,
                         visual_meta);
}

} // namespace

int main() {
    std::cout << "========================================================\n";
    std::cout << "   Cognos: Native C++23 Multi-Modal Training Demo\n";
    std::cout << "========================================================\n\n";

    const StorageLayout layout = discover_storage_layout();
    layout.ensure_directories();
    std::cout << "[Storage] " << storage_summary(layout) << '\n';

    ImageBuffer screen(1920, 1080);
    screen.simulate_screen_capture();

    ScreenAnalyzer vision;
    vision.analyze_screen(screen);

    auto kb = std::make_shared<KnowledgeBase>();
    seed_demo_facts(kb);
    for (const auto& zone : vision.get_zones()) {
        if (zone.edge_density > 0.05F) {
            kb->assert_fact("visual_observation: I see a " + zone.label + " area on screen.",
                            vision.encode_zone(zone).data);
        }
    }

    NativeTrainer trainer(kb, 0.01, 1);
    const bool trained = std::filesystem::exists(layout.training_data_path()) &&
                         trainer.run_native_memory_train();
    if (!trained) {
        std::cout << "[TrainingDemo] Dataset missing at " << layout.training_data_path() << '\n';
        std::cout << "[TrainingDemo] Add training_data.jsonl to ../Cognos_Storage/data and rerun.\n";
    }

    trainer.run_comprehensive_tests();
    return 0;
}
