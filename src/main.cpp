#include "orchestration/consciousness.h"
#include "vision/visual_processor.h"
#include "memory/knowledge_base.h"
#include "training/trainer.h"
#include <iostream>
#include <string>
#include <memory>
#include <filesystem>

using namespace cognos;

int main() {
    std::cout << "=======================================================\n";
    std::cout << "     Cognos v1.0 - Interactive Cognitive AI Terminal     \n";
    std::cout << "=======================================================\n\n";

    auto kb = std::make_shared<KnowledgeBase>();

    std::string model_path = "C:/Users/Oleh/Documents/GitHub/Cognos_Storage/models/cognos_v1.bin";
    if (std::filesystem::exists(model_path)) {
        kb->load_model(model_path);
    } else {
        kb->train_from_dataset("C:/Users/Oleh/Documents/GitHub/Cognos_Storage/data/training_data.jsonl");
    }

    NativeTrainer engine(kb);
    engine.init_model();

    ScreenAnalyzer vision;

    kb->assert_fact("semantic: You are Cognos, a high-speed C++23 neuro-symbolic AI.");
    kb->assert_fact("procedural: To click a button, move the mouse to its X, Y coordinates and send a click event.");
    kb->assert_fact("semantic: Red zones usually indicate alerts or destructive actions (close, delete).");
    kb->assert_fact("semantic: Blue zones are often informational or primary actions.");


    std::cout << "[System] Knowledge Base Initialized with core rules and training data.\n";

    std::string user_input;
    while (true) {
        std::cout << "\nCognos> ";
        if (!std::getline(std::cin, user_input) || user_input == "exit" || user_input == "quit") break;   
        if (user_input.empty()) continue;

        if (user_input == "look") {
            std::cout << "[System] Capturing screen...\n";
            ImageBuffer screen(1920, 1080);
            screen.simulate_screen_capture();
            vision.analyze_screen(screen);
            int detected_elements = 0;
            for (const auto& zone : vision.get_zones()) {
                if (zone.edge_density > 0.05f) {
                    std::string observation = "visual_observation: Detected [" + zone.label + "] at (" + std::to_string(zone.x) + "," + std::to_string(zone.y) + ").";
                    kb->assert_fact(observation);
                    detected_elements++;
                }
            }
            std::cout << "[Cognos] I have scanned the screen and committed " << detected_elements << " visual elements to Working Memory.\n";
            continue;
        }

        std::cout << "[Cognos] Thinking...\n";
        auto relevant_mems = kb->retrieve_relevant(user_input, 3);
        std::string context = "";
        if (!relevant_mems.empty()) {
            std::cout << "  -> [Memory Recall]: Found " << relevant_mems.size() << " related facts/experiences.\n";
            for (const auto& mem : relevant_mems) context += mem.content + "\n";
        }

        std::string response;
        if (user_input.find("who are you") != std::string::npos) response = "I am Cognos, a high-speed C++23 neuro-symbolic AI.";
        else if (!context.empty()) response = "Based on my memory:\n" + context;
        else response = "I don't have enough context. Try asking me to 'look' at the screen.";

        std::cout << "\n" << response << "\n";
    }
    return 0;
}