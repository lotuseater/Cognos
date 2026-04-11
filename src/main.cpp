#include "common/storage_paths.h"
#include "memory/knowledge_base.h"
#include "orchestration/consciousness.h"
#include "runtime/local_model_runtime.h"
#include "training/adapter_manager.h"
#include "training/trainer.h"
#include "vision/visual_processor.h"

#include <algorithm>
#include <cctype>
#include <filesystem>
#include <iostream>
#include <memory>
#include <string>
#include <vector>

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
    kb->remember_example("who are you?",
                         "You are Cognos, a native C++23 neuro-symbolic assistant.",
                         {},
                         28.0,
                         semantic_meta);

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
    MemoryMetadata planner_meta = procedural_meta;
    planner_meta.topic = "planning";
    kb->remember_example("what is an HTN planner?",
                         "A Hierarchical Task Network planner decomposes a task into smaller actionable steps.",
                         {},
                         26.0,
                         planner_meta);
    MemoryMetadata visual_meta = semantic_meta;
    visual_meta.source_type = "bootstrap_visual";
    visual_meta.topic = "visual_reasoning";
    kb->remember_example("analyze_visual_features: R:0.10 G:0.10 B:0.90 E:0.90",
                         "This looks like a mostly blue interface element with strong edge density.",
                         {0.10F, 0.10F, 0.90F, 0.90F},
                         24.0,
                         visual_meta);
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
    std::cout << "Commands:\n"
              << "  help                      — this message\n"
              << "  native-memory-train       — ingest the dataset into native memory\n"
              << "  adapter-train             — build SFT data and run the MLX LoRA pipeline\n"
              << "  hybrid-eval               — compare native-only, local-only, and hybrid responses\n"
              << "  model-status              — show runtime GGUF and adapter status\n"
              << "  look                      — capture & analyse the current screen\n"
              << "  stats                     — memory counts and training summary\n"
              << "  memory [N]                — show top-N (default 5) most salient memories\n"
              << "  recall <query>            — retrieve the best memories for a free-form query\n"
              << "  explain <query>           — retrieve and print scoring breakdown per match\n"
              << "  forget <mem_id>           — remove a memory node by id (e.g. mem_12)\n"
              << "  decay                     — run one decay cycle over all memories\n"
              << "  quit                      — exit\n"
              << "Any other input is routed through the Planner/Reviewer loop.\n";
}

std::string strip_command_prefix(const std::string& line, const std::string& prefix) {
    if (line.size() < prefix.size()) {
        return {};
    }
    std::string rest = line.substr(prefix.size());
    std::size_t start = 0;
    while (start < rest.size() && std::isspace(static_cast<unsigned char>(rest[start]))) {
        ++start;
    }
    return rest.substr(start);
}

bool starts_with(const std::string& value, const std::string& prefix) {
    return value.size() >= prefix.size() && value.compare(0, prefix.size(), prefix) == 0;
}

int run_named_workflow(const std::string& workflow,
                       const std::vector<std::string>& args,
                       cognos::NativeTrainer& trainer) {
    using namespace cognos;

    const std::string command = lowercase(workflow);
    if (command == "native-memory-train" || command == "train") {
        return trainer.run_native_memory_train() ? 0 : 1;
    }
    if (command == "adapter-train") {
        NativeTrainer::AdapterTrainingRequest request;
        request.dry_run = std::find(args.begin(), args.end(), "--dry-run") != args.end();
        const auto report = trainer.run_adapter_training(request);
        return report.ok ? 0 : 1;
    }
    if (command == "hybrid-eval") {
        trainer.run_comprehensive_tests();
        return 0;
    }
    if (command == "model-status") {
        trainer.init_model();
        if (const auto runtime = trainer.local_model(); runtime != nullptr) {
            const RuntimeHealth health = runtime->health();
            std::cout << "[Workflow model-status] backend=" << health.backend
                      << " status=" << health.status
                      << " model=" << (health.model_id.empty() ? "<unknown>" : health.model_id);
            if (!health.quantization.empty()) {
                std::cout << " (" << health.quantization << ")";
            }
            if (!health.adapter_name.empty()) {
                std::cout << " adapter=" << health.adapter_name;
            }
            std::cout << "\n" << health.detail << '\n';
        }
        if (const auto adapters = trainer.adapter_manager(); adapters != nullptr) {
            std::cout << "[Workflow model-status] " << adapters->status_summary() << '\n';
        }
        return 0;
    }
    return -1;
}

} // namespace

int main(int argc, char** argv) {
    using namespace cognos;

    std::cout << "=======================================================\n";
    std::cout << "     Cognos v3.2 - Conscious Neuro-Symbolic Terminal   \n";
    std::cout << "=======================================================\n\n";

    const StorageLayout layout = discover_storage_layout();
    layout.ensure_directories();
    std::cout << "[System] " << storage_summary(layout) << '\n';

    auto kb = std::make_shared<KnowledgeBase>();
    seed_core_facts(kb);

    NativeTrainer engine(kb, 0.01, 1);
    engine.init_model();

    if (argc > 1) {
        std::vector<std::string> args(argv + 1, argv + argc);
        if (const int workflow_status = run_named_workflow(args.front(), args, engine);
            workflow_status >= 0) {
            return workflow_status;
        }
    }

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
        if (command == "train" || command == "native-memory-train") {
            engine.run_native_memory_train();
            continue;
        }
        if (command == "adapter-train") {
            (void)engine.run_adapter_training();
            continue;
        }
        if (command == "hybrid-eval") {
            engine.run_comprehensive_tests();
            continue;
        }
        if (command == "model-status") {
            if (const auto runtime = engine.local_model(); runtime != nullptr) {
                const RuntimeHealth health = runtime->health();
                std::cout << "[Cognos] backend=" << health.backend
                          << " status=" << health.status
                          << " model=" << (health.model_id.empty() ? "<unknown>" : health.model_id);
                if (!health.quantization.empty()) {
                    std::cout << " (" << health.quantization << ")";
                }
                if (!health.adapter_name.empty()) {
                    std::cout << " adapter=" << health.adapter_name;
                }
                std::cout << '\n' << "[Cognos] " << health.detail << '\n';
            }
            if (const auto adapters = engine.adapter_manager(); adapters != nullptr) {
                std::cout << "[Cognos] " << adapters->status_summary() << '\n';
            }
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
        if (command == "decay") {
            kb->decay_memories();
            std::cout << "[Cognos] Decay pass complete. Nodes=" << kb->node_count() << '\n';
            continue;
        }
        if (starts_with(command, "memory")) {
            std::size_t limit = 5;
            const std::string tail = strip_command_prefix(user_input, "memory");
            if (!tail.empty()) {
                try {
                    limit = static_cast<std::size_t>(std::stoul(tail));
                } catch (...) {
                    limit = 5;
                }
            }
            const auto top = kb->top_salient_nodes(limit);
            if (top.empty()) {
                std::cout << "[Cognos] No memories available yet.\n";
            } else {
                std::cout << "[Cognos] Top " << top.size() << " salient memories:\n";
                for (const auto& node : top) {
                    std::cout << "  " << node.id
                              << " [" << to_string(node.kind) << "] salience=" << node.salience
                              << " conf=" << node.confidence_db << "dB — "
                              << node.content.substr(0, 120) << (node.content.size() > 120 ? "…" : "") << '\n';
                }
            }
            continue;
        }
        if (starts_with(command, "recall")) {
            const std::string query = strip_command_prefix(user_input, "recall");
            if (query.empty()) {
                std::cout << "[Cognos] Usage: recall <query>\n";
                continue;
            }
            const auto results = kb->retrieve_relevant_detailed(query, {}, 5);
            if (results.empty()) {
                std::cout << "[Cognos] No matches for that query.\n";
                continue;
            }
            for (const auto& item : results) {
                std::cout << "  " << item.node.id
                          << " score=" << item.score.total
                          << " — " << item.node.content.substr(0, 160)
                          << (item.node.content.size() > 160 ? "…" : "") << '\n';
            }
            continue;
        }
        if (starts_with(command, "explain")) {
            const std::string query = strip_command_prefix(user_input, "explain");
            if (query.empty()) {
                std::cout << "[Cognos] Usage: explain <query>\n";
                continue;
            }
            const auto results = kb->retrieve_relevant_detailed(query, {}, 3);
            if (results.empty()) {
                std::cout << "[Cognos] No matches for that query.\n";
                continue;
            }
            for (const auto& item : results) {
                std::cout << "  " << item.node.id << " total=" << item.score.total << '\n'
                          << "    lex=" << item.score.lexical
                          << " dense=" << item.score.dense
                          << " phrase=" << item.score.phrase
                          << " recency=" << item.score.recency << '\n'
                          << "    trust=" << item.score.source_trust
                          << " graph=" << item.score.graph_proximity
                          << " usage=" << item.score.usage
                          << " conf=" << item.score.confidence
                          << " visual=" << item.score.visual
                          << " forget=-" << item.score.forgetting_penalty << '\n'
                          << "    content: " << item.node.content.substr(0, 140)
                          << (item.node.content.size() > 140 ? "…" : "") << '\n'
                          << "    reason:  " << item.reason << '\n';
            }
            continue;
        }
        if (starts_with(command, "forget")) {
            const std::string target = strip_command_prefix(user_input, "forget");
            if (target.empty()) {
                std::cout << "[Cognos] Usage: forget <mem_id>\n";
                continue;
            }
            if (kb->forget_node(target)) {
                std::cout << "[Cognos] Forgot " << target << ". Nodes=" << kb->node_count() << '\n';
            } else {
                std::cout << "[Cognos] No memory with id '" << target << "' found.\n";
            }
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
