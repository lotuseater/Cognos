#include "common/storage_paths.h"
#include "memory/knowledge_base.h"
#include "training/trainer.h"
#include "vision/visual_processor.h"

#include <algorithm>
#include <filesystem>
#include <iostream>
#include <memory>
#include <string>

namespace {

std::string lowercase(std::string value) {
    std::transform(value.begin(), value.end(), value.begin(), [](unsigned char ch) {
        return static_cast<char>(std::tolower(ch));
    });
    return value;
}

void seed_core_facts(const std::shared_ptr<cognos::KnowledgeBase>& kb) {
    kb->assert_fact("You are Cognos, a native C++23 neuro-symbolic assistant.");
    kb->assert_fact("To click a button, move the mouse to the button coordinates and issue a click event.");
    kb->assert_fact("Red zones usually indicate alerts or destructive actions.");
    kb->assert_fact("Blue zones often indicate informational or primary actions.");
}

void print_help() {
    std::cout << "Commands: help, train, look, stats, quit\n";
}

} // namespace

int main() {
    using namespace cognos;

    std::cout << "=======================================================\n";
    std::cout << "     Cognos v2.0 - Native C++ Cognitive Terminal       \n";
    std::cout << "=======================================================\n\n";

    const StorageLayout layout = discover_storage_layout();
    layout.ensure_directories();

    std::cout << "[System] " << storage_summary(layout) << '\n';

    auto kb = std::make_shared<KnowledgeBase>();
    seed_core_facts(kb);

    NativeTrainer engine(kb, 0.01, 1);
    engine.init_model();

    if (std::filesystem::exists(layout.model_path())) {
        if (kb->load_model(layout.model_path())) {
            std::cout << "[System] Loaded knowledge base from " << layout.model_path() << '\n';
            seed_core_facts(kb);
        }
    } else if (std::filesystem::exists(layout.training_data_path())) {
        std::cout << "[System] No saved model found. Bootstrapping from dataset.\n";
        engine.train_system1();
        seed_core_facts(kb);
    } else {
        std::cout << "[System] No dataset found yet. I can still answer from built-in facts.\n";
    }

    ScreenAnalyzer vision;
    print_help();

    std::string user_input;
    while (true) {
        std::cout << "\nCognos> ";
        if (!std::getline(std::cin, user_input)) {
            break;
        }

        const std::string command = lowercase(user_input);
        if (command == "quit" || command == "exit") {
            break;
        }
        if (command.empty()) {
            continue;
        }
        if (command == "help") {
            print_help();
            continue;
        }
        if (command == "train") {
            engine.train_system1();
            continue;
        }
        if (command == "stats") {
            std::cout << "[Stats] nodes=" << kb->node_count()
                      << ", edges=" << kb->edge_count()
                      << ", trained_examples=" << engine.training_example_count()
                      << ", visual_examples=" << engine.visual_example_count()
                      << ", avg_output_length=" << engine.average_output_length() << '\n';
            continue;
        }
        if (command == "look") {
            ImageBuffer screen(1920, 1080);
            screen.simulate_screen_capture();
            vision.analyze_screen(screen);

            int committed = 0;
            for (const auto& zone : vision.get_zones()) {
                if (zone.edge_density > 0.05F) {
                    const Tensor encoded = vision.encode_zone(zone);
                    kb->assert_fact(
                        "visual_observation: detected [" + zone.label + "] at (" +
                            std::to_string(zone.x) + "," + std::to_string(zone.y) + ")",
                        encoded.data);
                    ++committed;
                }
            }
            std::cout << "[Cognos] Committed " << committed << " visual observations to memory.\n";
            continue;
        }

        std::cout << engine.generate_response(user_input) << '\n';
    }

    std::cout << "[System] Goodbye.\n";
    return 0;
}
