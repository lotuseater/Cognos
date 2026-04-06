#include "training/trainer.h"
#include "vision/visual_processor.h"
#include <iostream>
#include <memory>

using namespace cognos;

int main() {
    std::cout << "========================================================\n";
    std::cout << "   Cognos: Native C++23 Multi-Modal Cognitive AI\n";
    std::cout << "   Training, Memory, and High-Speed Vision Protocol\n";
    std::cout << "========================================================\n\n";

    // --- 1. Vision Capability Demo ---
    std::cout << "--- Initializing C++ Native Vision Module ---\n";
    ImageBuffer screen(1920, 1080);
    screen.simulate_screen_capture();

    ScreenAnalyzer vision;
    vision.analyze_screen(screen);

    auto kb = std::make_shared<KnowledgeBase>();

    // Convert Visual findings into Episodic Memory instantly
    for (const auto& zone : vision.get_zones()) {
        if (zone.edge_density > 0.05f) { // Significant visual element
            kb->assert_fact("visual_observation: I see a " + zone.label + " area on screen.");
        }
    }

    // --- 2. Cognitive Training & QA ---
    NativeTrainer trainer(kb, 2e-4, 5);
    // The dataset is now loaded inside train_system1() from Cognos_Storage/data/training_data.jsonl
    trainer.train_system1();

    // RAG will now have access to what the AI "saw" on the screen!
    trainer.run_comprehensive_tests();

    return 0;
}