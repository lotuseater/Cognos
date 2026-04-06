#include "common/storage_paths.h"
#include "memory/knowledge_base.h"
#include "training/trainer.h"
#include "vision/visual_processor.h"

#include <filesystem>
#include <iostream>
#include <memory>

using namespace cognos;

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
    for (const auto& zone : vision.get_zones()) {
        if (zone.edge_density > 0.05F) {
            kb->assert_fact("visual_observation: I see a " + zone.label + " area on screen.",
                            vision.encode_zone(zone).data);
        }
    }

    NativeTrainer trainer(kb, 0.01, 1);
    const bool trained = std::filesystem::exists(layout.training_data_path()) && trainer.train_system1();
    if (!trained) {
        std::cout << "[TrainingDemo] Dataset missing at " << layout.training_data_path() << '\n';
        std::cout << "[TrainingDemo] Add training_data.jsonl to ../Cognos_Storage/data and rerun.\n";
    }

    trainer.run_comprehensive_tests();
    return 0;
}
