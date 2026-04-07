#include "common/storage_paths.h"
#include "memory/knowledge_base.h"
#include "orchestration/consciousness.h"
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
    using namespace cognos;

    MemoryMetadata semantic_meta;
    semantic_meta.source_type = "bootstrap";
    semantic_meta.source_trust = 0.9;
    semantic_meta.salience = 0.8;
    semantic_meta.topic = "identity";

    kb->assert_structured_fact("assistant_identity",
                               "You are Cognos, a native C++23 neuro-symbolic assistant.",
                               MemoryKind::Semantic,
                               semantic_meta,
                               {},
                               28.0);

    MemoryMetadata procedural_meta;
    procedural_meta.source_type = "bootstrap";
    procedural_meta.source_trust = 0.88;
    procedural_meta.salience = 0.76;
    procedural_meta.topic = "procedure";

    kb->assert_structured_fact("click_procedure",
                               "To click a button, move the mouse to the button coordinates and issue a click event.",
                               MemoryKind::Procedural,
                               procedural_meta,
                               {},
                               24.0);
    kb->assert_structured_fact("warning_color_red",
                               "Red zones usually indicate alerts or destructive actions.",
                               MemoryKind::Semantic,
                               semantic_meta,
                               {},
                               23.0);
    kb->assert_structured_fact("primary_color_blue",
                               "Blue zones often indicate informational or primary actions.",
                               MemoryKind::Semantic,
                               semantic_meta,
                               {},
                               23.0);
}

void print_help() {
    std::cout << "Commands: help, train, look, stats, quit\n";
}

} // namespace

int main() {
    using namespace cognos;

    std::cout << "=======================================================\n";
    std::cout << "     Cognos v3.0 - Conscious Neuro-Symbolic Terminal   \n";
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
    Consciousness consciousness(kb, &engine, &vision);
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
            MemoryMetadata visual_meta;
            visual_meta.source_type = "vision";
            visual_meta.source_trust = 0.82;
            visual_meta.salience = 0.72;
            visual_meta.topic = "visual_state";

            const auto facts = vision.infer_facts();
            for (const auto& fact : facts) {
                if (kb->assert_structured_fact(fact.predicate,
                                               fact.text,
                                               MemoryKind::Visual,
                                               visual_meta,
                                               {},
                                               22.0 + fact.confidence * 4.0)) {
                    ++committed;
                }
            }
            std::cout << "[Cognos] Committed " << committed << " grounded visual facts to memory.\n";
            continue;
        }

        std::cout << consciousness.interact(user_input) << '\n';
    }

    if (!kb->save_model(layout.model_path())) {
        std::cerr << "[System] Warning: failed to persist knowledge base to " << layout.model_path() << '\n';
    }

    std::cout << "[System] Goodbye.\n";
    return 0;
}
