#include "common/command_catalog.h"
#include "common/storage_paths.h"
#include "common/text_utils.h"
#include "memory/knowledge_base.h"
#include "orchestration/consciousness.h"
#include "runtime/local_model_runtime.h"
#include "training/adapter_manager.h"
#include "training/eval_runner.h"
#include "training/trainer.h"
#include "vision/scene_bridge.h"
#include "vision/vision_backend.h"
#include "vision/visual_processor.h"

#include <array>
#include <algorithm>
#include <cctype>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <memory>
#include <optional>
#include <string>
#include <vector>

namespace {

std::string lowercase(std::string value) {
    std::transform(value.begin(), value.end(), value.begin(), [](unsigned char ch) {
        return static_cast<char>(std::tolower(ch));
    });
    return value;
}

class ScopedEnvVar final {
public:
    ScopedEnvVar(std::string name, std::string value)
        : name_(std::move(name)) {
        if (const char* existing = std::getenv(name_.c_str())) {
            previous_value_ = existing;
        }
#if defined(_WIN32)
        _putenv_s(name_.c_str(), value.c_str());
#else
        setenv(name_.c_str(), value.c_str(), 1);
#endif
    }

    ~ScopedEnvVar() {
        if (!active_) {
            return;
        }
        if (previous_value_.empty()) {
#if defined(_WIN32)
            _putenv_s(name_.c_str(), "");
#else
            unsetenv(name_.c_str());
#endif
        } else {
#if defined(_WIN32)
            _putenv_s(name_.c_str(), previous_value_.c_str());
#else
            setenv(name_.c_str(), previous_value_.c_str(), 1);
#endif
        }
    }

    ScopedEnvVar(const ScopedEnvVar&) = delete;
    ScopedEnvVar& operator=(const ScopedEnvVar&) = delete;

private:
    std::string name_;
    std::string previous_value_;
    bool active_ = true;
};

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
    kb->remember_example("analyze_visual_features: R:0.88 G:0.92 B:0.99 E:0.22 L:0.93 C:0.11 A:0.18 X:0.50 Y:0.40",
                         "This looks like a large bright document area with dense text.",
                         {0.88F, 0.92F, 0.99F, 0.22F, 0.93F, 0.11F, 0.18F, 0.50F, 0.40F},
                         23.0,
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
    kb->assert_structured_fact("text_dense_region_visual",
                               "A large bright region with dense dark strokes usually indicates document or reading content.",
                               MemoryKind::Visual,
                               visual_meta,
                               {},
                               22.0);
}

void print_help() {
    std::cout << cognos::render_command_help(cognos::load_command_catalog());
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

bool starts_with_command_token(const std::string& raw, const std::string& command) {
    const std::string lowered = lowercase(raw);
    if (!starts_with(lowered, command)) {
        return false;
    }
    return lowered.size() == command.size() ||
           std::isspace(static_cast<unsigned char>(lowered[command.size()]));
}

bool shell_memory_command(const std::string& raw) {
    if (!starts_with_command_token(raw, "memory")) {
        return false;
    }
    const std::string tail = strip_command_prefix(raw, "memory");
    return tail.empty() ||
           std::all_of(tail.begin(), tail.end(), [](unsigned char ch) {
               return std::isdigit(ch);
           });
}

bool shell_explain_command(const std::string& raw) {
    if (!starts_with_command_token(raw, "explain")) {
        return false;
    }
    const std::string tail = cognos::normalize_text(strip_command_prefix(raw, "explain"));
    if (tail.empty()) {
        return true;
    }
    const std::array<const char*, 7> debug_markers = {
        "retrieval",
        "score",
        "scoring",
        "memory",
        "match",
        "matched",
        "mem_"
    };
    return std::any_of(debug_markers.begin(), debug_markers.end(), [&](const char* marker) {
        return tail.find(marker) != std::string::npos;
    });
}

std::optional<cognos::EvalMode> parse_eval_mode(const std::string& value) {
    const std::string lowered = lowercase(value);
    if (lowered == "native" || lowered == "native-only") {
        return cognos::EvalMode::NativeOnly;
    }
    if (lowered == "local" || lowered == "local-only" || lowered == "llm" || lowered == "local-model-only") {
        return cognos::EvalMode::LocalModelOnly;
    }
    if (lowered == "hybrid") {
        return cognos::EvalMode::Hybrid;
    }
    return std::nullopt;
}

int export_eval_answers(cognos::NativeTrainer& trainer,
                        const std::vector<std::string>& args) {
    using namespace cognos;

    EvalMode mode = EvalMode::Hybrid;
    std::filesystem::path output_path;
    for (std::size_t index = 1; index < args.size(); ++index) {
        if (args[index] == "--output" && index + 1 < args.size()) {
            output_path = args[++index];
            continue;
        }
        if (const auto parsed = parse_eval_mode(args[index]); parsed.has_value()) {
            mode = *parsed;
        }
    }

    std::ofstream out_file;
    std::ostream* out = &std::cout;
    if (!output_path.empty()) {
        std::error_code ec;
        if (!output_path.parent_path().empty()) {
            std::filesystem::create_directories(output_path.parent_path(), ec);
        }
        out_file.open(output_path);
        if (!out_file.is_open()) {
            std::cerr << "[Workflow eval-export] could not open output file: " << output_path << '\n';
            return 1;
        }
        out = &out_file;
    }

    const ScopedEnvVar eval_mode_env("COGNOS_EVAL_MODE", "1");
    EvalRunner eval_runner;
    const auto records = eval_runner.run_suite_detailed(trainer, mode);
    *out << "mode: " << to_string(mode) << '\n';
    *out << "total: " << records.size() << "\n\n";

    for (std::size_t index = 0; index < records.size(); ++index) {
        const auto& record = records[index];
        *out << (index + 1) << ". [" << record.category << "] "
             << (record.passed ? "PASS" : "FAIL");
        if (record.abstained) {
            *out << " abstained";
        }
        *out << '\n';
        *out << "Q: " << record.prompt << '\n';
        *out << "A: " << record.answer << '\n';
        if (record.expect_abstention) {
            *out << "Expected: abstention\n";
        } else if (!record.expected_keywords.empty()) {
            *out << "Expected: ";
            for (std::size_t keyword_index = 0; keyword_index < record.expected_keywords.size(); ++keyword_index) {
                if (keyword_index > 0) {
                    *out << ", ";
                }
                *out << record.expected_keywords[keyword_index];
            }
            *out << (record.require_all_keywords ? " (all)" : " (any)") << '\n';
        }
        *out << '\n';
    }

    if (!output_path.empty()) {
        std::cout << "[Workflow eval-export] wrote " << records.size()
                  << " records to " << output_path << '\n';
    }
    return 0;
}

std::string resolve_catalog_command(const std::string& raw) {
    const auto entries = cognos::load_command_catalog();
    if (const auto entry = cognos::find_command_entry(raw, entries); entry.has_value()) {
        return entry->command;
    }
    return lowercase(raw);
}

int run_named_workflow(const std::string& workflow,
                       const std::vector<std::string>& args,
                       cognos::NativeTrainer& trainer) {
    using namespace cognos;

    const std::string command = resolve_catalog_command(workflow);
    if (command == "native-memory-train" || command == "train") {
        return trainer.run_native_memory_train() ? 0 : 1;
    }
    if (command == "corpus-audit") {
        const CorpusAuditReport report = trainer.run_corpus_audit();
        const StorageLayout layout = discover_storage_layout();
        std::cout << "[Workflow corpus-audit] " << report.summary() << '\n'
                  << "[Workflow corpus-audit] report=" << layout.corpus_truth_report_path() << '\n';
        return report.has_blocking_issues() ? 1 : 0;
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
    if (command == "eval-export") {
        return export_eval_answers(trainer, args);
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
            engine.refresh_self_knowledge();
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

        const std::string command = resolve_catalog_command(user_input);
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
        if (command == "eval-export") {
            (void)export_eval_answers(engine, {command});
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
        if (starts_with_command_token(user_input, "look")) {
            VisionBackendRegistry vision_registry(layout, &vision);
            VisionRequestOptions vision_options;
            ImageBuffer screen(1920, 1080);
            const std::string tail = strip_command_prefix(user_input, "look");
            if (!tail.empty()) {
                vision_options.source_path = std::filesystem::path(tail);
                std::string load_error;
                const auto loaded = ImageBuffer::load_from_file(vision_options.source_path, &load_error);
                if (!loaded.has_value()) {
                    std::cout << "[Cognos] Could not load image: " << load_error << '\n';
                    continue;
                }
                screen = *loaded;
            } else {
                screen.simulate_screen_capture();
            }

            const VisualScene scene = vision_registry.analyze(
                screen,
                vision_options,
                VisionBackendSelectionPolicy::Fused);

            SceneFactEmitter emitter;
            SceneBeliefProjector projector;
            AffordanceGate affordance_gate;
            MemoryMetadata visual_meta;
            visual_meta.source_type = "vision_scene";
            visual_meta.source_trust = 0.84;
            visual_meta.salience = 0.74;
            visual_meta.topic = "visual_state";
            visual_meta.source_path = scene.source_path.string();
            const auto scene_facts = emitter.emit(scene);
            const int committed = projector.project(scene_facts, *kb, visual_meta);
            const AffordanceAssessment affordance = affordance_gate.assess(scene);

            std::cout << "[Cognos] Committed " << committed << " grounded scene facts to memory."
                      << " backend=" << scene.backend
                      << " text_blocks=" << scene.text_blocks.size()
                      << " objects=" << scene.objects.size()
                      << " relations=" << scene.relations.size() << '\n';
            if (!scene.summary.empty()) {
                std::cout << "[Cognos] " << scene.summary << '\n';
            }
            if (!affordance.notes.empty()) {
                std::cout << "[Cognos] mission-states: ";
                for (std::size_t index = 0; index < affordance.notes.size(); ++index) {
                    if (index > 0) {
                        std::cout << ", ";
                    }
                    std::cout << affordance.notes[index];
                }
                std::cout << '\n';
            }
            continue;
        }
        if (command == "decay") {
            kb->decay_memories();
            std::cout << "[Cognos] Decay pass complete. Nodes=" << kb->node_count() << '\n';
            continue;
        }
        if (shell_memory_command(user_input)) {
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
        if (starts_with_command_token(user_input, "recall")) {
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
        if (shell_explain_command(user_input)) {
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
                          << " focus=" << item.score.focus_coverage
                          << " neighbor=" << item.score.neighbor_support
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
        if (starts_with_command_token(user_input, "forget")) {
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
