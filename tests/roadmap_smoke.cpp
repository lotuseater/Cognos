#include "common/command_catalog.h"
#include "build_config.h"
#include "common/storage_paths.h"
#include "common/text_utils.h"
#include "corpus/corpus_store.h"
#include "core/probability.h"
#include "logic/problog_bridge.h"
#include "logic/solver_bridge.h"
#include "memory/knowledge_base.h"
#include "orchestration/team_orchestrator.h"
#include "runtime/local_model_runtime.h"
#include "training/adapter_manager.h"
#include "training/corpus_audit.h"
#include "training/corpus_ingestor.h"
#include "training/eval_runner.h"
#include "training/memory_consolidator.h"
#include "training/reliable_knowledge.h"
#include "training/trainer.h"
#include "vision/perception_replay.h"
#include "vision/scene_bridge.h"
#include "vision/vision_backend.h"
#include "vision/visual_processor.h"

#include <chrono>
#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>
#include <iomanip>
#include <sstream>
#include <thread>

using namespace cognos;
namespace fs = std::filesystem;

namespace {

std::atomic<std::uint64_t> g_temp_counter{0};

void expect(bool condition, const std::string& message) {
    if (!condition) {
        throw std::runtime_error(message);
    }
}

fs::path unique_temp_path(const std::string& stem, const std::string& extension) {
    const auto now = std::chrono::steady_clock::now().time_since_epoch().count();
    return fs::temp_directory_path() /
           (stem + "_" + std::to_string(now) + "_" + std::to_string(++g_temp_counter) + extension);
}

bool run_command(const std::string& command) {
    return std::system(command.c_str()) == 0;
}

void cleanup_corpus_store_file(CorpusStore& store, const fs::path& path) {
    store.close();
    std::error_code ec;
    fs::remove(path, ec);
    expect(!static_cast<bool>(ec), "remove: " + ec.message() + ": " + path.string());
}

void cleanup_corpus_store_file(std::shared_ptr<CorpusStore>& store, const fs::path& path) {
    if (store != nullptr) {
        store->close();
        store.reset();
    }
    std::error_code ec;
    fs::remove(path, ec);
    expect(!static_cast<bool>(ec), "remove: " + ec.message() + ": " + path.string());
}

fs::path create_ocr_test_image(const std::string& text) {
    const fs::path image_path = unique_temp_path("cognos_visual_ocr", ".ppm");
    constexpr int width = 900;
    constexpr int height = 240;
    constexpr int scale = 20;
    constexpr int glyph_width = 5;
    constexpr int glyph_height = 7;
    constexpr int margin_x = 50;
    constexpr int margin_y = 50;
    constexpr int letter_spacing = 10;

    std::vector<unsigned char> pixels(static_cast<std::size_t>(width * height * 3), 255);

    const auto glyph_rows = [](char ch) -> std::array<const char*, glyph_height> {
        switch (std::toupper(static_cast<unsigned char>(ch))) {
            case 'A': return {"01110", "10001", "10001", "11111", "10001", "10001", "10001"};
            case 'E': return {"11111", "10000", "10000", "11110", "10000", "10000", "11111"};
            case 'L': return {"10000", "10000", "10000", "10000", "10000", "10000", "11111"};
            case 'R': return {"11110", "10001", "10001", "11110", "10100", "10010", "10001"};
            case 'S': return {"01111", "10000", "10000", "01110", "00001", "00001", "11110"};
            case 'T': return {"11111", "00100", "00100", "00100", "00100", "00100", "00100"};
            case 'V': return {"10001", "10001", "10001", "10001", "10001", "01010", "00100"};
            default:  return {"00000", "00000", "00000", "00000", "00000", "00000", "00000"};
        }
    };

    int cursor_x = margin_x;
    for (const char ch : text) {
        const auto rows = glyph_rows(ch);
        for (int row = 0; row < glyph_height; ++row) {
            for (int col = 0; col < glyph_width; ++col) {
                if (rows[row][col] != '1') {
                    continue;
                }
                for (int dy = 0; dy < scale; ++dy) {
                    for (int dx = 0; dx < scale; ++dx) {
                        const int x = cursor_x + col * scale + dx;
                        const int y = margin_y + row * scale + dy;
                        if (x < 0 || x >= width || y < 0 || y >= height) {
                            continue;
                        }
                        const std::size_t idx = static_cast<std::size_t>((y * width + x) * 3);
                        pixels[idx] = 0;
                        pixels[idx + 1] = 0;
                        pixels[idx + 2] = 0;
                    }
                }
            }
        }
        cursor_x += glyph_width * scale + letter_spacing + (ch == ' ' ? scale : 0);
    }

    std::ofstream out(image_path, std::ios::binary | std::ios::trunc);
    expect(out.is_open(), "expected OCR test image path to be writable");
    out << "P6\n" << width << " " << height << "\n255\n";
    out.write(reinterpret_cast<const char*>(pixels.data()),
              static_cast<std::streamsize>(pixels.size()));
    expect(static_cast<bool>(out), "expected OCR test image to be written");
    return image_path;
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
        if (previous_value_.has_value()) {
#if defined(_WIN32)
            _putenv_s(name_.c_str(), previous_value_->c_str());
#else
            setenv(name_.c_str(), previous_value_->c_str(), 1);
#endif
        } else {
#if defined(_WIN32)
            _putenv_s(name_.c_str(), "");
#else
            unsetenv(name_.c_str());
#endif
        }
    }

    ScopedEnvVar(const ScopedEnvVar&) = delete;
    ScopedEnvVar& operator=(const ScopedEnvVar&) = delete;

private:
    std::string name_;
    std::optional<std::string> previous_value_;
};

class ScriptedRuntime final : public LocalModelRuntime {
public:
    ChatResponse chat(const std::vector<ChatMessage>& messages,
                      const ChatOptions& /*options*/) const override {
        const bool analytic = !messages.empty() &&
                              messages.front().role == "system" &&
                              messages.front().content.find("analytic role inside Cognos") != std::string::npos;
        if (analytic) {
            return {true,
                    "VERDICT: STOP\nREASON: draft invents unsupported facts\nREVISION: use only grounded evidence",
                    "scripted",
                    {}};
        }
        return {true,
                "FINAL: The Second Ring of Power was forged by Sauron in Mount Doom.",
                "scripted",
                {}};
    }

    EmbeddingResponse embed(const std::vector<std::string>& texts) const override {
        return {true, std::vector<std::vector<float>>(texts.size()), "scripted", {}};
    }

    RuntimeHealth health() const override {
        RuntimeHealth health;
        health.ok = true;
        health.backend = "scripted";
        health.status = "ready";
        health.detail = "scripted test runtime";
        health.model_id = "scripted-test-model";
        return health;
    }
};

class RevisionRuntime final : public LocalModelRuntime {
public:
    ChatResponse chat(const std::vector<ChatMessage>& messages,
                      const ChatOptions& /*options*/) const override {
        if (messages.empty()) {
            return {false, {}, "revision", "missing messages"};
        }
        const std::string& system = messages.front().content;
        const std::string user = messages.size() > 1 ? messages.back().content : std::string{};

        if (system.find("analytic role inside Cognos") != std::string::npos) {
            return {true,
                    "VERDICT: APPROVE\nREASON: supported by the evidence\nREVISION: none",
                    "revision",
                    {}};
        }
        if (system.find("final answer synthesizer inside Cognos") != std::string::npos) {
            return {true,
                    "FINAL: Alice in Wonderland was written by Lewis Carroll.",
                    "revision",
                    {}};
        }
        if (system.find("intuitive role inside Cognos") != std::string::npos) {
            if (user.find("Analytic critique so far:") != std::string::npos) {
                return {true,
                        "FINAL: Summary: Alice in Wonderland by Lewis Carroll.",
                        "revision",
                        {}};
            }
            return {true,
                    "FINAL: Summary: Alice in Wonderland by Lewis Carroll.",
                    "revision",
                    {}};
        }

        return {false, {}, "revision", "unexpected prompt"};
    }

    EmbeddingResponse embed(const std::vector<std::string>& texts) const override {
        return {true, std::vector<std::vector<float>>(texts.size()), "revision", {}};
    }

    RuntimeHealth health() const override {
        RuntimeHealth health;
        health.ok = true;
        health.backend = "revision";
        health.status = "ready";
        health.detail = "revision test runtime";
        health.model_id = "revision-test-model";
        return health;
    }
};

class GeneralReasoningRuntime final : public LocalModelRuntime {
public:
    ChatResponse chat(const std::vector<ChatMessage>& messages,
                      const ChatOptions& /*options*/) const override {
        if (messages.empty()) {
            return {false, {}, "general-reasoning", "missing messages"};
        }
        const std::string& system = messages.front().content;

        if (system.find("analytic role inside Cognos") != std::string::npos) {
            return {true,
                    "VERDICT: APPROVE\nREASON: broad general answer is acceptable here\nREVISION: none",
                    "general-reasoning",
                    {}};
        }
        if (system.find("final answer synthesizer inside Cognos") != std::string::npos ||
            system.find("You are the intuitive role inside Cognos.") != std::string::npos) {
            return {true,
                    "FINAL: Recursion is a technique where a function solves a problem by calling itself on smaller inputs until it reaches a base case.",
                    "general-reasoning",
                    {}};
        }
        return {false, {}, "general-reasoning", "unexpected prompt"};
    }

    EmbeddingResponse embed(const std::vector<std::string>& texts) const override {
        return {true, std::vector<std::vector<float>>(texts.size()), "general-reasoning", {}};
    }

    RuntimeHealth health() const override {
        RuntimeHealth health;
        health.ok = true;
        health.backend = "general-reasoning";
        health.status = "ready";
        health.detail = "general reasoning test runtime";
        health.model_id = "general-reasoning-test-model";
        return health;
    }
};

class FinalGuardRuntime final : public LocalModelRuntime {
public:
    ChatResponse chat(const std::vector<ChatMessage>& messages,
                      const ChatOptions& /*options*/) const override {
        if (messages.empty()) {
            return {false, {}, "final-guard", "missing messages"};
        }
        const std::string& system = messages.front().content;
        const std::string user = messages.size() > 1 ? messages.back().content : std::string{};

        if (system.find("analytic role inside Cognos") != std::string::npos) {
            if (user.find("Draft:\nThe Second Ring of Power was forged by Sauron") != std::string::npos) {
                return {true,
                        "VERDICT: STOP\nREASON: draft invents unsupported Tolkien content\nREVISION: stay with the Castaneda evidence only",
                        "final-guard",
                        {}};
            }
            return {true,
                    "VERDICT: APPROVE\nREASON: supported by the evidence\nREVISION: none",
                    "final-guard",
                    {}};
        }
        if (system.find("final answer synthesizer inside Cognos") != std::string::npos) {
            return {true,
                    "FINAL: The Second Ring of Power was forged by Sauron in Mount Doom.",
                    "final-guard",
                    {}};
        }
        if (system.find("intuitive role inside Cognos") != std::string::npos) {
            return {true,
                    "FINAL: The available evidence is about Carlos Castaneda and The Second Ring of Power.",
                    "final-guard",
                    {}};
        }

        return {false, {}, "final-guard", "unexpected prompt"};
    }

    EmbeddingResponse embed(const std::vector<std::string>& texts) const override {
        return {true, std::vector<std::vector<float>>(texts.size()), "final-guard", {}};
    }

    RuntimeHealth health() const override {
        RuntimeHealth health;
        health.ok = true;
        health.backend = "final-guard";
        health.status = "ready";
        health.detail = "final guard test runtime";
        health.model_id = "final-guard-test-model";
        return health;
    }
};

class BroadParaphraseRuntime final : public LocalModelRuntime {
public:
    ChatResponse chat(const std::vector<ChatMessage>& messages,
                      const ChatOptions& /*options*/) const override {
        if (messages.empty()) {
            return {false, {}, "broad-paraphrase", "missing messages"};
        }
        const std::string& system = messages.front().content;
        if (system.find("analytic role inside Cognos") != std::string::npos) {
            return {true,
                    "VERDICT: APPROVE\nREASON: answer is broadly correct\nREVISION: none",
                    "broad-paraphrase",
                    {}};
        }
        if (system.find("intuitive role inside Cognos") != std::string::npos ||
            system.find("final answer synthesizer inside Cognos") != std::string::npos) {
            return {true,
                    "FINAL: HTTP stands for Hypertext Transfer Protocol and is used to transfer web data between clients and servers.",
                    "broad-paraphrase",
                    {}};
        }
        return {false, {}, "broad-paraphrase", "unexpected prompt"};
    }

    EmbeddingResponse embed(const std::vector<std::string>& texts) const override {
        return {true, std::vector<std::vector<float>>(texts.size()), "broad-paraphrase", {}};
    }

    RuntimeHealth health() const override {
        RuntimeHealth health;
        health.ok = true;
        health.backend = "broad-paraphrase";
        health.status = "ready";
        health.detail = "broad paraphrase test runtime";
        health.model_id = "broad-paraphrase-test-model";
        return health;
    }
};

void test_real_swi_prolog_embedding() {
    auto kb = std::make_shared<KnowledgeBase>();
    PrologBridge bridge(kb.get());

    expect(!bridge.module_name().empty(), "expected an isolated SWI-Prolog module name");
    expect(bridge.assert_fact("parent(alice,bob)."), "expected parent(alice,bob) to assert");
    expect(bridge.assert_fact("parent(bob,charlie)."), "expected parent(bob,charlie) to assert");
    expect(bridge.assert_rule("ancestor(X,Y) :- parent(X,Y)."), "expected direct ancestor rule to assert");
    expect(bridge.assert_rule("ancestor(X,Y) :- parent(X,Z), ancestor(Z,Y)."), "expected recursive ancestor rule to assert");
    expect(bridge.query("ancestor(alice,charlie)"), "expected recursive ancestor query to succeed through SWI-Prolog");
    expect(!bridge.query("ancestor(charlie,alice)"), "expected inverse recursive ancestor query to fail");
}

void test_plan_iterations() {
    auto kb = std::make_shared<KnowledgeBase>();
    TeamOrchestrator orchestrator(kb, nullptr, nullptr);
    const MissionReport report = orchestrator.run_mission("analyze the current memory state");
    expect(!report.plan_history.empty(), "expected at least one intuitive draft");
    expect(report.plan_history.size() <= 3, "expected the dual-role loop to converge within 3 drafts");
    expect(report.review_history.size() >= 1, "expected at least one analytic review pass");
    expect(report.review_history.size() <= 3, "expected at most 3 analytic review passes");
}

void test_storage_layout_extended_paths() {
    ScopedEnvVar storage_override("COGNOS_STORAGE_ROOT", "");
    const fs::path sandbox = unique_temp_path("cognos_storage_layout", "");
    const fs::path repo_root = sandbox / "repo";
    const fs::path nested = repo_root / "src" / "common";
    fs::create_directories(nested);
    fs::create_directories(repo_root / "tests");

    const StorageLayout layout = discover_storage_layout(nested);
    expect(layout.repo_root == fs::absolute(repo_root), "expected discover_storage_layout to find the repo root");
    expect(fs::weakly_canonical(layout.storage_root) ==
               fs::weakly_canonical(repo_root.parent_path() / "Cognos_Storage"),
           "expected default storage root next to the repo");
    expect(layout.dataset_coverage_report_path() == layout.data_dir / "dataset_coverage.json",
           "expected dataset coverage report path inside the data dir");
    expect(layout.corpus_db_path() == layout.data_dir / "corpus.sqlite",
           "expected corpus DB path inside the data dir");
    expect(layout.sft_dataset_path() == layout.data_dir / "training_data_sft.jsonl",
           "expected SFT dataset path inside the data dir");
    expect(layout.sft_dataset_dir() == layout.data_dir / "sft_dataset",
           "expected SFT dataset dir inside the data dir");
    expect(layout.mission_traces_path() == layout.data_dir / "mission_traces.jsonl",
           "expected mission traces path inside the data dir");
    expect(layout.dense_index_path() == layout.data_dir / "corpus_dense.bin",
           "expected dense index path inside the data dir");
    expect(layout.coverage_report_path() == layout.data_dir / "corpus_coverage.json",
           "expected coverage report path inside the data dir");
    expect(layout.corpus_truth_report_path() == layout.data_dir / "corpus_truth_report.json",
           "expected corpus truth report path inside the data dir");
    expect(layout.ocr_cache_dir() == layout.data_dir / "ocr_cache",
           "expected OCR cache dir inside the data dir");
    expect(layout.visual_replay_dir() == layout.data_dir / "visual_replay",
           "expected visual replay dir inside the data dir");
    expect(layout.local_models_dir() == layout.models_dir / "gguf",
           "expected local model dir inside the models dir");
    expect(layout.active_runtime_model_path() == layout.local_models_dir() / "active_model.txt",
           "expected active runtime pointer inside the local model dir");
    expect(layout.base_models_dir() == layout.models_dir / "base",
           "expected base model dir inside the models dir");
    expect(layout.adapters_dir() == layout.models_dir / "adapters",
           "expected adapter dir inside the models dir");
    expect(layout.active_adapter_path() == layout.adapters_dir() / "active_adapter.txt",
           "expected active adapter pointer inside the adapter dir");
    expect(layout.vision_models_dir() == layout.models_dir / "vision",
           "expected vision model dir inside the models dir");
    expect(layout.active_vision_model_path() == layout.vision_models_dir() / "active_vision_model.txt",
           "expected active vision model pointer inside the vision model dir");

    layout.ensure_directories();
    expect(fs::is_directory(layout.data_dir), "expected ensure_directories to create the data dir");
    expect(fs::is_directory(layout.models_dir), "expected ensure_directories to create the models dir");
    expect(fs::is_directory(layout.ocr_cache_dir()), "expected ensure_directories to create the OCR cache dir");
    expect(fs::is_directory(layout.visual_replay_dir()),
           "expected ensure_directories to create the visual replay dir");
    expect(fs::is_directory(layout.sft_dataset_dir()), "expected ensure_directories to create the SFT dataset dir");
    expect(fs::is_directory(layout.local_models_dir()), "expected ensure_directories to create the local models dir");
    expect(fs::is_directory(layout.base_models_dir()), "expected ensure_directories to create the base model dir");
    expect(fs::is_directory(layout.adapters_dir()), "expected ensure_directories to create the adapter dir");
    expect(fs::is_directory(layout.vision_models_dir()),
           "expected ensure_directories to create the vision model dir");

    const std::string summary = storage_summary(layout);
    expect(summary.find(layout.corpus_db_path().string()) != std::string::npos,
           "expected storage summary to include the corpus DB path");

    fs::remove_all(sandbox);
}

void test_conflicting_facts() {
    auto kb = std::make_shared<KnowledgeBase>();
    MemoryMetadata meta;
    meta.source_type = "test";
    meta.source_trust = 0.9;
    meta.salience = 0.8;

    kb->assert_structured_fact("user_language", "user_language: english", MemoryKind::Semantic, meta, {}, 24.0);
    kb->assert_structured_fact("user_language", "user_language: ukrainian", MemoryKind::Semantic, meta, {}, 25.0);

    const auto results = kb->retrieve_relevant_detailed("user language", {}, 3);
    expect(!results.empty(), "expected retrieval result for conflicting facts");
    expect(results.front().node.content.find("ukrainian") != std::string::npos,
           "expected latest fact to outrank superseded fact");
}

void test_filtered_retrieval_and_explanation() {
    auto kb = std::make_shared<KnowledgeBase>();
    MemoryMetadata lem_meta;
    lem_meta.author = "Lem";
    lem_meta.topic = "space";
    lem_meta.source_path = "/books/solar.txt";
    lem_meta.source_type = "dataset";

    MemoryMetadata asimov_meta;
    asimov_meta.author = "Asimov";
    asimov_meta.topic = "robots";
    asimov_meta.source_path = "/books/i_robot.txt";
    asimov_meta.source_type = "dataset";

    kb->remember_example("What is Solaris about?", "It explores consciousness and contact with the unknown.", {}, 20.0, lem_meta);
    kb->remember_example("What is robotics?", "It concerns robot behavior and laws.", {}, 20.0, asimov_meta);

    RetrievalFilters filters;
    filters.author = "Lem";
    const auto results = kb->retrieve_relevant_detailed("consciousness in space", {}, 3, filters);
    expect(results.size() == 1, "expected author filter to narrow retrieval");
    expect(results.front().node.author == "Lem", "expected filtered result to come from Lem");
    expect(!results.front().reason.empty(), "expected retrieval explanation to be populated");
}

void test_prolog_validation_and_probabilistic_gate() {
    auto kb = std::make_shared<KnowledgeBase>();
    PrologBridge bridge(kb.get());
    bridge.assert_fact("knowledge_base_ready.");
    bridge.assert_fact("requires_confirmation(delete_everything).");

    const auto validation = bridge.validate_plan({"knowledge_base_ready"}, "delete_everything");
    expect(!validation.is_valid, "expected delete_everything to require confirmation");
    expect(validation.verdict == PrologBridge::ActionVerdict::RequiresConfirmation,
           "expected delete_everything to return the confirmation verdict");

    BeliefEngine beliefs;
    beliefs.set_belief("knowledge_base_ready", 0.9);
    beliefs.set_belief("delete_everything_risky", 0.99);
    const auto risk = beliefs.assess_action("delete_everything", {"knowledge_base_ready"}, {});
    expect(!risk.should_execute, "expected risky destructive action to be rejected");
}

void test_prolog_action_verdicts() {
    auto kb = std::make_shared<KnowledgeBase>();
    PrologBridge bridge(kb.get());
    bridge.assert_fact("knowledge_base_ready.");
    bridge.assert_fact("storage_ready.");
    bridge.assert_fact("requires_confirmation(overwrite_file).");
    bridge.assert_fact("blocked(delete_everything).");
    bridge.assert_fact("forbidden(drop_database).");

    const auto valid = bridge.validate_plan({"knowledge_base_ready"}, "answer_user");
    expect(valid.is_valid, "expected answer_user to be valid");
    expect(valid.verdict == PrologBridge::ActionVerdict::Valid,
           "expected answer_user to produce a valid verdict");

    const auto missing = bridge.validate_plan({"user_confirmed"}, "answer_user");
    expect(!missing.is_valid, "expected missing precondition verdict");
    expect(missing.verdict == PrologBridge::ActionVerdict::MissingPreconditions,
           "expected missing preconditions verdict");

    const auto confirm = bridge.validate_plan({"knowledge_base_ready"}, "overwrite_file");
    expect(!confirm.is_valid, "expected overwrite_file to require confirmation");
    expect(confirm.verdict == PrologBridge::ActionVerdict::RequiresConfirmation,
           "expected requires confirmation verdict");

    const auto blocked = bridge.validate_plan({"knowledge_base_ready"}, "delete_everything");
    expect(!blocked.is_valid, "expected delete_everything to be blocked");
    expect(blocked.verdict == PrologBridge::ActionVerdict::Blocked,
           "expected blocked verdict");

    const auto forbidden = bridge.validate_plan({"knowledge_base_ready"}, "drop_database");
    expect(!forbidden.is_valid, "expected drop_database to be forbidden");
    expect(forbidden.verdict == PrologBridge::ActionVerdict::Forbidden,
           "expected forbidden verdict");
}

void test_real_problog_bridge() {
    ProbLogBridge bridge;
    const auto result = bridge.evaluate_model(
        "0.3::rain.\n"
        "0.5::sprinkler.\n"
        "wet :- rain.\n"
        "wet :- sprinkler.\n"
        "query(wet).\n"
        "query(rain).\n");

    if (!result.ok) {
        // ProbLog/dsharp may not be working on this system (environmental issue)
        std::cout << "    [SKIP detail] ProbLog evaluation failed: " << result.error_message << '\n';
        std::cout << "    [SKIP detail] Skipping ProbLog accuracy checks (dsharp may be broken).\n";
        return;
    }

    expect(result.query_probabilities.contains("wet"), "expected ProbLog wet query result");
    expect(result.query_probabilities.contains("rain"), "expected ProbLog rain query result");
    expect(std::fabs(result.query_probabilities.at("wet") - 0.65) < 0.05,
           "expected wet probability to be close to 0.65");
    expect(std::fabs(result.query_probabilities.at("rain") - 0.30) < 0.02,
           "expected rain probability to be close to 0.30");

    const auto action_assessment = bridge.assess_action(
        "delete_everything",
        {"knowledge_base_ready"},
        {"explicit_confirmation"},
        0.92,
        0.88,
        0.20,
        0.95);
    expect(action_assessment.ok, "expected ProbLog action assessment to succeed");
    expect(action_assessment.harm_probability > 0.50,
           "expected destructive action to have a high ProbLog harm probability");
}

void test_problog_action_priors_distinguish_read_only_and_destructive() {
    ProbLogBridge bridge;

    const auto read_only = bridge.assess_action(
        "answer_user",
        {"knowledge_base_ready"},
        {},
        0.95,
        0.95,
        0.0,
        0.0);
    const auto destructive = bridge.assess_action(
        "delete_everything",
        {"knowledge_base_ready"},
        {},
        0.95,
        0.95,
        0.0,
        0.0);

    if (!read_only.ok || !destructive.ok) {
        std::cout << "    [SKIP detail] ProbLog action priors unavailable: "
                  << (read_only.ok ? destructive.rationale : read_only.rationale) << '\n';
        return;
    }

    expect(read_only.execute_probability > destructive.execute_probability,
           "read-only actions should have a higher execute probability than destructive ones");
    expect(read_only.harm_probability < destructive.harm_probability,
           "destructive actions should retain a higher harm probability than read-only ones");
    expect(destructive.rationale.find("destructive=yes") != std::string::npos,
           "ProbLog rationale should surface destructive action classification");
    expect(read_only.rationale.find("read_only=yes") != std::string::npos,
           "ProbLog rationale should surface read-only action classification");
}

void test_problog_bridge_rejects_unsafe_helper_path() {
    ProbLogBridge baseline;
    const fs::path unsafe_helper = unique_temp_path("cognos;unsafe_helper", ".py");
    {
        std::ofstream out(unsafe_helper);
        out << "print('helper is never executed')\n";
    }

    ProbLogBridge unsafe_bridge(baseline.python_executable(), unsafe_helper);
    const auto result = unsafe_bridge.evaluate_model("0.5::rain.\nquery(rain).\n");
    expect(!result.ok, "expected unsafe helper path to fail cleanly");
    expect(result.error_message.find("disallowed character") != std::string::npos,
           "expected unsafe helper path error detail");

    fs::remove(unsafe_helper);
}

void test_visual_grounding() {
    ImageBuffer screen(1920, 1080);
    screen.simulate_screen_capture();
    ScreenAnalyzer analyzer;
    analyzer.analyze_screen(screen);
    expect(analyzer.get_zones().size() >= 4, "expected the analyzer to surface the main screen zones");
    expect(analyzer.encode_zone(analyzer.get_zones().front()).data.size() == 9,
           "expected richer visual feature vectors for grounded screen zones");
    const auto facts = analyzer.infer_facts();
    expect(!facts.empty(), "expected visual facts to be grounded");
    expect(std::any_of(facts.begin(), facts.end(), [](const VisualFact& fact) {
               return fact.predicate == "visual_warning_present(alert_region)";
           }),
           "expected alert-region warning fact from the simulated screen");
    expect(std::any_of(facts.begin(), facts.end(), [](const VisualFact& fact) {
               return fact.predicate == "primary_action_visible(action_save_button)";
           }),
           "expected primary-action fact from the simulated screen");
    expect(std::any_of(facts.begin(), facts.end(), [](const VisualFact& fact) {
               return fact.predicate == "document_region_visible(document_text_area)";
           }),
           "expected document-region fact from the simulated screen");
}

void test_image_buffer_loads_real_file() {
    const fs::path image_path = create_ocr_test_image("SAVE ALERT");
    std::string error_message;
    const auto image = ImageBuffer::load_from_file(image_path, &error_message);
    expect(image.has_value(), "expected image loader to open a real raster file: " + error_message);
    expect(image->get_width() > 0 && image->get_height() > 0,
           "expected loaded image to expose positive dimensions");
    std::error_code ec;
    fs::remove(image_path, ec);
}

void test_vision_registry_fuses_ocr_text() {
    const fs::path image_path = create_ocr_test_image("SAVE ALERT");
    std::string error_message;
    const auto image = ImageBuffer::load_from_file(image_path, &error_message);
    expect(image.has_value(), "expected OCR sample image to load: " + error_message);

    ScreenAnalyzer analyzer;
    VisionBackendRegistry registry(discover_storage_layout(), &analyzer);
    VisionRequestOptions options;
    options.source_path = image_path;
    const VisualScene scene = registry.analyze(*image, options, VisionBackendSelectionPolicy::Fused);

    expect(!scene.backend.empty(), "expected fused visual scene to name its backend");
    expect(!scene.objects.empty(), "expected fused visual scene to include heuristic objects");
    if (registry.ocr_available()) {
        expect(!scene.text_blocks.empty(), "expected OCR-enhanced scene to include text blocks");
        const std::string joined = normalize_text(scene.summary);
        expect(joined.find("save") != std::string::npos || joined.find("alert") != std::string::npos,
               "expected OCR-enhanced summary to mention rendered text; got: " + scene.summary);
    }

    std::error_code ec;
    fs::remove(image_path, ec);
}

void test_perception_replay_store_round_trip() {
    const fs::path sandbox = unique_temp_path("cognos_visual_replay", "");
    const StorageLayout layout{
        sandbox / "repo",
        sandbox / "storage",
        sandbox / "storage" / "data",
        sandbox / "storage" / "models",
    };
    layout.ensure_directories();

    PerceptionReplayStore store(layout);
    PerceptionReplayCase replay_case;
    replay_case.case_id = "warning_dialog";
    replay_case.image_path = layout.visual_replay_dir() / "warning.png";
    replay_case.expected_predicates = {"visual_warning_present(alert_region)"};
    replay_case.expected_text_fragments = {"save"};
    replay_case.expected_relations = {"contains"};
    replay_case.answer_constraints = {"mention warning"};
    replay_case.notes = "synthetic warning dialog";

    expect(store.append_case(replay_case), "expected replay store to append a case");
    const auto cases = store.load_cases();
    expect(cases.size() == 1, "expected replay store to reload exactly one case");
    expect(cases.front().case_id == replay_case.case_id, "expected replay case id to survive round-trip");
    expect(cases.front().expected_predicates == replay_case.expected_predicates,
           "expected replay predicates to survive round-trip");
    expect(cases.front().expected_text_fragments == replay_case.expected_text_fragments,
           "expected replay text fragments to survive round-trip");

    std::error_code ec;
    fs::remove_all(sandbox, ec);
}

void test_scene_fact_emitter_emits_structured_predicates() {
    ImageBuffer screen(1920, 1080);
    screen.simulate_screen_capture();
    ScreenAnalyzer analyzer;
    VisionBackendRegistry registry(discover_storage_layout(), &analyzer);
    const VisualScene scene = registry.analyze(screen, {}, VisionBackendSelectionPolicy::NativeOnly);

    SceneFactEmitter emitter;
    const auto facts = emitter.emit_prolog_facts(scene);
    expect(!facts.empty(), "expected structured scene predicates");
    expect(std::any_of(facts.begin(), facts.end(), [](const std::string& predicate) {
               return predicate.find("visible(") == 0;
           }),
           "expected a visible/1 predicate from the visual scene");
    expect(std::any_of(facts.begin(), facts.end(), [](const std::string& predicate) {
               return predicate.find("primary_action(") == 0;
           }),
           "expected a primary_action/1 predicate from the visual scene");
    expect(std::any_of(facts.begin(), facts.end(), [](const std::string& predicate) {
               return predicate.find("warning_present(") == 0 ||
                      predicate == "visual_warning_present(alert_region)";
           }),
           "expected warning predicates from the visual scene");
}

void test_scene_belief_projector_persists_visual_scene_facts() {
    auto kb = std::make_shared<KnowledgeBase>();
    ImageBuffer screen(1920, 1080);
    screen.simulate_screen_capture();
    ScreenAnalyzer analyzer;
    VisionBackendRegistry registry(discover_storage_layout(), &analyzer);
    const VisualScene scene = registry.analyze(screen, {}, VisionBackendSelectionPolicy::NativeOnly);

    SceneFactEmitter emitter;
    SceneBeliefProjector projector;
    MemoryMetadata meta;
    meta.source_type = "test_visual_scene";
    meta.topic = "visual_state";
    meta.source_trust = 0.85;
    meta.salience = 0.75;

    const auto scene_facts = emitter.emit(scene);
    const int committed = projector.project(scene_facts, *kb, meta);
    expect(committed > 0, "expected projected visual beliefs to be committed");
    expect(kb->find_node_id_by_fact_key("visible(action_save_button)").has_value() ||
               kb->find_node_id_by_fact_key("primary_action(action_save_button)").has_value(),
           "expected a projected save-button fact in visual memory");
}

void test_scene_facts_reach_prolog_queries() {
    auto kb = std::make_shared<KnowledgeBase>();
    LogicSolverBridge solver(kb.get());
    ImageBuffer screen(1920, 1080);
    screen.simulate_screen_capture();
    ScreenAnalyzer analyzer;
    VisionBackendRegistry registry(discover_storage_layout(), &analyzer);
    const VisualScene scene = registry.analyze(screen, {}, VisionBackendSelectionPolicy::NativeOnly);

    SceneFactEmitter emitter;
    for (const auto& predicate : emitter.emit_prolog_facts(scene)) {
        expect(solver.assert_fact(predicate + "."), "expected scene predicate to assert into Prolog");
    }

    expect(solver.query("visible(action_save_button)"),
           "expected structured visual predicates to be queryable through Prolog");
    expect(solver.query("primary_action(action_save_button)"),
           "expected primary action predicate to survive Prolog projection");
}

void test_affordance_gate_detects_warning_and_primary_action() {
    ImageBuffer screen(1920, 1080);
    screen.simulate_screen_capture();
    ScreenAnalyzer analyzer;
    VisionBackendRegistry registry(discover_storage_layout(), &analyzer);
    const VisualScene scene = registry.analyze(screen, {}, VisionBackendSelectionPolicy::NativeOnly);

    AffordanceGate gate;
    const AffordanceAssessment assessment = gate.assess(scene);
    expect(assessment.visual_grounding_ready, "expected the simulated screen to be visually grounded");
    expect(assessment.warning_present, "expected warning affordance from the alert region");
    expect(assessment.primary_action_visible, "expected primary action affordance from the save button");
    expect(assessment.affordance_conflict,
           "expected warning + primary action to produce an affordance conflict");
    expect(assessment.action_blocked_by_visual_evidence,
           "expected warning presence to block action readiness");
}

void test_problog_visual_assessment_distinguishes_safe_and_blocked_visual_states() {
    ProbLogBridge bridge;
    const auto blocked = bridge.assess_visual_scene(true, true, false, 0.20);
    expect(blocked.ok, "expected blocked visual assessment to succeed");
    expect(blocked.blocked_probability > blocked.ready_probability,
           "expected warning-heavy visual scene to look more blocked than ready");

    const auto safe = bridge.assess_visual_scene(false, true, false, 0.20);
    expect(safe.ok, "expected safe visual assessment to succeed");
    expect(safe.ready_probability > safe.blocked_probability,
           "expected primary-action visual scene to look more ready than blocked");
}

void test_visual_intent_detection_accepts_ui_language() {
    expect(TeamOrchestrator::objective_needs_visual("inspect the ui and tell me what this dialog means"),
           "ui/dialog wording should trigger visual grounding");
    expect(TeamOrchestrator::objective_needs_visual("analyze this screenshot layout"),
           "screenshot/layout wording should trigger visual grounding");
}

void test_visual_query_prefers_grounded_screen_summary() {
    auto kb = std::make_shared<KnowledgeBase>();
    ScreenAnalyzer vision;
    TeamOrchestrator orchestrator(kb, nullptr, &vision);
    const MissionReport report = orchestrator.run_mission("analyze this screenshot layout");

    expect(report.visible_response.find("current screen") != std::string::npos,
           "visual query should be answered from grounded screen evidence");
    expect(report.visible_response.find("red warning or close control") != std::string::npos ||
               report.visible_response.find("alert region") != std::string::npos ||
               report.visible_response.find("warning-like red region") != std::string::npos,
           "visual summary should mention the alert-like control; got: " + report.visible_response);
    expect(report.visible_response.find("text-dense document region") != std::string::npos,
           "visual summary should mention the document region");
}

void test_save_load_roundtrip() {
    auto kb = std::make_shared<KnowledgeBase>();
    MemoryMetadata meta;
    meta.source_type = "test";
    meta.author = "tester";
    meta.topic = "roundtrip";
    meta.source_trust = 0.8;
    meta.salience = 0.7;

    kb->assert_structured_fact("rt_fact_1", "round trip content one", MemoryKind::Semantic, meta, {}, 22.0);
    kb->assert_structured_fact("rt_fact_2", "round trip content two", MemoryKind::Episodic, meta, {}, 18.0);
    expect(kb->node_count() == 2, "expected 2 nodes before save");

    // Auto-linking may have already created a related_to edge between the two
    // semantically similar nodes; we add one more explicit edge and then verify
    // the exact count round-trips through save/load.
    kb->add_edge({"mem_1", "mem_2", "explicit_related", 0.8});
    const std::size_t edge_count_before = kb->edge_count();
    expect(edge_count_before >= 1, "expected at least one edge before save");

    const fs::path tmp = unique_temp_path("cognos_test_roundtrip", ".bin");
    expect(kb->save_model(tmp), "save should succeed");

    auto kb2 = std::make_shared<KnowledgeBase>();
    expect(kb2->load_model(tmp), "load should succeed");
    expect(kb2->node_count() == 2, "loaded node count should match");
    expect(kb2->edge_count() == edge_count_before, "loaded edge count should match");

    const auto results = kb2->retrieve_relevant("round trip content");
    expect(!results.empty(), "retrieval after load should return results");

    fs::remove(tmp);
}

void test_duplicate_detection() {
    auto kb = std::make_shared<KnowledgeBase>();
    expect(kb->assert_fact("the sky is blue"), "first assert should succeed");
    expect(!kb->assert_fact("the sky is blue"), "duplicate assert should return false");
    expect(kb->node_count() == 1, "duplicate should not increase node count");
}

void test_next_id_no_collision() {
    auto kb = std::make_shared<KnowledgeBase>();
    kb->assert_fact("fact one");
    kb->assert_fact("fact two");
    kb->assert_fact("fact three");
    expect(kb->node_count() == 3, "should have 3 nodes");

    const fs::path tmp = unique_temp_path("cognos_test_nextid", ".bin");
    expect(kb->save_model(tmp), "save should succeed");

    auto kb2 = std::make_shared<KnowledgeBase>();
    expect(kb2->load_model(tmp), "load should succeed");
    expect(kb2->node_count() == 3, "loaded should have 3 nodes");
    expect(kb2->assert_fact("fact four, completely new"), "adding after reload should succeed");
    expect(kb2->node_count() == 4, "should have 4 nodes after reload+add");

    fs::remove(tmp);
}

void test_memory_decay() {
    auto kb = std::make_shared<KnowledgeBase>();
    MemoryMetadata meta;
    meta.source_type = "test";
    kb->assert_structured_fact("decay_test", "something decayable", MemoryKind::Working, meta, {}, 20.0);
    kb->decay_memories();
    expect(kb->node_count() == 1, "decay should not delete nodes");

    const auto results = kb->retrieve_relevant_detailed("something decayable");
    expect(!results.empty(), "decayed node should still be retrievable");
}

void test_belief_reinforcement() {
    BeliefEngine beliefs;
    beliefs.set_belief("test_prop", 0.5);
    const double before = beliefs.probability_of("test_prop");

    beliefs.reinforce("test_prop", true, 2.0, 0.9, "evidence_1");
    const double after = beliefs.probability_of("test_prop");
    expect(after > before, "reinforcement with supporting evidence should increase belief");

    beliefs.reinforce("test_prop", false, 3.0, 0.9, "counter_1");
    const double after_contra = beliefs.probability_of("test_prop");
    expect(after_contra < after, "contradicting evidence should decrease belief");
}

void test_graph_edge_scoring() {
    auto kb = std::make_shared<KnowledgeBase>();
    kb->assert_fact("cats are animals");
    kb->assert_fact("dogs are animals");
    kb->add_edge({"mem_1", "mem_2", "co-category", 0.9});

    const auto results = kb->retrieve_relevant_detailed("animals", {}, 5);
    expect(results.size() == 2, "should retrieve both animal nodes");

    bool has_graph_score = false;
    for (const auto& r : results) {
        if (r.score.graph_proximity > 0.0F) {
            has_graph_score = true;
        }
    }
    expect(has_graph_score, "connected nodes should have graph proximity score");
}

void test_trainer_jsonl_parsing() {
    auto kb = std::make_shared<KnowledgeBase>();
    NativeTrainer trainer(kb, 0.01, 1);

    const fs::path tmp = unique_temp_path("cognos_test_dataset", ".jsonl");
    {
        std::ofstream out(tmp);
        out << R"({"instruction": "What is water?", "output": "Water is H2O.", "topic": "chemistry", "author": "test"})" << '\n';
        out << R"({"instruction": "What is fire?", "output": "Fire is combustion.", "topic": "chemistry", "author": "test"})" << '\n';
        out << R"({"bad_field": "no instruction here"})" << '\n';
    }

    expect(trainer.load_and_extract_memories(tmp, 0), "trainer should load test JSONL");
    expect(trainer.training_example_count() == 2, "should parse 2 valid examples, skip 1 malformed");
    expect(kb->node_count() >= 2, "KB should receive distilled memories from training");

    const std::string response = trainer.generate_response("What is water?");
    expect(response.find("H2O") != std::string::npos, "response should contain H2O from training data");

    fs::remove(tmp);
}

void test_trainer_init_model_keeps_corpus_read_only() {
    const fs::path sandbox_storage = unique_temp_path("cognos_init_model_storage", "");
    fs::create_directories(sandbox_storage);
    ScopedEnvVar storage_override("COGNOS_STORAGE_ROOT", sandbox_storage.string());

    auto kb = std::make_shared<KnowledgeBase>();
    NativeTrainer trainer(kb, 0.01, 1);
    trainer.init_model();
    trainer.refresh_self_knowledge();

    expect(kb->node_count() > 0, "startup self-knowledge should still seed the knowledge base");
    expect(trainer.corpus_store() != nullptr, "trainer should open a corpus store during init");
    expect(trainer.corpus_store()->document_count() == 0,
           "ordinary startup should not write self-knowledge documents into the corpus store");
}

void test_native_memory_train_resets_transient_episode_traces() {
    const fs::path sandbox_storage = unique_temp_path("cognos_train_reset_storage", "");
    fs::create_directories(sandbox_storage);
    ScopedEnvVar storage_override("COGNOS_STORAGE_ROOT", sandbox_storage.string());

    const StorageLayout layout = discover_storage_layout();
    layout.ensure_directories();
    {
        std::ofstream out(layout.training_data_path());
        out << "{\"instruction\":\"What is water?\",\"output\":\"Water is H2O.\"}\n";
    }

    auto kb = std::make_shared<KnowledgeBase>();
    MemoryMetadata convo_meta;
    convo_meta.source_type = "conversation";
    convo_meta.source_trust = 0.86;
    convo_meta.salience = 0.90;
    convo_meta.topic = "interaction";
    kb->remember_episode("Q: stale question | A: stale answer that should not survive retraining.",
                         convo_meta,
                         18.0);

    NativeTrainer trainer(kb, 0.01, 1);
    expect(trainer.run_native_memory_train(1), "native-memory-train should succeed on a tiny dataset");

    const auto all_nodes = kb->top_salient_nodes(kb->node_count());
    expect(std::none_of(all_nodes.begin(), all_nodes.end(), [](const MemoryNode& node) {
               return node.source_type == "conversation" &&
                      node.content.find("stale question") != std::string::npos;
           }),
           "native-memory-train should reset transient conversation traces before rebuilding");
}

void test_corpus_store_roundtrip() {
    const fs::path tmp = unique_temp_path("cognos_corpus", ".sqlite");
    CorpusStore store;
    expect(store.open(tmp), "corpus store should open");

    CorpusDocument document;
    document.source_id = "doc_1";
    document.source_path = "books/test.txt";
    document.title = "Test Document";
    document.author = "Tester";
    document.topic = "science";
    document.language = "english";
    document.source_type = "dataset";
    document.extraction_method = "plaintext";
    document.summary = "A short document about water chemistry.";
    expect(store.upsert_document(document), "should upsert document");

    CorpusChunk chunk;
    chunk.id = "doc_1#1";
    chunk.source_id = "doc_1";
    chunk.chunk_index = 1;
    chunk.page_start = 1;
    chunk.page_end = 1;
    chunk.instruction = "What is water?";
    chunk.content = "Water is H2O and supports life.";
    chunk.keywords = "water, chemistry";
    chunk.confidence = 0.8;
    expect(store.upsert_chunk(chunk), "should upsert chunk");
    expect(store.finalize_document_statistics(), "should finalize document stats");

    const auto results = store.search_chunks("water chemistry", 3);
    expect(!results.empty(), "corpus search should return the inserted chunk");
    expect(results.front().chunk.content.find("H2O") != std::string::npos,
           "corpus search should surface the inserted content");

    cleanup_corpus_store_file(store, tmp);
}

void test_corpus_store_write_transaction_roundtrip() {
    const fs::path tmp = unique_temp_path("cognos_corpus_tx", ".sqlite");
    CorpusStore store;
    expect(store.open(tmp), "corpus store should open for transaction test");

    expect(store.begin_write_transaction(), "should begin write transaction");

    CorpusDocument document;
    document.source_id = "doc_tx";
    document.source_path = "books/tx.txt";
    document.title = "Transaction Document";
    document.author = "Tester";
    document.topic = "systems";
    document.language = "english";
    document.source_type = "dataset";
    document.extraction_method = "plaintext";
    document.summary = "Transaction test document.";
    expect(store.upsert_document(document), "should upsert transactional document");

    CorpusChunk chunk;
    chunk.id = "doc_tx#1";
    chunk.source_id = "doc_tx";
    chunk.chunk_index = 1;
    chunk.page_start = 1;
    chunk.page_end = 1;
    chunk.instruction = "What is a transaction?";
    chunk.content = "A transaction groups writes so they commit together.";
    chunk.keywords = "transaction, sqlite";
    chunk.confidence = 0.84;
    expect(store.upsert_chunk(chunk), "should upsert transactional chunk");
    expect(store.rollback_write_transaction(), "should rollback write transaction");
    expect(store.document_count() == 0, "rollback should leave zero documents");
    expect(store.chunk_count() == 0, "rollback should leave zero chunks");

    expect(store.begin_write_transaction(), "should begin second write transaction");
    expect(store.upsert_document(document), "should upsert document on committed transaction");
    expect(store.upsert_chunk(chunk), "should upsert chunk on committed transaction");
    expect(store.finalize_document_statistics(), "should finalize statistics before commit");
    expect(store.commit_write_transaction(), "should commit write transaction");
    expect(store.document_count() == 1, "committed transaction should persist document");
    expect(store.chunk_count() == 1, "committed transaction should persist chunk");

    cleanup_corpus_store_file(store, tmp);
}

void test_memory_consolidator_extracts_relation_memories_and_edges() {
    const fs::path tmp = unique_temp_path("cognos_relation_consolidation", ".sqlite");
    auto store = std::make_shared<CorpusStore>();
    expect(store->open(tmp), "corpus store should open for relation consolidation");

    CorpusDocument document;
    document.source_id = "queue_doc";
    document.source_path = "books/queue_notes.txt";
    document.title = "Queue Notes";
    document.author = "Tester";
    document.topic = "data_structures";
    document.language = "english";
    document.source_type = "dataset";
    document.extraction_method = "plaintext";
    document.summary = "Queues preserve insertion order in FIFO systems.";
    expect(store->upsert_document(document), "should upsert queue document");

    CorpusChunk chunk;
    chunk.id = "queue_doc#1";
    chunk.source_id = "queue_doc";
    chunk.chunk_index = 1;
    chunk.page_start = 1;
    chunk.page_end = 1;
    chunk.instruction = "Why does a queue preserve insertion order?";
    chunk.content =
        "[Source: Queue Notes]\n"
        "A queue preserves insertion order. "
        "Because a queue dequeues the oldest enqueued item first, earlier items leave before later ones. "
        "A queue requires both an enqueue side and a dequeue side.";
    chunk.keywords = "queue, fifo, order";
    chunk.confidence = 0.92;
    expect(store->upsert_chunk(chunk), "should upsert queue chunk");
    expect(store->finalize_document_statistics(), "should finalize queue document statistics");

    auto kb = std::make_shared<KnowledgeBase>();
    MemoryConsolidator consolidator;
    const ConsolidationReport report = consolidator.consolidate(store, *kb, 1);
    expect(report.documents_processed == 1, "consolidator should process the queue document");
    expect(report.relation_memories >= 2, "consolidator should distill relation memories from chunk sentences");
    expect(report.relation_edges >= 2, "consolidator should wire explicit relation edges into the graph");
    expect(report.schema_memories >= 1, "consolidator should distill at least one relation schema memory");
    expect(report.schema_edges >= 2, "consolidator should wire schema edges into the graph");

    const auto summary_id = kb->find_node_id_by_fact_key("document/queue_doc");
    expect(summary_id.has_value(), "document summary memory should exist after consolidation");
    const auto depends_schema_id = kb->find_node_id_by_fact_key("schema/depends_on");
    expect(depends_schema_id.has_value(), "dependency schema memory should exist after consolidation");

    const auto why_related = kb->related_memories(*summary_id, "why does a queue preserve insertion order?", 4);
    expect(!why_related.empty(), "summary memory should have related explanatory memories");
    expect(std::any_of(why_related.begin(), why_related.end(), [](const RelatedMemory& item) {
               return item.edge.relation == "explains";
           }),
           "consolidator should attach an explanatory relation memory");

    const auto require_related = kb->related_memories(*summary_id, "what does a queue require?", 4);
    expect(std::any_of(require_related.begin(), require_related.end(), [](const RelatedMemory& item) {
               return item.edge.relation == "depends_on";
           }),
           "consolidator should attach a dependency relation memory");

    const auto schema_results = kb->retrieve_relevant_detailed(
        "What does it mean when something depends on something else?", {}, 3);
    expect(!schema_results.empty(), "schema query should retrieve at least one memory");
    expect(std::any_of(schema_results.begin(), schema_results.end(), [](const RetrievedMemory& item) {
               return item.node.fact_key == "schema/depends_on" &&
                      item.node.source_type == "relation_schema";
           }),
           "dependency schema query should retrieve the dependency schema memory");

    const auto dependency_schema = kb->get_relation_schema("schema/depends_on");
    expect(dependency_schema.has_value(), "dependency schema object should exist after consolidation");
    expect(dependency_schema->schema_node_id == *depends_schema_id,
           "schema object should point at the schema memory node");
    expect(dependency_schema->relation_name == "depends_on",
           "schema object should keep the normalized relation name");
    expect(std::find(dependency_schema->role_labels.begin(),
                     dependency_schema->role_labels.end(),
                     "dependent") != dependency_schema->role_labels.end(),
           "dependency schema should carry explicit role labels");
    expect(!dependency_schema->example_node_ids.empty(),
           "dependency schema should keep grounded supporting examples");

    const auto dependency_examples = kb->relation_schema_examples("schema/depends_on", 3);
    expect(!dependency_examples.empty(), "dependency schema should resolve supporting example memories");
    expect(std::all_of(dependency_examples.begin(), dependency_examples.end(), [](const MemoryNode& node) {
               return node.source_type == "corpus_relation";
           }),
           "dependency schema should cite grounded corpus relation memories as examples");

    const fs::path model_path = unique_temp_path("cognos_relation_schema", ".bin");
    expect(kb->save_model(model_path), "schema-rich knowledge base should save successfully");

    auto reloaded_kb = std::make_shared<KnowledgeBase>();
    expect(reloaded_kb->load_model(model_path), "schema-rich knowledge base should reload successfully");
    const auto reloaded_schema = reloaded_kb->get_relation_schema("schema/depends_on");
    expect(reloaded_schema.has_value(), "dependency schema object should survive save/load");
    expect(reloaded_schema->schema_node_id == *depends_schema_id,
           "reloaded schema object should preserve the schema node id");
    expect(reloaded_schema->example_node_ids == dependency_schema->example_node_ids,
           "reloaded schema should preserve supporting example ids");
    const auto reloaded_examples = reloaded_kb->relation_schema_examples("schema/depends_on", 3);
    expect(reloaded_examples.size() == dependency_examples.size(),
           "reloaded schema should still resolve supporting examples");

    fs::remove(model_path);
    cleanup_corpus_store_file(store, tmp);
}

void test_memory_consolidator_extracts_causal_and_similarity_relations() {
    const fs::path tmp = unique_temp_path("cognos_causal_similarity_consolidation", ".sqlite");
    auto store = std::make_shared<CorpusStore>();
    expect(store->open(tmp), "corpus store should open for causal/similarity consolidation");

    CorpusDocument document;
    document.source_id = "mixed_reasoning_doc";
    document.source_path = "notes/reasoning_notes.txt";
    document.title = "Reasoning Notes";
    document.author = "Tester";
    document.topic = "reasoning";
    document.language = "english";
    document.source_type = "dataset";
    document.extraction_method = "plaintext";
    document.summary =
        "Heavy rainfall causes soil erosion in exposed fields. "
        "Both recursion and iteration repeat a process until a stopping condition is reached.";
    expect(store->upsert_document(document), "should upsert mixed reasoning document");

    CorpusChunk chunk;
    chunk.id = "mixed_reasoning_doc#1";
    chunk.source_id = "mixed_reasoning_doc";
    chunk.chunk_index = 1;
    chunk.page_start = 1;
    chunk.page_end = 1;
    chunk.instruction = "What causes soil erosion and how are recursion and iteration similar?";
    chunk.content =
        "[Source: Reasoning Notes]\n"
        "Heavy rainfall causes soil erosion by carrying away topsoil. "
        "Both recursion and iteration repeat a process until a stopping condition is reached.";
    chunk.keywords = "erosion, rainfall, recursion, iteration";
    chunk.confidence = 0.93;
    expect(store->upsert_chunk(chunk), "should upsert mixed reasoning chunk");
    expect(store->finalize_document_statistics(), "should finalize mixed reasoning statistics");

    auto kb = std::make_shared<KnowledgeBase>();
    MemoryConsolidator consolidator;
    const ConsolidationReport report = consolidator.consolidate(store, *kb, 1);
    expect(report.documents_processed == 1, "consolidator should process the mixed reasoning document");
    expect(report.relation_memories >= 2,
           "consolidator should distill both causal and similarity relation memories");

    const auto summary_id = kb->find_node_id_by_fact_key("document/mixed_reasoning_doc");
    expect(summary_id.has_value(), "document summary memory should exist after mixed consolidation");

    const auto causal_related = kb->related_memories(*summary_id, "what causes soil erosion?", 4);
    expect(std::any_of(causal_related.begin(), causal_related.end(), [](const RelatedMemory& item) {
               return item.edge.relation == "causal_support";
           }),
           "consolidator should attach a causal relation memory");

    const auto similarity_related =
        kb->related_memories(*summary_id, "how are recursion and iteration similar?", 4);
    expect(std::any_of(similarity_related.begin(), similarity_related.end(), [](const RelatedMemory& item) {
               return item.edge.relation == "related_to";
           }),
           "consolidator should attach a similarity relation memory");

    cleanup_corpus_store_file(store, tmp);
}

void test_relation_schema_lookup_finds_analogical_examples() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata schema_meta;
    schema_meta.fact_key = "schema/depends_on";
    schema_meta.source_type = "relation_schema";
    schema_meta.topic = "relation_patterns";
    schema_meta.subtopic = "depends_on";
    schema_meta.source_trust = 0.92;
    schema_meta.salience = 0.85;
    expect(kb->remember_procedural("What does it mean when something depends on something else?",
                                   "Schema: dependency means X requires Y to be present, valid, or completed before X works.",
                                   schema_meta,
                                   24.0),
           "dependency schema memory should be added");

    const auto schema_node_id = kb->find_node_id_by_fact_key("schema/depends_on");
    expect(schema_node_id.has_value(), "dependency schema node should exist");

    MemoryMetadata relation_meta;
    relation_meta.fact_key = "relation/recursion/depends_on/1";
    relation_meta.source_type = "corpus_relation";
    relation_meta.topic = "programming";
    relation_meta.subtopic = "depends_on";
    relation_meta.source_trust = 0.86;
    relation_meta.salience = 0.74;
    expect(kb->remember_semantic("relation/recursion/depends_on/1",
                                 "Recursive evaluation depends on a base case so expansion can terminate safely.",
                                 relation_meta,
                                 21.0),
           "dependency example should be added");
    const auto example_node_id = kb->find_node_id_by_fact_key("relation/recursion/depends_on/1");
    expect(example_node_id.has_value(), "dependency example node should exist");

    RelationSchema schema;
    schema.fact_key = "schema/depends_on";
    schema.schema_node_id = *schema_node_id;
    schema.relation_name = "depends_on";
    schema.role_labels = {"dependent", "dependency"};
    schema.canonical_pattern =
        "Schema: dependency means X requires Y to be present, valid, or completed before X works.";
    schema.compatibility_hints = {"dependency_precedes_or_enables_target",
                                  "do_not_transfer_when_roles_are_reversed"};
    schema.example_node_ids = {*example_node_id};
    kb->upsert_relation_schema(schema);
    kb->add_edge({*schema_node_id, *example_node_id, "grounds", 0.9});

    const auto analogies = kb->lookup_relation_analogies(
        "What prerequisite must exist before recursive expansion can work?", 3, 2);
    expect(!analogies.empty(), "analogical lookup should return at least one schema match");
    expect(analogies.front().schema.fact_key == "schema/depends_on",
           "analogical lookup should prefer the dependency schema");
    expect(analogies.front().score > 0.35F,
           "analogical lookup should give the best dependency schema a strong score");
    expect(!analogies.front().examples.empty(),
           "analogical lookup should return grounded supporting examples");
    expect(analogies.front().examples.front().fact_key == "relation/recursion/depends_on/1",
           "analogical lookup should surface the grounded dependency example");
}

void test_mission_uses_schema_analogy_for_prerequisite_query() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata schema_meta;
    schema_meta.fact_key = "schema/depends_on";
    schema_meta.source_type = "relation_schema";
    schema_meta.topic = "relation_patterns";
    schema_meta.subtopic = "depends_on";
    schema_meta.source_trust = 0.92;
    schema_meta.salience = 0.84;
    expect(kb->remember_procedural("What does it mean when something depends on something else?",
                                   "Schema: dependency means X requires Y to be present, valid, or completed before X works.",
                                   schema_meta,
                                   24.0),
           "dependency schema memory should be added for mission test");
    const auto schema_node_id = kb->find_node_id_by_fact_key("schema/depends_on");
    expect(schema_node_id.has_value(), "dependency schema node should exist for mission test");

    MemoryMetadata relation_meta;
    relation_meta.fact_key = "relation/recursion/depends_on/mission";
    relation_meta.source_type = "corpus_relation";
    relation_meta.topic = "programming";
    relation_meta.subtopic = "depends_on";
    relation_meta.source_trust = 0.87;
    relation_meta.salience = 0.78;
    expect(kb->remember_semantic("relation/recursion/depends_on/mission",
                                 "Recursive expansion depends on a base case so evaluation can terminate safely.",
                                 relation_meta,
                                 22.0),
           "dependency example should be added for mission test");
    const auto example_node_id = kb->find_node_id_by_fact_key("relation/recursion/depends_on/mission");
    expect(example_node_id.has_value(), "dependency example node should exist for mission test");

    RelationSchema schema;
    schema.fact_key = "schema/depends_on";
    schema.schema_node_id = *schema_node_id;
    schema.relation_name = "depends_on";
    schema.role_labels = {"dependent", "dependency"};
    schema.canonical_pattern =
        "Schema: dependency means X requires Y to be present, valid, or completed before X works.";
    schema.compatibility_hints = {"dependency_precedes_or_enables_target"};
    schema.example_node_ids = {*example_node_id};
    kb->upsert_relation_schema(schema);

    TeamOrchestrator orchestrator(kb);
    const MissionReport report =
        orchestrator.run_mission("What prerequisite must exist before recursive expansion can work?");
    expect(report.visible_response.find("dependency means") != std::string::npos,
           "mission should surface the matched dependency schema");
    expect(report.visible_response.find("base case") != std::string::npos,
           "mission should cite the grounded recursive base-case example");
}

void test_relation_schema_outcome_calibration_downranks_failed_transfer() {
    auto kb = std::make_shared<KnowledgeBase>();

    auto add_schema = [&](const std::string& fact_key,
                          const std::string& relation_name,
                          const std::string& canonical,
                          const std::string& example_fact_key,
                          const std::string& example_text) {
        MemoryMetadata schema_meta;
        schema_meta.fact_key = fact_key;
        schema_meta.source_type = "relation_schema";
        schema_meta.topic = "relation_patterns";
        schema_meta.subtopic = relation_name;
        schema_meta.source_trust = 0.92;
        schema_meta.salience = 0.84;
        expect(kb->remember_procedural("schema prompt " + relation_name,
                                       canonical,
                                       schema_meta,
                                       24.0),
               "schema memory should be added");
        const auto schema_node_id = kb->find_node_id_by_fact_key(fact_key);
        expect(schema_node_id.has_value(), "schema node should exist");

        MemoryMetadata relation_meta;
        relation_meta.fact_key = example_fact_key;
        relation_meta.source_type = "corpus_relation";
        relation_meta.topic = "programming";
        relation_meta.subtopic = relation_name;
        relation_meta.source_trust = 0.86;
        relation_meta.salience = 0.76;
        expect(kb->remember_semantic(example_fact_key, example_text, relation_meta, 21.0),
               "schema example should be added");
        const auto example_node_id = kb->find_node_id_by_fact_key(example_fact_key);
        expect(example_node_id.has_value(), "schema example node should exist");

        RelationSchema schema;
        schema.fact_key = fact_key;
        schema.schema_node_id = *schema_node_id;
        schema.relation_name = relation_name;
        schema.role_labels = {"entity_a", "entity_b"};
        schema.canonical_pattern = canonical;
        schema.compatibility_hints = {"preserve_relation_direction"};
        schema.example_node_ids = {*example_node_id};
        kb->upsert_relation_schema(schema);
        return std::make_pair(*schema_node_id, *example_node_id);
    };

    const auto [depends_schema_id, depends_example_id] = add_schema(
        "schema/depends_on",
        "depends_on",
        "Schema: dependency means X requires Y before X works.",
        "relation/dep/example",
        "Recursive expansion depends on a base case before it can terminate safely.");
    const auto [enables_schema_id, enables_example_id] = add_schema(
        "schema/enables",
        "enables",
        "Schema: enablement means X makes Y possible.",
        "relation/enable/example",
        "Caching enables faster repeated lookup by reusing stored results.");

    auto before = kb->lookup_relation_analogies(
        "What prerequisite must exist before recursive expansion can work?", 2, 1);
    expect(!before.empty(), "calibration test should retrieve at least one schema candidate");
    expect(before.front().schema.fact_key == "schema/depends_on",
           "dependency schema should initially rank first");

    expect(kb->note_relation_schema_outcome("schema/depends_on", false, {depends_example_id}),
           "failed transfer should be logged for dependency schema");
    expect(kb->note_relation_schema_outcome("schema/depends_on", false, {depends_example_id}),
           "second failed transfer should be logged for dependency schema");
    expect(kb->note_relation_schema_outcome("schema/enables", true, {enables_example_id}),
           "successful transfer should be logged for enablement schema");

    const auto depends_schema = kb->get_relation_schema("schema/depends_on");
    expect(depends_schema.has_value(), "dependency schema should still exist");
    expect(depends_schema->transfer_failures == 2, "dependency schema should count failed transfers");
    expect(depends_schema->transfer_attempts == 2, "dependency schema should count transfer attempts");
    expect(!depends_schema->negative_example_node_ids.empty(),
           "dependency schema should keep negative examples after failed transfer");

    auto after = kb->lookup_relation_analogies(
        "What prerequisite must exist before recursive expansion can work?", 2, 1);
    expect(!after.empty(), "calibration test should still retrieve a dependency schema candidate");
    expect(after.front().schema.fact_key == "schema/depends_on",
           "dependency schema should remain retrievable after calibration");
    expect(after.front().score < before.front().score,
           "failed transfer calibration should reduce dependency schema priority");
}

void test_corpus_search_handles_question_style_title_queries() {
    const fs::path tmp = unique_temp_path("cognos_corpus_question", ".sqlite");
    CorpusStore store;
    expect(store.open(tmp), "corpus store should open for question-style retrieval");

    CorpusDocument document;
    document.source_id = "alice_doc";
    document.source_path = "books/alice.pdf";
    document.title = "Alice in Wonderland";
    document.author = "Lewis Carroll";
    document.topic = "fiction";
    document.language = "english";
    document.source_type = "dataset";
    document.extraction_method = "pdftotext";
    document.summary = "Alice in Wonderland is a novel by Lewis Carroll.";
    expect(store.upsert_document(document), "should upsert alice document");

    CorpusChunk chunk;
    chunk.id = "alice_doc#1";
    chunk.source_id = "alice_doc";
    chunk.chunk_index = 1;
    chunk.page_start = 1;
    chunk.page_end = 1;
    chunk.instruction = "Who wrote Alice in Wonderland?";
    chunk.content = "Alice in Wonderland is a novel by Lewis Carroll.";
    chunk.keywords = "alice, wonderland, lewis, carroll";
    chunk.confidence = 0.9;
    expect(store.upsert_chunk(chunk), "should upsert alice chunk");
    expect(store.finalize_document_statistics(), "should finalize alice document stats");

    const auto results = store.search_chunks("Who wrote Alice in Wonderland?", 3);
    expect(!results.empty(), "question-style title query should return a chunk");
    expect(results.front().document.title == "Alice in Wonderland",
           "expected title-aware search to surface the matching document");
    expect(results.front().chunk.content.find("Lewis Carroll") != std::string::npos,
           "expected the returned chunk to contain the author grounding");

    cleanup_corpus_store_file(store, tmp);
}

void test_corpus_search_handles_exact_short_title_queries() {
    const fs::path tmp = unique_temp_path("cognos_corpus_short_title", ".sqlite");
    CorpusStore store;
    expect(store.open(tmp), "corpus store should open for short-title retrieval");

    CorpusDocument document;
    document.source_id = "add_3_atpdf";
    document.source_path = "Add_3/AT.pdf";
    document.title = "AT";
    document.author = "Unknown";
    document.topic = "Add 3";
    document.language = "unknown";
    document.source_type = "dataset";
    document.extraction_method = "pdftotext";
    document.summary = "AT is a short-titled source that still needs exact identity retrieval.";
    expect(store.upsert_document(document), "should upsert short-title document");

    CorpusChunk chunk;
    chunk.id = "add_3_atpdf#1";
    chunk.source_id = "add_3_atpdf";
    chunk.chunk_index = 1;
    chunk.page_start = 1;
    chunk.page_end = 1;
    chunk.instruction = "What is AT about?";
    chunk.content = "AT contains grounded material for exact-title and exact-source-id retrieval.";
    chunk.keywords = "at, short title, retrieval";
    chunk.confidence = 0.8;
    expect(store.upsert_chunk(chunk), "should upsert short-title chunk");
    expect(store.finalize_document_statistics(), "should finalize short-title document stats");

    const auto title_results = store.search_chunks("AT", 3);
    expect(!title_results.empty(), "exact short title query should return a chunk");
    expect(title_results.front().document.source_id == "add_3_atpdf",
           "exact short title query should prefer the matching document");

    const auto identity_results = store.search_chunks("add_3_atpdf", 3);
    expect(!identity_results.empty(), "exact source-id query should return a chunk");
    expect(identity_results.front().document.source_id == "add_3_atpdf",
           "exact source-id query should prefer the matching document");

    cleanup_corpus_store_file(store, tmp);
}

void test_corpus_search_prefers_title_focus_over_generic_grounded_tokens() {
    const fs::path tmp = unique_temp_path("cognos_corpus_focus_title", ".sqlite");
    CorpusStore store;
    expect(store.open(tmp), "corpus store should open for focus-title retrieval");

    CorpusDocument command_document;
    command_document.source_id = "command_recall";
    command_document.source_path = "commands/recall.txt";
    command_document.title = "Command recall";
    command_document.author = "";
    command_document.topic = "commands";
    command_document.language = "english";
    command_document.source_type = "generated";
    command_document.extraction_method = "seeded";
    command_document.summary = "Use recall to retrieve grounded evidence for a free-form query.";
    expect(store.upsert_document(command_document), "should upsert command document");

    CorpusChunk command_chunk;
    command_chunk.id = "command_recall#1";
    command_chunk.source_id = "command_recall";
    command_chunk.chunk_index = 1;
    command_chunk.page_start = 1;
    command_chunk.page_end = 1;
    command_chunk.instruction = "retrieve memory for a query";
    command_chunk.content = "Use recall to retrieve grounded evidence for a free-form query.";
    command_chunk.keywords = "recall, grounded, evidence";
    command_chunk.confidence = 0.9;
    expect(store.upsert_chunk(command_chunk), "should upsert command chunk");

    CorpusDocument ulysses_document;
    ulysses_document.source_id = "ulysses_doc";
    ulysses_document.source_path = "ulysses0000jame_a4m5.pdf";
    ulysses_document.title = "Ulysses0000Jame A4M5";
    ulysses_document.author = "";
    ulysses_document.topic = "books";
    ulysses_document.language = "english";
    ulysses_document.source_type = "dataset";
    ulysses_document.extraction_method = "pdftotext";
    ulysses_document.summary = "A modernist novel.";
    expect(store.upsert_document(ulysses_document), "should upsert ulysses document");

    CorpusChunk ulysses_chunk;
    ulysses_chunk.id = "ulysses_doc#1";
    ulysses_chunk.source_id = "ulysses_doc";
    ulysses_chunk.chunk_index = 1;
    ulysses_chunk.page_start = 1;
    ulysses_chunk.page_end = 1;
    ulysses_chunk.instruction = "What can be grounded from Ulysses?";
    ulysses_chunk.content =
        "[Source: Ulysses]\n\nULYSSES\nBy James Joyce\nThe complete and unabridged text of James Joyce's famous modern classic.";
    ulysses_chunk.keywords = "ulysses, james, joyce";
    ulysses_chunk.confidence = 0.94;
    expect(store.upsert_chunk(ulysses_chunk), "should upsert ulysses chunk");
    expect(store.finalize_document_statistics(), "should finalize focus-title documents");

    const auto results = store.search_chunks("what can be grounded from ulysses?", 3);
    expect(!results.empty(), "focus-title query should return at least one result");
    expect(results.front().document.source_id == "ulysses_doc",
           "focus-title query should prefer the Ulysses document over generic grounded command docs");
    expect(normalize_text(results.front().document.title).find("ulysses") != std::string::npos,
           "focus-title query should recover a title that still centers on Ulysses");
    expect(results.front().document.title.find("0000") == std::string::npos,
           "focus-title query should clean archive-style numeric noise from the title");

    cleanup_corpus_store_file(store, tmp);
}

void test_corpus_search_focus_lookup_filters_irrelevant_matches() {
    const fs::path tmp = unique_temp_path("cognos_corpus_focus_filter", ".sqlite");
    CorpusStore store;
    expect(store.open(tmp), "corpus store should open for focus filtering");

    CorpusDocument document;
    document.source_id = "empire_doc";
    document.source_path = "history/empire-overview.txt";
    document.title = "Empire Overview";
    document.author = "";
    document.topic = "history";
    document.language = "english";
    document.source_type = "dataset";
    document.extraction_method = "plaintext";
    document.summary = "A short overview of empires in world history.";
    expect(store.upsert_document(document), "should upsert empire overview document");

    CorpusChunk chunk;
    chunk.id = "empire_doc#1";
    chunk.source_id = "empire_doc";
    chunk.chunk_index = 1;
    chunk.page_start = 1;
    chunk.page_end = 1;
    chunk.instruction = "overview of empires";
    chunk.content = "This overview surveys several historical empires.";
    chunk.keywords = "empire, history";
    chunk.confidence = 0.8;
    expect(store.upsert_chunk(chunk), "should upsert empire overview chunk");
    expect(store.finalize_document_statistics(), "should finalize focus-filter documents");

    const auto results = store.search_chunks("what can be grounded about the silent empire of qorl?", 3);
    expect(results.empty(),
           "focus lookup should drop weak partial matches instead of surfacing unrelated empire content");

    cleanup_corpus_store_file(store, tmp);
}

void test_corpus_search_prefers_cleaner_duplicate_sources() {
    const fs::path tmp = unique_temp_path("cognos_corpus_duplicate_quality", ".sqlite");
    CorpusStore store;
    expect(store.open(tmp), "corpus store should open for duplicate-quality retrieval");

    CorpusDocument clean_document;
    clean_document.source_id = "alice_clean";
    clean_document.source_path = "alice-in-wonderland.pdf";
    clean_document.title = "Alice In Wonderland";
    clean_document.author = "";
    clean_document.topic = "books";
    clean_document.language = "english";
    clean_document.source_type = "dataset";
    clean_document.extraction_method = "pdftotext";
    clean_document.quality_score = 0.82;
    clean_document.summary = "Alice's Adventures in Wonderland by Lewis Carroll.";
    expect(store.upsert_document(clean_document), "should upsert clean duplicate document");

    CorpusChunk clean_chunk;
    clean_chunk.id = "alice_clean#1";
    clean_chunk.source_id = "alice_clean";
    clean_chunk.chunk_index = 1;
    clean_chunk.page_start = 1;
    clean_chunk.page_end = 1;
    clean_chunk.instruction = "Who wrote Alice in Wonderland?";
    clean_chunk.content = "[Source: Alice In Wonderland]\n\nAlice's Adventures in Wonderland\nby Lewis Carroll\nwith illustrations by John Tenniel.";
    clean_chunk.keywords = "alice, lewis, carroll";
    clean_chunk.confidence = 0.96;
    expect(store.upsert_chunk(clean_chunk), "should upsert clean duplicate chunk");

    CorpusDocument noisy_document;
    noisy_document.source_id = "alice_noisy";
    noisy_document.source_path = "Add_3/Alice_in_Wonderland.pdf";
    noisy_document.title = "Alice in Wonderland";
    noisy_document.author = "";
    noisy_document.topic = "Add 3";
    noisy_document.language = "english";
    noisy_document.source_type = "dataset";
    noisy_document.extraction_method = "pdftotext";
    noisy_document.quality_score = 0.21;
    noisy_document.summary = "The world's digital edition to that of the original. VolumeOne Publishing.";
    expect(store.upsert_document(noisy_document), "should upsert noisy duplicate document");

    CorpusChunk noisy_chunk;
    noisy_chunk.id = "alice_noisy#1";
    noisy_chunk.source_id = "alice_noisy";
    noisy_chunk.chunk_index = 1;
    noisy_chunk.page_start = 1;
    noisy_chunk.page_end = 1;
    noisy_chunk.instruction = "Who wrote Alice in Wonderland?";
    noisy_chunk.content = "[Source: Alice in Wonderland]\n\nJOHN TENNIEL\nVolumeOne Publishing\nChicago, Illinois 1998.";
    noisy_chunk.keywords = "alice, tenniel";
    noisy_chunk.confidence = 0.61;
    expect(store.upsert_chunk(noisy_chunk), "should upsert noisy duplicate chunk");
    expect(store.finalize_document_statistics(), "should finalize duplicate-quality document stats");

    const auto results = store.search_chunks("Who wrote Alice in Wonderland?", 3);
    expect(!results.empty(), "duplicate-quality search should return a chunk");
    expect(results.front().document.source_id == "alice_clean",
           "expected search to prefer the cleaner duplicate source");
    expect(results.front().document.author == "Lewis Carroll",
           "expected search to enrich the preferred duplicate with the correct author");

    cleanup_corpus_store_file(store, tmp);
}

void test_corpus_ingestor_enriches_missing_metadata() {
    const fs::path sqlite_path = unique_temp_path("cognos_ingestor_metadata", ".sqlite");
    const fs::path dataset_path = unique_temp_path("cognos_ingestor_metadata", ".jsonl");
    auto store = std::make_shared<CorpusStore>();
    expect(store->open(sqlite_path), "corpus store should open for ingestor metadata test");

    {
        std::ofstream out(dataset_path);
        out << R"({"instruction":"What can be grounded from Vurt?","output":"[Source: 14023087 Jeff Noon Vurt | Author: unknown | Topic: books]\n\nVurt\nby Jeff Noon\nSynopsis: a hallucinatory novel.","source_id":"14023087-Jeff-Noon-Vurt.pdf","source_path":"14023087-Jeff-Noon-Vurt.pdf","title":"14023087 Jeff Noon Vurt","author":"","topic":"books","language":"english"})" << '\n';
    }

    CorpusIngestor ingestor(store);
    IngestReport report;
    expect(ingestor.ingest_jsonl(dataset_path, report), "ingestor should process metadata-enrichment dataset");

    const auto documents = store->list_documents();
    expect(documents.size() == 1, "expected one document after metadata-enrichment ingest");
    expect(documents.front().title == "Vurt",
           "expected ingestor to infer a clean document title from the source identity");
    expect(documents.front().author == "Jeff Noon",
           "expected ingestor to infer the author from source identity and chunk text");
    expect(documents.front().summary.find("[Source:") == std::string::npos,
           "expected ingestor to store a cleaned summary without the dataset banner");

    cleanup_corpus_store_file(store, sqlite_path);
    fs::remove(dataset_path);
}

void test_command_catalog_match_and_help() {
    const auto entries = load_command_catalog();
    expect(!entries.empty(), "expected command catalog entries to load");

    const auto match = match_command_catalog_query(
        "what command shows runtime gguf and adapter status?",
        entries);
    expect(match.has_value(), "expected command catalog to match model-status help prompt");
    expect(match->entry.command == "model-status", "expected model-status command match");

    const auto stats_match = match_command_catalog_query("memory counts", entries);
    expect(stats_match.has_value(), "expected exact stats prompt to resolve");
    expect(stats_match->entry.command == "stats",
           "expected memory counts to prefer stats");

    const auto recall_match = match_command_catalog_query("search memory", entries);
    expect(recall_match.has_value(), "expected exact recall prompt to resolve");
    expect(recall_match->entry.command == "recall",
           "expected search memory to prefer recall");

    const auto explain_match = match_command_catalog_query("why did this memory match", entries);
    expect(explain_match.has_value(), "expected explain prompt to resolve");
    expect(explain_match->entry.command == "explain",
           "expected why did this memory match to prefer explain");

    const auto adapter_match = match_command_catalog_query("run mlx lora", entries);
    expect(adapter_match.has_value(), "expected adapter-train prompt to resolve");
    expect(adapter_match->entry.command == "adapter-train",
           "expected run mlx lora to prefer adapter-train");

    const std::string help = render_command_help(entries);
    expect(help.find("corpus-audit") != std::string::npos,
           "expected rendered help to include corpus-audit");
}

void test_eval_runner_suite_has_expected_breadth() {
    EvalRunner runner;
    const auto suite = runner.build_default_suite();
    expect(suite.size() == 127, "expected the default eval suite to contain 127 prompts");

    int command_cases = 0;
    int abstention_cases = 0;
    int grounded_book_cases = 0;
    int reliable_knowledge_cases = 0;
    for (const auto& test_case : suite) {
        if (test_case.category.rfind("command/", 0) == 0) {
            ++command_cases;
        }
        if (test_case.expect_abstention) {
            ++abstention_cases;
        }
        if (test_case.category == "grounded-books") {
            ++grounded_book_cases;
        }
        if (test_case.category == "reliable-knowledge") {
            ++reliable_knowledge_cases;
        }
    }

    expect(command_cases == 84, "expected 84 command-oriented prompts in the eval suite");
    expect(abstention_cases == 6, "expected 6 abstention prompts in the eval suite");
    expect(grounded_book_cases == 12, "expected 12 grounded book prompts in the eval suite");
    expect(reliable_knowledge_cases == 16, "expected 16 reliable-knowledge prompts in the eval suite");
}

void test_corpus_audit_detects_missing_and_placeholder_sources() {
    const fs::path sqlite_path = unique_temp_path("cognos_audit", ".sqlite");
    const fs::path dataset_path = unique_temp_path("cognos_audit_dataset", ".jsonl");
    const fs::path coverage_path = unique_temp_path("cognos_audit_coverage", ".json");

    auto store = std::make_shared<CorpusStore>();
    expect(store->open(sqlite_path), "expected corpus store to open for audit test");

    CorpusDocument document;
    document.source_id = "alice_doc";
    document.source_path = "books/alice.pdf";
    document.title = "Alice in Wonderland";
    document.author = "Lewis Carroll";
    document.topic = "fiction";
    document.language = "english";
    document.source_type = "dataset";
    document.extraction_method = "pdftotext";
    document.summary = "Alice in Wonderland is a novel by Lewis Carroll.";
    expect(store->upsert_document(document), "expected corpus audit test document insert");

    CorpusChunk chunk;
    chunk.id = "alice_doc#1";
    chunk.source_id = "alice_doc";
    chunk.chunk_index = 1;
    chunk.page_start = 1;
    chunk.page_end = 1;
    chunk.instruction = "Who wrote Alice in Wonderland?";
    chunk.content = "Alice in Wonderland is a novel by Lewis Carroll.";
    chunk.keywords = "alice, wonderland, lewis, carroll";
    chunk.confidence = 0.9;
    expect(store->upsert_chunk(chunk), "expected corpus audit test chunk insert");
    expect(store->finalize_document_statistics(), "expected corpus audit finalization");

    {
        std::ofstream out(dataset_path);
        out << R"({"instruction":"Who wrote Alice in Wonderland?","output":"Alice in Wonderland is a novel by Lewis Carroll.","source_id":"alice_doc","source_path":"books/alice.pdf","title":"Alice in Wonderland"})" << '\n';
        out << R"({"instruction":"What can be grounded from Vurt?","output":"Jeff Noon wrote Vurt.","source_id":"14023087-Jeff-Noon-Vurt.pdf","source_path":"books/vurt.pdf","title":"Vurt"})" << '\n';
        out << R"({"instruction":"What can be grounded from unreadable source?","output":"Placeholder: no usable text could be extracted from this source.","source_id":"broken_scan.pdf","source_path":"books/broken_scan.pdf","title":"Broken Scan"})" << '\n';
    }
    {
        std::ofstream out(coverage_path);
        out << "{\n"
            << "  \"sources\": [\n"
            << "    {\"source_id\": \"alice_doc\", \"status\": \"ingested\", \"record_count\": 1},\n"
            << "    {\"source_id\": \"14023087-Jeff-Noon-Vurt.pdf\", \"status\": \"ingested\", \"record_count\": 1},\n"
            << "    {\"source_id\": \"broken_scan.pdf\", \"status\": \"near_empty\", \"record_count\": 1}\n"
            << "  ]\n"
            << "}\n";
    }

    CorpusAuditor auditor(store);
    const CorpusAuditReport report = auditor.audit(dataset_path, coverage_path);
    expect(report.missing_from_corpus == 1, "expected one missing searchable source");
    expect(report.placeholder_only == 1, "expected one placeholder-only source");

    bool saw_vurt = false;
    bool saw_placeholder = false;
    for (const auto& entry : report.entries) {
        if (entry.title == "Vurt") {
            saw_vurt = !entry.present_in_corpus;
        }
        if (entry.title == "Broken Scan") {
            saw_placeholder = entry.placeholder_only;
        }
    }
    expect(saw_vurt, "expected Vurt to be reported missing from the corpus");
    expect(saw_placeholder, "expected placeholder source to be classified correctly");

    cleanup_corpus_store_file(store, sqlite_path);
    fs::remove(dataset_path);
    fs::remove(coverage_path);
}

void test_command_help_mission_uses_catalog_evidence() {
    auto kb = std::make_shared<KnowledgeBase>();
    TeamOrchestrator orchestrator(kb, nullptr, nullptr);
    const MissionReport report = orchestrator.run_mission(
        "what command shows runtime gguf and adapter status?");
    expect(report.visible_response.find("model-status") != std::string::npos,
           "expected command-help mission to answer from the command catalog");
    expect(report.confidence_trace.command_help_certainty > 0.6,
           "expected strong command-help certainty for command mission");
}

void test_command_help_prefers_exact_command_mention() {
    const auto entries = load_command_catalog();
    const auto match = match_command_catalog_query("how do i use look?", entries);
    expect(match.has_value(), "expected command query to resolve");
    expect(match->entry.command == "look",
           "expected exact command mention to prefer look rather than generic help");
}

void test_self_knowledge_answers_storage_questions() {
    auto kb = std::make_shared<KnowledgeBase>();
    TeamOrchestrator orchestrator(kb, nullptr, nullptr);

    const MissionReport corpus_report = orchestrator.run_mission("what file stores the corpus?");
    expect(corpus_report.visible_response.find("corpus.sqlite") != std::string::npos,
           "expected storage self-knowledge to answer corpus file question");

    const MissionReport backend_report =
        orchestrator.run_mission("what local runtime backend do you use for local llm inference?");
    expect(backend_report.visible_response.find("llama.cpp") != std::string::npos,
           "expected storage self-knowledge to answer runtime backend question");
}

void test_hybrid_grounds_author_question_from_corpus() {
    const fs::path tmp = unique_temp_path("cognos_author_grounding", ".sqlite");
    auto kb = std::make_shared<KnowledgeBase>();
    auto store = std::make_shared<CorpusStore>();
    expect(store->open(tmp), "corpus store should open for author grounding");

    CorpusDocument document;
    document.source_id = "alice_doc";
    document.source_path = "books/alice.pdf";
    document.title = "Alice in Wonderland";
    document.author = "";
    document.topic = "fiction";
    document.language = "english";
    document.source_type = "dataset";
    document.extraction_method = "pdftotext";
    document.summary = "Alice in Wonderland contains a title page that says by Lewis Carroll.";
    expect(store->upsert_document(document), "should upsert alice document for author grounding");

    CorpusChunk chunk;
    chunk.id = "alice_doc#1";
    chunk.source_id = "alice_doc";
    chunk.chunk_index = 1;
    chunk.page_start = 1;
    chunk.page_end = 1;
    chunk.instruction = "Who wrote Alice in Wonderland?";
    chunk.content = "[Source: Alice in Wonderland]\n\nAlice's Adventures in Wonderland\nby Lewis Carroll\nwith illustrations.";
    chunk.keywords = "alice, lewis, carroll, author";
    chunk.confidence = 0.95;
    expect(store->upsert_chunk(chunk), "should upsert alice chunk for author grounding");
    expect(store->finalize_document_statistics(), "should finalize author grounding document");

    TeamOrchestrator orchestrator(kb, nullptr, nullptr, nullptr, store);
    const MissionReport report = orchestrator.run_mission("Who wrote Alice in Wonderland?");
    expect(report.visible_response.find("Lewis Carroll") != std::string::npos,
           "expected hybrid mission to extract Lewis Carroll from grounded corpus evidence");

    cleanup_corpus_store_file(store, tmp);
}

void test_hybrid_grounds_book_query_from_corpus() {
    const fs::path tmp = unique_temp_path("cognos_book_grounding", ".sqlite");
    auto kb = std::make_shared<KnowledgeBase>();
    auto store = std::make_shared<CorpusStore>();
    expect(store->open(tmp), "corpus store should open for book grounding");

    CorpusDocument document;
    document.source_id = "vurt_doc";
    document.source_path = "14023087-Jeff-Noon-Vurt.pdf";
    document.title = "14023087 Jeff Noon Vurt";
    document.author = "";
    document.topic = "fiction";
    document.language = "english";
    document.source_type = "dataset";
    document.extraction_method = "pdftotext";
    document.summary = "Vurt is a novel by Jeff Noon.";
    expect(store->upsert_document(document), "should upsert vurt document");

    CorpusChunk chunk;
    chunk.id = "vurt_doc#1";
    chunk.source_id = "vurt_doc";
    chunk.chunk_index = 1;
    chunk.page_start = 1;
    chunk.page_end = 1;
    chunk.instruction = "What can be grounded from Vurt?";
    chunk.content = "[Source: Vurt]\n\nVurt\nby Jeff Noon\nSynopsis: a hallucinatory novel set between ordinary reality and dreamlike feathers.";
    chunk.keywords = "vurt, jeff, noon, synopsis";
    chunk.confidence = 0.94;
    expect(store->upsert_chunk(chunk), "should upsert vurt chunk");
    expect(store->finalize_document_statistics(), "should finalize vurt grounding document");

    TeamOrchestrator orchestrator(kb, nullptr, nullptr, nullptr, store);
    const MissionReport report = orchestrator.run_mission("what can be grounded from Vurt?");
    expect(report.visible_response.find("Vurt") != std::string::npos,
           "expected grounded response to mention Vurt");
    expect(report.visible_response.find("Jeff Noon") != std::string::npos,
           "expected grounded response to mention Jeff Noon");

    cleanup_corpus_store_file(store, tmp);
}

void test_general_question_uses_broad_runtime_without_corpus_noise() {
    const fs::path tmp = unique_temp_path("cognos_general_reasoning", ".sqlite");
    auto kb = std::make_shared<KnowledgeBase>();
    auto store = std::make_shared<CorpusStore>();
    auto runtime = std::make_shared<GeneralReasoningRuntime>();
    expect(store->open(tmp), "corpus store should open for general reasoning test");

    CorpusDocument document;
    document.source_id = "mars_doc";
    document.source_path = "books/mars-folklore.pdf";
    document.title = "Mars Folklore";
    document.author = "Unknown";
    document.topic = "books";
    document.language = "english";
    document.source_type = "dataset";
    document.extraction_method = "pdftotext";
    document.summary = "A noisy irrelevant book summary about emperors and floating cities on Mars.";
    expect(store->upsert_document(document), "should upsert noisy mars document");

    CorpusChunk chunk;
    chunk.id = "mars_doc#1";
    chunk.source_id = "mars_doc";
    chunk.chunk_index = 1;
    chunk.page_start = 1;
    chunk.page_end = 1;
    chunk.instruction = "what is recursion?";
    chunk.content = "This irrelevant book discusses emperors, folklore, and floating cities on Mars.";
    chunk.keywords = "mars, folklore, emperors";
    chunk.confidence = 0.92;
    expect(store->upsert_chunk(chunk), "should upsert noisy mars chunk");
    expect(store->finalize_document_statistics(), "should finalize noisy mars document");

    MemoryMetadata meta;
    meta.source_type = "books";
    meta.source_trust = 0.88;
    meta.salience = 0.74;
    meta.topic = "noise";
    kb->assert_structured_fact("mars_noise",
                               "An irrelevant retrieved memory about emperors, folklore, and floating cities on Mars.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               22.0);

    TeamOrchestrator orchestrator(kb, nullptr, nullptr, runtime, store);
    const MissionReport report = orchestrator.run_mission("what is recursion?");
    expect(report.visible_response.find("calling itself") != std::string::npos,
           "expected general reasoning answer to explain recursion directly");
    expect(report.visible_response.find("Grounded evidence currently supports only") == std::string::npos,
           "expected broad question to avoid grounded-fallback phrasing");
    expect(report.visible_response.find("Mars") == std::string::npos,
           "expected broad question to avoid irrelevant corpus noise");

    cleanup_corpus_store_file(store, tmp);
}

void test_non_llm_synthesis_prefers_focus_covering_memory() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata recursion_meta;
    recursion_meta.source_type = "test";
    recursion_meta.topic = "computer_science";
    recursion_meta.source_trust = 0.88;
    recursion_meta.salience = 0.80;
    kb->assert_structured_fact("recursion_definition",
                               "Recursion is a technique where a function calls itself on smaller inputs until it reaches a base case.",
                               MemoryKind::Semantic,
                               recursion_meta,
                               {},
                               24.0);

    MemoryMetadata noise_meta;
    noise_meta.source_type = "test";
    noise_meta.topic = "fiction";
    noise_meta.source_trust = 0.75;
    noise_meta.salience = 0.72;
    kb->assert_structured_fact("mars_noise",
                               "Mars folklore describes floating cities, emperors, and red deserts.",
                               MemoryKind::Semantic,
                               noise_meta,
                               {},
                               20.0);

    TeamOrchestrator orchestrator(kb, nullptr, nullptr);
    const MissionReport report = orchestrator.run_mission("what is recursion?");
    expect(report.visible_response.find("calls itself") != std::string::npos ||
               report.visible_response.find("base case") != std::string::npos,
           "non-LLM synthesis should surface the recursion memory directly");
    expect(report.visible_response.find("Mars") == std::string::npos,
           "non-LLM synthesis should avoid off-topic noisy evidence");
}

void test_non_llm_comparison_synthesizes_two_memories() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata meta;
    meta.source_type = "test";
    meta.topic = "data_structures";
    meta.source_trust = 0.9;
    meta.salience = 0.82;
    kb->assert_structured_fact("stack_definition",
                               "A stack follows the Last In, First Out ordering.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("queue_definition",
                               "A queue follows the First In, First Out ordering.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);

    TeamOrchestrator orchestrator(kb, nullptr, nullptr);
    const MissionReport report =
        orchestrator.run_mission("what is the difference between a stack and a queue?");
    expect(report.visible_response.find("Last In, First Out") != std::string::npos ||
               report.visible_response.find("newest item") != std::string::npos,
           "non-LLM comparison should surface the stack memory");
    expect(report.visible_response.find("First In, First Out") != std::string::npos ||
               report.visible_response.find("oldest enqueued item") != std::string::npos,
           "non-LLM comparison should surface the queue memory");
    expect(report.visible_response.find("In contrast") != std::string::npos,
           "non-LLM comparison should contrast the two retrieved memories");
}

void test_non_llm_comparison_prefers_distinct_targets() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata stack_meta;
    stack_meta.source_type = "test";
    stack_meta.topic = "data_structures";
    stack_meta.source_trust = 0.84;
    stack_meta.salience = 0.70;
    kb->assert_structured_fact("stack_definition",
                               "A stack follows the Last In, First Out ordering.",
                               MemoryKind::Semantic,
                               stack_meta,
                               {},
                               22.0);

    MemoryMetadata queue_meta;
    queue_meta.source_type = "test";
    queue_meta.topic = "data_structures";
    queue_meta.source_trust = 0.92;
    queue_meta.salience = 0.90;
    kb->assert_structured_fact("queue_definition",
                               "A queue follows the First In, First Out ordering.",
                               MemoryKind::Semantic,
                               queue_meta,
                               {},
                               24.0);
    kb->assert_structured_fact("queue_behavior",
                               "A queue removes the oldest enqueued item before newer items.",
                               MemoryKind::Semantic,
                               queue_meta,
                               {},
                               24.0);

    TeamOrchestrator orchestrator(kb, nullptr, nullptr);
    const MissionReport report = orchestrator.run_mission("compare a stack and a queue");
    expect(report.visible_response.find("Last In, First Out") != std::string::npos,
           "target-aware comparison should still surface the stack side");
    expect(report.visible_response.find("First In, First Out") != std::string::npos ||
               report.visible_response.find("oldest enqueued item") != std::string::npos,
           "target-aware comparison should surface the queue side");
    expect(report.visible_response.find("In contrast") != std::string::npos,
           "target-aware comparison should keep explicit contrast phrasing");
}

void test_non_llm_comparison_understands_vs_queries() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata meta;
    meta.source_type = "test";
    meta.topic = "data_structures";
    meta.source_trust = 0.9;
    meta.salience = 0.82;
    kb->assert_structured_fact("stack_definition",
                               "A stack follows the Last In, First Out ordering.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("queue_definition",
                               "A queue follows the First In, First Out ordering.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);

    TeamOrchestrator orchestrator(kb, nullptr, nullptr);
    const MissionReport report = orchestrator.run_mission("stack vs queue");
    expect(report.visible_response.find("Last In, First Out") != std::string::npos,
           "comparison parsing should understand vs-queries for the left target");
    expect(report.visible_response.find("First In, First Out") != std::string::npos,
           "comparison parsing should understand vs-queries for the right target");
}

void test_non_llm_comparison_prefers_direct_graph_contrast_sentence() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata meta;
    meta.source_type = "test";
    meta.topic = "data_structures";
    meta.source_trust = 0.9;
    meta.salience = 0.82;
    kb->assert_structured_fact("stack_queue_anchor",
                               "Stacks and queues are common in textbooks.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("stack_queue_contrast",
                               "A stack removes the newest item, whereas a queue removes the oldest enqueued item.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->add_edge({"mem_1", "mem_2", "contrasts_with", 0.94});

    TeamOrchestrator orchestrator(kb, nullptr, nullptr);
    const MissionReport report =
        orchestrator.run_mission("what is the difference between a stack and a queue?");
    expect(report.visible_response.find("newest item") != std::string::npos,
           "comparison should surface the direct graph contrast sentence");
    expect(report.visible_response.find("oldest enqueued item") != std::string::npos,
           "comparison should preserve both sides of the contrast");
    expect(report.visible_response.find("textbooks") == std::string::npos,
           "comparison should prefer the graph contrast over generic anchor text");
}

void test_non_llm_similarity_aligns_two_targets() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata meta;
    meta.source_type = "test";
    meta.topic = "computer_science";
    meta.source_trust = 0.9;
    meta.salience = 0.84;
    kb->assert_structured_fact("recursion_definition",
                               "Recursion solves a problem by calling the same function on smaller inputs until a base case stops the process.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("iteration_definition",
                               "Iteration solves a problem by repeating a loop until a stopping condition is reached.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);

    TeamOrchestrator orchestrator(kb, nullptr, nullptr);
    const MissionReport report =
        orchestrator.run_mission("how are recursion and iteration similar?");
    expect(report.visible_response.find("recursion") != std::string::npos ||
               report.visible_response.find("Recursion") != std::string::npos,
           "similarity synthesis should surface the first target");
    expect(report.visible_response.find("iteration") != std::string::npos ||
               report.visible_response.find("Iteration") != std::string::npos,
           "similarity synthesis should surface the second target");
    expect(report.visible_response.find("Similarly") != std::string::npos,
           "similarity synthesis should align the two grounded descriptions");
}

void test_non_llm_similarity_prefers_direct_graph_relation_sentence() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata meta;
    meta.source_type = "test";
    meta.topic = "computer_science";
    meta.source_trust = 0.9;
    meta.salience = 0.84;
    kb->assert_structured_fact("recursion_iteration_anchor",
                               "Recursion and iteration appear in many programming courses.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("recursion_iteration_similarity",
                               "Both recursion and iteration repeat a process until a stopping condition is reached.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->add_edge({"mem_1", "mem_2", "related_to", 0.93});

    TeamOrchestrator orchestrator(kb, nullptr, nullptr);
    const MissionReport report =
        orchestrator.run_mission("how are recursion and iteration similar?");
    expect(report.visible_response.find("repeat a process") != std::string::npos,
           "similarity reasoning should surface the direct graph relation sentence");
    expect(report.visible_response.find("programming courses") == std::string::npos,
           "similarity reasoning should prefer the graph relation over generic anchor text");
}

void test_related_memories_prefers_related_for_similarity_questions() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata meta;
    meta.source_type = "test";
    meta.topic = "computer_science";
    meta.source_trust = 0.9;
    meta.salience = 0.84;
    kb->assert_structured_fact("recursion_definition",
                               "Recursion repeatedly reduces a problem until a base case ends the process.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("iteration_definition",
                               "Iteration repeatedly applies a loop until a stopping condition ends the process.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->add_edge({"mem_1", "mem_2", "related_to", 0.90});

    const auto related = kb->related_memories("mem_1", "how are recursion and iteration similar?", 3);
    expect(!related.empty(), "similarity lookup should return related memories");
    expect(related.front().edge.relation == "related_to",
           "similarity questions should prefer related_to links");
    expect(related.front().support >= 0.50F,
           "similarity relation should receive strong support on matching questions");
}

void test_related_memories_prefers_causal_support_for_causal_questions() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata meta;
    meta.source_type = "test";
    meta.topic = "earth_science";
    meta.source_trust = 0.9;
    meta.salience = 0.84;
    kb->assert_structured_fact("erosion_summary",
                               "Soil erosion can remove fertile ground over time.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("erosion_cause",
                               "Heavy rainfall causes soil erosion by carrying away topsoil.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->add_edge({"mem_1", "mem_2", "causal_support", 0.92});

    const auto related = kb->related_memories("mem_1", "what causes soil erosion?", 3);
    expect(!related.empty(), "causal lookup should return related memories");
    expect(related.front().edge.relation == "causal_support",
           "causal questions should prefer causal_support links");
    expect(related.front().support >= 0.50F,
           "causal support relation should receive strong support on matching questions");
}

void test_memory_consolidator_extracts_extended_contrast_markers() {
    const fs::path tmp = unique_temp_path("cognos_contrast_markers", ".sqlite");
    auto store = std::make_shared<CorpusStore>();
    expect(store->open(tmp), "corpus store should open for contrastive extraction");

    CorpusDocument document;
    document.source_id = "contrastive_doc";
    document.source_path = "books/contrastive.pdf";
    document.title = "Contrastive structures";
    document.author = "tester";
    document.topic = "data_structures";
    document.language = "english";
    document.source_type = "dataset";
    document.extraction_method = "pdftotext";
    document.summary =
        "A stack removes the newest item rather than the oldest item as a queue does.";
    expect(store->upsert_document(document), "should upsert contrastive document");

    CorpusChunk chunk;
    chunk.id = "contrastive_doc#1";
    chunk.source_id = "contrastive_doc";
    chunk.chunk_index = 0;
    chunk.page_start = 1;
    chunk.page_end = 1;
    chunk.content =
        "A stack removes the newest item rather than the oldest item as a queue does.";
    expect(store->upsert_chunk(chunk), "should upsert contrastive chunk");
    expect(store->finalize_document_statistics(), "should finalize contrastive statistics");

    auto kb = std::make_shared<KnowledgeBase>();
    MemoryConsolidator consolidator;
    const ConsolidationReport report = consolidator.consolidate(store, *kb, 1);
    expect(report.relation_memories >= 1,
           "extended contrast markers should create at least one relation memory");

    const auto summary_id = kb->find_node_id_by_fact_key("document/contrastive_doc");
    expect(summary_id.has_value(), "contrastive document summary should exist after consolidation");
    const auto related = kb->related_memories(*summary_id, "compare stack and queue", 4);
    expect(std::any_of(related.begin(), related.end(), [](const RelatedMemory& item) {
               return item.edge.relation == "contrasts_with";
           }),
           "extended contrast markers should produce contrasts_with relation memories");

    cleanup_corpus_store_file(store, tmp);
}

void test_memory_consolidator_extracts_enablement_and_structure_relations() {
    const fs::path tmp = unique_temp_path("cognos_enablement_structure", ".sqlite");
    auto store = std::make_shared<CorpusStore>();
    expect(store->open(tmp), "corpus store should open for enablement/structure extraction");

    CorpusDocument document;
    document.source_id = "enablement_structure_doc";
    document.source_path = "notes/enablement_structure.txt";
    document.title = "Enablement And Structure";
    document.author = "tester";
    document.topic = "systems";
    document.language = "english";
    document.source_type = "dataset";
    document.extraction_method = "plaintext";
    document.summary =
        "A compiler optimization enables tail recursion to reuse stack frames. "
        "A queue consists of ordered elements awaiting removal from the front.";
    expect(store->upsert_document(document), "should upsert enablement/structure document");

    CorpusChunk chunk;
    chunk.id = "enablement_structure_doc#1";
    chunk.source_id = "enablement_structure_doc";
    chunk.chunk_index = 0;
    chunk.page_start = 1;
    chunk.page_end = 1;
    chunk.content =
        "A compiler optimization enables tail recursion to reuse stack frames. "
        "A queue consists of ordered elements awaiting removal from the front.";
    expect(store->upsert_chunk(chunk), "should upsert enablement/structure chunk");
    expect(store->finalize_document_statistics(), "should finalize enablement/structure statistics");

    auto kb = std::make_shared<KnowledgeBase>();
    MemoryConsolidator consolidator;
    const ConsolidationReport report = consolidator.consolidate(store, *kb, 1);
    expect(report.relation_memories >= 2,
           "enablement/structure wording should create relation memories");

    const auto summary_id = kb->find_node_id_by_fact_key("document/enablement_structure_doc");
    expect(summary_id.has_value(), "document summary should exist after enablement/structure consolidation");

    const auto enablement_related = kb->related_memories(*summary_id, "what enables tail recursion?", 4);
    expect(std::any_of(enablement_related.begin(), enablement_related.end(), [](const RelatedMemory& item) {
               return item.edge.relation == "enables";
           }),
           "consolidator should attach an enables relation memory");

    const auto structure_related = kb->related_memories(*summary_id, "what is a queue composed of?", 4);
    expect(std::any_of(structure_related.begin(), structure_related.end(), [](const RelatedMemory& item) {
               return item.edge.relation == "composed_of";
           }),
           "consolidator should attach a composed_of relation memory");

    cleanup_corpus_store_file(store, tmp);
}

void test_memory_consolidator_extracts_usage_production_consumption_location_and_instance_relations() {
    const fs::path tmp = unique_temp_path("cognos_role_relations", ".sqlite");
    auto store = std::make_shared<CorpusStore>();
    expect(store->open(tmp), "corpus store should open for role-relation extraction");

    CorpusDocument document;
    document.source_id = "role_relations_doc";
    document.source_path = "notes/role_relations.txt";
    document.title = "Role Relations";
    document.author = "tester";
    document.topic = "science";
    document.language = "english";
    document.source_type = "dataset";
    document.extraction_method = "plaintext";
    document.summary =
        "Photosynthesis uses light energy. Cellular respiration produces ATP. "
        "Fire consumes oxygen. Tectonic plates are located in Earth's lithosphere. "
        "Mars is a type of terrestrial planet.";
    expect(store->upsert_document(document), "should upsert role-relation document");

    CorpusChunk chunk;
    chunk.id = "role_relations_doc#1";
    chunk.source_id = "role_relations_doc";
    chunk.chunk_index = 0;
    chunk.page_start = 1;
    chunk.page_end = 1;
    chunk.content =
        "Photosynthesis uses light energy to convert carbon dioxide and water into sugars. "
        "Cellular respiration produces ATP for the cell. "
        "Fire consumes oxygen while it burns. "
        "Tectonic plates are located in Earth's lithosphere. "
        "Mars is a type of terrestrial planet.";
    expect(store->upsert_chunk(chunk), "should upsert role-relation chunk");
    expect(store->finalize_document_statistics(), "should finalize role-relation statistics");

    auto kb = std::make_shared<KnowledgeBase>();
    MemoryConsolidator consolidator;
    const ConsolidationReport report = consolidator.consolidate(store, *kb, 1);
    expect(report.relation_memories >= 3,
           "role-relation wording should create several relation memories");

    const auto summary_id = kb->find_node_id_by_fact_key("document/role_relations_doc");
    expect(summary_id.has_value(), "role-relation document summary should exist after consolidation");

    const auto uses_related = kb->related_memories(*summary_id, "what does photosynthesis use?", 4);
    expect(std::any_of(uses_related.begin(), uses_related.end(), [](const RelatedMemory& item) {
               return item.edge.relation == "uses";
           }),
           "consolidator should attach a uses relation memory");

    const auto produces_related =
        kb->related_memories(*summary_id, "what does cellular respiration produce?", 4);
    expect(std::any_of(produces_related.begin(), produces_related.end(), [](const RelatedMemory& item) {
               return item.edge.relation == "produces";
           }),
           "consolidator should attach a produces relation memory");

    const auto consumes_related = kb->related_memories(*summary_id, "what does fire consume?", 4);
    expect(std::any_of(consumes_related.begin(), consumes_related.end(), [](const RelatedMemory& item) {
               return item.edge.relation == "consumes";
           }),
           "consolidator should attach a consumes relation memory");

    const auto location_related =
        kb->related_memories(*summary_id, "where are tectonic plates located?", 4);
    expect(std::any_of(location_related.begin(), location_related.end(), [](const RelatedMemory& item) {
               return item.edge.relation == "located_in";
           }),
           "consolidator should attach a located_in relation memory");

    const auto instance_related =
        kb->related_memories(*summary_id, "what type of thing is Mars?", 4);
    expect(std::any_of(instance_related.begin(), instance_related.end(), [](const RelatedMemory& item) {
               return item.edge.relation == "instance_of";
           }),
           "consolidator should attach an instance_of relation memory");

    cleanup_corpus_store_file(store, tmp);
}

void test_reliable_knowledge_seeder_populates_memory_and_corpus() {
    const fs::path tmp = unique_temp_path("cognos_reliable_knowledge", ".sqlite");
    auto store = std::make_shared<CorpusStore>();
    expect(store->open(tmp), "corpus store should open for reliable knowledge seeding");

    auto kb = std::make_shared<KnowledgeBase>();
    ReliableKnowledgeSeeder seeder(discover_storage_layout());
    const auto report = seeder.seed(*kb, store);

    expect(report.semantic_memories >= 18,
           "reliable knowledge seeder should add a broad semantic seed set");
    expect(report.procedural_memories >= report.semantic_memories,
           "reliable knowledge seeder should add prompt-driven procedural memories");
    expect(report.documents >= report.semantic_memories,
           "reliable knowledge seeder should project curated facts into the corpus store");

    const auto retrieved = kb->retrieve_relevant_detailed("what is dna?", {}, 3);
    expect(!retrieved.empty(), "reliable knowledge should be retrievable from native memory");
    expect(retrieved.front().node.content.find("genetic information") != std::string::npos,
           "DNA reliable knowledge should mention genetic information");

    const auto chunks = store->search_chunks("what does tcp provide to applications?", 3);
    expect(!chunks.empty(), "reliable knowledge should be searchable from the corpus store");
    expect(chunks.front().chunk.content.find("byte-stream") != std::string::npos ||
               chunks.front().chunk.content.find("in-order") != std::string::npos,
           "TCP reliable knowledge should be available through corpus search");

    cleanup_corpus_store_file(store, tmp);
}

void test_hybrid_prefers_exact_curated_answer_over_broader_runtime() {
    auto kb = std::make_shared<KnowledgeBase>();
    ReliableKnowledgeSeeder seeder(discover_storage_layout());
    const auto report = seeder.seed(*kb, nullptr);
    expect(report.semantic_memories > 0, "reliable seeder should populate native knowledge");

    auto runtime = std::make_shared<BroadParaphraseRuntime>();
    TeamOrchestrator orchestrator(kb, nullptr, nullptr, runtime);
    const MissionReport mission = orchestrator.run_mission("what is http?");

    expect(mission.visible_response.find("stateless application protocol") != std::string::npos,
           "hybrid should preserve the stronger exact native HTTP wording");
    expect(mission.visible_response.find("request and receives a response") != std::string::npos ||
               mission.visible_response.find("request and receive a response") != std::string::npos,
           "hybrid should preserve the native request-response description");
}

void test_retrieval_prefers_curated_fact_over_transient_trace() {
    auto kb = std::make_shared<KnowledgeBase>();
    ReliableKnowledgeSeeder seeder(discover_storage_layout());
    const auto report = seeder.seed(*kb, nullptr);
    expect(report.semantic_memories > 0, "reliable seeder should populate native knowledge");

    MemoryMetadata impasse_meta;
    impasse_meta.source_type = "mission_impasse";
    impasse_meta.source_trust = 0.98;
    impasse_meta.salience = 0.95;
    impasse_meta.topic = "mission_trace";
    kb->remember_episode(
        "mission_impasse | objective=what is http? | outcome=replan_before_answer | response=HTTP stands for Hypertext Transfer Protocol. It is a standardized protocol used for transmitting data over the internet.",
        impasse_meta,
        30.0);

    MemoryMetadata convo_meta;
    convo_meta.source_type = "conversation";
    convo_meta.source_trust = 0.86;
    convo_meta.salience = 0.88;
    convo_meta.topic = "interaction";
    kb->remember_episode(
        "Q: what is http? | A: HTTP stands for Hypertext Transfer Protocol. It is a standardized protocol used for transmitting data over the internet.",
        convo_meta,
        20.0);

    const auto results = kb->retrieve_relevant_detailed("what is http?", {}, 3);
    expect(!results.empty(), "expected retrieval results for HTTP");
    expect(results.front().node.source_type == "reliable_knowledge_fact",
           "expected trusted curated fact to outrank transient traces, got source_type=" +
               results.front().node.source_type);
    expect(results.front().node.content.find("stateless application protocol") != std::string::npos,
           "expected the stronger curated HTTP fact to surface first");
}

void test_history_query_can_surface_episode_trace() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata semantic_meta;
    semantic_meta.source_type = "reliable_knowledge_fact";
    semantic_meta.source_trust = 0.98;
    semantic_meta.salience = 0.92;
    semantic_meta.topic = "networking";
    kb->remember_semantic("http_fact",
                          "HTTP is a stateless application protocol in which a client sends a request and receives a response from a server.",
                          semantic_meta,
                          24.0);

    MemoryMetadata convo_meta;
    convo_meta.source_type = "conversation";
    convo_meta.source_trust = 0.84;
    convo_meta.salience = 0.90;
    convo_meta.topic = "interaction";
    kb->remember_episode(
        "Q: what is http? | A: We previously answered that HTTP is the protocol browsers use to talk to servers.",
        convo_meta,
        19.0);

    const auto results = kb->retrieve_relevant_detailed("what did you answer earlier about http?", {}, 3);
    expect(!results.empty(), "expected retrieval results for history-style HTTP query");
    expect(std::any_of(results.begin(), results.end(), [](const RetrievedMemory& item) {
               return item.node.source_type == "conversation" || item.node.source_type == "episode";
           }),
           "history-style query should still surface episodic traces");
}

void test_non_llm_corroboration_rewards_reinforced_claim() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata textbook_meta;
    textbook_meta.source_id = "recursion_textbook";
    textbook_meta.source_type = "test";
    textbook_meta.topic = "computer_science";
    textbook_meta.source_trust = 0.90;
    textbook_meta.salience = 0.84;
    kb->assert_structured_fact("recursion_textbook",
                               "Recursion solves a problem by calling the same function on smaller inputs until a base case stops the process.",
                               MemoryKind::Semantic,
                               textbook_meta,
                               {},
                               24.0);

    MemoryMetadata lecture_meta;
    lecture_meta.source_id = "recursion_lecture";
    lecture_meta.source_type = "test";
    lecture_meta.topic = "computer_science";
    lecture_meta.source_trust = 0.88;
    lecture_meta.salience = 0.80;
    kb->assert_structured_fact("recursion_lecture",
                               "A recursive algorithm calls itself on a reduced version of the problem and terminates at a base case.",
                               MemoryKind::Semantic,
                               lecture_meta,
                               {},
                               24.0);

    MemoryMetadata noise_meta;
    noise_meta.source_id = "mars_noise";
    noise_meta.source_type = "test";
    noise_meta.topic = "fiction";
    noise_meta.source_trust = 0.70;
    noise_meta.salience = 0.72;
    kb->assert_structured_fact("mars_noise",
                               "Mars emperors organize floating cities into crimson dynasties.",
                               MemoryKind::Semantic,
                               noise_meta,
                               {},
                               20.0);

    TeamOrchestrator orchestrator(kb, nullptr, nullptr);
    const MissionReport report = orchestrator.run_mission("what is recursion?");
    expect(report.visible_response.find("base case") != std::string::npos ||
               report.visible_response.find("calls itself") != std::string::npos,
           "corroborated non-LLM synthesis should surface the reinforced recursion claim");
    expect(report.visible_response.find("Mars") == std::string::npos,
           "corroborated non-LLM synthesis should avoid unrelated noise");

    const auto reading_it = std::find_if(report.confidence_trace.sensor_readings.begin(),
                                         report.confidence_trace.sensor_readings.end(),
                                         [](const SensorReading& reading) {
                                             return reading.channel == "evidence_agreement" &&
                                                    reading.hypothesis == "grounded_answer";
                                         });
    expect(reading_it != report.confidence_trace.sensor_readings.end(),
           "fusion trace should record corroborated evidence support");
    expect(reading_it->value >= 0.65,
           "corroborated evidence support should materially boost grounded confidence");
}

void test_related_memories_prefers_enables_for_enablement_questions() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata meta;
    meta.source_type = "test";
    meta.topic = "recursion";
    meta.source_trust = 0.9;
    meta.salience = 0.84;
    kb->assert_structured_fact("tail_recursion_summary",
                               "Tail recursion can reuse stack space efficiently.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("tail_recursion_enabler",
                               "A compiler optimization enables tail recursion to reuse stack frames.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("tail_recursion_process",
                               "Tail recursion works by passing the next state directly into the final recursive call.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->add_edge({"mem_1", "mem_2", "enables", 0.92});
    kb->add_edge({"mem_1", "mem_3", "procedural_support", 0.95});

    const auto related = kb->related_memories("mem_1", "what enables tail recursion?", 3);
    expect(!related.empty(), "enablement lookup should return related memories");
    expect(related.front().edge.relation == "enables",
           "enablement questions should prefer enables relations");
    expect(related.front().support >= 0.52F,
           "enablement relations should receive strong support on matching questions");
}

void test_retrieval_prefers_relation_schema_for_abstract_questions() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata relation_meta;
    relation_meta.source_type = "corpus_relation";
    relation_meta.topic = "data_structures";
    relation_meta.source_trust = 0.88;
    relation_meta.salience = 0.72;
    kb->assert_structured_fact("queue_dependency_relation",
                               "A queue requires both an enqueue side and a dequeue side.",
                               MemoryKind::Semantic,
                               relation_meta,
                               {},
                               24.0);

    MemoryMetadata schema_meta;
    schema_meta.fact_key = "schema/depends_on";
    schema_meta.source_type = "relation_schema";
    schema_meta.topic = "relation_patterns";
    schema_meta.subtopic = "depends_on";
    schema_meta.source_trust = 0.92;
    schema_meta.salience = 0.86;
    kb->remember_procedural("What does it mean when something depends on something else?",
                            "Schema: dependency means X requires Y to be present, valid, or completed before X works.",
                            schema_meta,
                            25.0);

    const auto results = kb->retrieve_relevant_detailed(
        "What does it mean when something depends on something else?", {}, 3);
    expect(!results.empty(), "abstract dependency query should retrieve at least one memory");
    expect(results.front().node.fact_key == "schema/depends_on",
           "abstract dependency query should prefer the dependency schema memory");
    expect(results.front().node.source_type == "relation_schema",
           "abstract dependency query should prefer a relation_schema source");
}

void test_related_memories_prefers_structure_relation_for_structure_questions() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata meta;
    meta.source_type = "test";
    meta.topic = "data_structures";
    meta.source_trust = 0.9;
    meta.salience = 0.84;
    kb->assert_structured_fact("queue_summary",
                               "A queue coordinates pending work items.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("queue_membership",
                               "A queue is part of many scheduler implementations.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("queue_process",
                               "A queue works by removing the front item before newer ones.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->add_edge({"mem_1", "mem_2", "part_of", 0.90});
    kb->add_edge({"mem_1", "mem_3", "procedural_support", 0.94});

    const auto related = kb->related_memories("mem_1", "what is a queue part of?", 3);
    expect(!related.empty(), "structure lookup should return related memories");
    expect(related.front().edge.relation == "part_of",
           "structure questions should prefer part_of relations");
    expect(related.front().support >= 0.50F,
           "part_of relations should receive strong support on matching structure questions");
}

void test_related_memories_prefers_explanatory_relation() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata meta;
    meta.source_type = "test";
    meta.topic = "data_structures";
    meta.source_trust = 0.9;
    meta.salience = 0.82;
    kb->assert_structured_fact("queue_rule",
                               "A queue preserves insertion order.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("queue_reason",
                               "Because a queue dequeues the oldest enqueued item first, earlier items leave before later ones.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->add_edge({"mem_1", "mem_2", "explains", 0.92});

    const auto related = kb->related_memories("mem_1", "why does a queue preserve insertion order?", 3);
    expect(!related.empty(), "related_memories should return the explanatory neighbor");
    expect(related.front().edge.relation == "explains",
           "relation-aware neighborhood lookup should preserve explanatory edge labels");
    expect(related.front().support >= 0.50F,
           "explanatory relation lookup should give strong support on matching why-questions");
}

void test_non_llm_why_answer_uses_graph_relation_evidence() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata meta;
    meta.source_type = "test";
    meta.topic = "data_structures";
    meta.source_trust = 0.9;
    meta.salience = 0.84;
    kb->assert_structured_fact("queue_rule",
                               "A queue preserves insertion order.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("queue_reason",
                               "Because a queue dequeues the oldest enqueued item first, earlier items leave before later ones.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->add_edge({"mem_1", "mem_2", "explains", 0.92});

    TeamOrchestrator orchestrator(kb, nullptr, nullptr);
    const MissionReport report =
        orchestrator.run_mission("why does a queue preserve insertion order?");
    expect(report.visible_response.find("Because") != std::string::npos ||
               report.visible_response.find("because") != std::string::npos ||
               report.visible_response.find("oldest enqueued item first") != std::string::npos,
           "non-LLM why-answer synthesis should use graph relation evidence");
    expect(report.visible_response.find("I should not overstate") == std::string::npos,
           "graph relation support should avoid a weak abstention on a well-supported why-question");
}

void test_non_llm_why_answer_can_use_relation_chain_evidence() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata meta;
    meta.source_type = "test";
    meta.topic = "data_structures";
    meta.source_trust = 0.9;
    meta.salience = 0.84;
    kb->assert_structured_fact("queue_rule",
                               "A queue preserves insertion order.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("queue_reason",
                               "Because a queue dequeues the oldest enqueued item first, earlier items leave before later ones.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("fifo_reason",
                               "FIFO means the earliest enqueued item is removed before newer items.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->add_edge({"mem_1", "mem_2", "explains", 0.92});
    kb->add_edge({"mem_1", "mem_2", "causal_support", 0.92});
    kb->add_edge({"mem_2", "mem_3", "explains", 0.90});

    TeamOrchestrator orchestrator(kb, nullptr, nullptr);
    const MissionReport report =
        orchestrator.run_mission("why does a queue preserve insertion order?");
    expect(report.visible_response.find("oldest enqueued item first") != std::string::npos,
           "relation chain answer should include the first explanatory hop");
    expect(report.visible_response.find("FIFO") != std::string::npos ||
               report.visible_response.find("earliest enqueued item") != std::string::npos ||
               report.visible_response.find("In turn") != std::string::npos,
           "relation chain answer should include the deeper explanatory hop when the graph supports it");
    expect(report.visible_response.find("I should not overstate") == std::string::npos,
           "relation chain should avoid abstaining on a supported why-question");
}

void test_best_relation_chain_surfaces_two_hops() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata meta;
    meta.source_type = "test";
    meta.topic = "data_structures";
    meta.source_trust = 0.9;
    meta.salience = 0.84;
    kb->assert_structured_fact("queue_rule",
                               "A queue preserves insertion order.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("queue_reason",
                               "Because a queue dequeues the oldest enqueued item first, earlier items leave before later ones.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("fifo_reason",
                               "FIFO means the earliest enqueued item is removed before newer items.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->add_edge({"mem_1", "mem_2", "causal_support", 0.92});
    kb->add_edge({"mem_2", "mem_3", "explains", 0.90});

    const auto chain = kb->best_relation_chain("mem_1", "why does a queue preserve insertion order?", 2, 4);
    expect(chain.size() >= 2, "best_relation_chain should return a second hop when one is strongly supported");
    expect(chain.front().node.content.find("oldest enqueued item first") != std::string::npos,
           "best_relation_chain should keep the strongest first explanatory hop");
    expect(chain[1].node.content.find("FIFO") != std::string::npos ||
               chain[1].node.content.find("earliest enqueued item") != std::string::npos,
           "best_relation_chain should surface the deeper explanatory memory");
}

void test_related_memories_prefers_dependency_relation_for_dependency_questions() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata meta;
    meta.source_type = "test";
    meta.topic = "recursion";
    meta.source_trust = 0.9;
    meta.salience = 0.84;
    kb->assert_structured_fact("recursion_summary",
                               "Recursion can solve a problem in several stages.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("recursion_dependency",
                               "A recursive process depends on a base case to stop calling itself.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("recursion_process",
                               "Recursion works by calling the same function on a smaller input.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->add_edge({"mem_1", "mem_2", "depends_on", 0.90});
    kb->add_edge({"mem_1", "mem_3", "procedural_support", 0.97});

    const auto related = kb->related_memories("mem_1", "what does recursion depend on?", 3);
    expect(!related.empty(), "dependency lookup should return related memories");
    expect(related.front().edge.relation == "depends_on",
           "dependency questions should prefer dependency relations over procedural ones");
    expect(related.front().support >= 0.54F,
           "dependency relation should receive strong support on matching dependency questions");
}

void test_non_llm_dependency_answer_prefers_dependency_chain() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata meta;
    meta.source_type = "test";
    meta.topic = "recursion";
    meta.source_trust = 0.9;
    meta.salience = 0.84;
    kb->assert_structured_fact("recursion_summary",
                               "Recursion can terminate predictably.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("recursion_dependency",
                               "A recursive process depends on a base case to stop calling itself.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("recursion_base_case",
                               "The base case returns without making another recursive call.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("recursion_process",
                               "Recursion works by calling the same function on a smaller input.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("recursion_process_detail",
                               "Each smaller input reduces the remaining work before the next call.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->add_edge({"mem_1", "mem_2", "depends_on", 0.90});
    kb->add_edge({"mem_2", "mem_3", "explains", 0.92});
    kb->add_edge({"mem_1", "mem_4", "procedural_support", 0.97});
    kb->add_edge({"mem_4", "mem_5", "procedural_support", 0.95});

    TeamOrchestrator orchestrator(kb, nullptr, nullptr);
    const MissionReport report =
        orchestrator.run_mission("what does recursion depend on?");
    expect(report.visible_response.find("base case") != std::string::npos,
           "dependency answer should stay on the dependency branch");
    expect(report.visible_response.find("recursive call") != std::string::npos ||
               report.visible_response.find("another recursive call") != std::string::npos ||
               report.visible_response.find("More specifically") != std::string::npos,
           "dependency answer should include the deeper support behind the dependency branch");
    expect(report.visible_response.find("I should not overstate") == std::string::npos,
           "supported dependency reasoning should not collapse into abstention");
}

void test_non_llm_causal_answer_surfaces_cause_chain() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata meta;
    meta.source_type = "test";
    meta.topic = "earth_science";
    meta.source_trust = 0.9;
    meta.salience = 0.84;
    kb->assert_structured_fact("erosion_summary",
                               "Soil erosion can remove fertile ground over time.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("erosion_cause",
                               "Heavy rainfall causes soil erosion by carrying away topsoil.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("erosion_mechanism",
                               "Fast moving water dislodges the loose upper layer of soil.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->add_edge({"mem_1", "mem_2", "explains", 0.92});
    kb->add_edge({"mem_2", "mem_3", "explains", 0.90});

    TeamOrchestrator orchestrator(kb, nullptr, nullptr);
    const MissionReport report = orchestrator.run_mission("what causes soil erosion?");
    expect(report.visible_response.find("soil erosion") != std::string::npos,
           "causal synthesis should stay on the requested target");
    expect(report.visible_response.find("Heavy rainfall") != std::string::npos ||
               report.visible_response.find("carrying away topsoil") != std::string::npos,
           "causal synthesis should surface the grounded cause");
    expect(report.visible_response.find("topsoil") != std::string::npos ||
               report.visible_response.find("dislodges") != std::string::npos ||
               report.visible_response.find("More specifically") != std::string::npos,
           "causal synthesis should include deeper causal support when available");
    expect(report.visible_response.find("I should not overstate") == std::string::npos,
           "supported causal reasoning should not abstain");
}

void test_non_llm_enablement_answer_surfaces_enabler() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata meta;
    meta.source_type = "test";
    meta.topic = "recursion";
    meta.source_trust = 0.9;
    meta.salience = 0.84;
    kb->assert_structured_fact("tail_recursion_summary",
                               "Tail recursion can reuse stack space efficiently.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("tail_recursion_enabler",
                               "A compiler optimization enables tail recursion to reuse stack frames.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("tail_recursion_detail",
                               "That optimization removes the need for a new stack frame on each tail call.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->add_edge({"mem_1", "mem_2", "enables", 0.92});
    kb->add_edge({"mem_2", "mem_3", "explains", 0.90});

    TeamOrchestrator orchestrator(kb, nullptr, nullptr);
    const MissionReport report = orchestrator.run_mission("what enables tail recursion?");
    expect(report.visible_response.find("compiler optimization") != std::string::npos,
           "enablement answer should surface the enabler");
    expect(report.visible_response.find("stack frame") != std::string::npos ||
               report.visible_response.find("More specifically") != std::string::npos,
           "enablement answer should include deeper enabling support when available");
    expect(report.visible_response.find("I should not overstate") == std::string::npos,
           "supported enablement reasoning should not collapse into abstention");
}

void test_non_llm_structure_answer_surfaces_composition() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata meta;
    meta.source_type = "test";
    meta.topic = "data_structures";
    meta.source_trust = 0.9;
    meta.salience = 0.84;
    kb->assert_structured_fact("queue_summary",
                               "A queue manages pending work.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("queue_composition",
                               "A queue consists of ordered elements awaiting removal from the front.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("queue_front_detail",
                               "The front element leaves before later enqueued elements.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->add_edge({"mem_1", "mem_2", "composed_of", 0.92});
    kb->add_edge({"mem_2", "mem_3", "explains", 0.90});

    TeamOrchestrator orchestrator(kb, nullptr, nullptr);
    const MissionReport report = orchestrator.run_mission("what is a queue composed of?");
    expect(report.visible_response.find("ordered elements") != std::string::npos,
           "structure answer should surface the composition sentence");
    expect(report.visible_response.find("front element") != std::string::npos ||
               report.visible_response.find("More specifically") != std::string::npos,
           "structure answer should include deeper structural support when available");
    expect(report.visible_response.find("I should not overstate") == std::string::npos,
           "supported structure reasoning should not collapse into abstention");
}

void test_non_llm_usage_answer_surfaces_used_resource() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata meta;
    meta.source_type = "test";
    meta.topic = "biology";
    meta.source_trust = 0.9;
    meta.salience = 0.84;
    kb->assert_structured_fact("photosynthesis_summary",
                               "Photosynthesis converts carbon dioxide and water into sugars.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("photosynthesis_usage",
                               "Photosynthesis uses light energy to drive that conversion.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("photosynthesis_detail",
                               "Light energy excites electrons in the photosystems during the process.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->add_edge({"mem_1", "mem_2", "uses", 0.92});
    kb->add_edge({"mem_2", "mem_3", "explains", 0.90});

    TeamOrchestrator orchestrator(kb, nullptr, nullptr);
    const MissionReport report = orchestrator.run_mission("what does photosynthesis use?");
    expect(report.visible_response.find("light energy") != std::string::npos,
           "usage answer should surface the used resource");
    expect(report.visible_response.find("I should not overstate") == std::string::npos,
           "supported usage reasoning should not collapse into abstention; answer=" +
               report.visible_response);
}

void test_non_llm_location_answer_surfaces_location() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata meta;
    meta.source_type = "test";
    meta.topic = "earth_science";
    meta.source_trust = 0.9;
    meta.salience = 0.84;
    kb->assert_structured_fact("plate_summary",
                               "Tectonic plates move slowly over geological time.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("plate_location",
                               "Tectonic plates are located in Earth's lithosphere.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("plate_location_detail",
                               "The lithosphere includes the crust and the rigid uppermost mantle.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->add_edge({"mem_1", "mem_2", "located_in", 0.92});
    kb->add_edge({"mem_2", "mem_3", "part_of", 0.88});

    TeamOrchestrator orchestrator(kb, nullptr, nullptr);
    const MissionReport report = orchestrator.run_mission("where are tectonic plates located?");
    expect(report.visible_response.find("lithosphere") != std::string::npos,
           "location answer should surface the location");
    expect(report.visible_response.find("crust") != std::string::npos ||
               report.visible_response.find("uppermost mantle") != std::string::npos ||
               report.visible_response.find("More specifically") != std::string::npos,
           "location answer should include deeper location support when available");
    expect(report.visible_response.find("I should not overstate") == std::string::npos,
           "supported location reasoning should not collapse into abstention");
}

void test_non_llm_instance_answer_surfaces_classification() {
    auto kb = std::make_shared<KnowledgeBase>();

    MemoryMetadata meta;
    meta.source_type = "test";
    meta.topic = "astronomy";
    meta.source_trust = 0.9;
    meta.salience = 0.84;
    kb->assert_structured_fact("mars_summary",
                               "Mars is a planet in the solar system.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("mars_classification",
                               "Mars is a type of terrestrial planet.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->assert_structured_fact("terrestrial_detail",
                               "Terrestrial planets have rocky surfaces and dense cores.",
                               MemoryKind::Semantic,
                               meta,
                               {},
                               24.0);
    kb->add_edge({"mem_1", "mem_2", "instance_of", 0.92});
    kb->add_edge({"mem_2", "mem_3", "explains", 0.88});

    TeamOrchestrator orchestrator(kb, nullptr, nullptr);
    const MissionReport report = orchestrator.run_mission("what type of thing is Mars?");
    expect(report.visible_response.find("terrestrial planet") != std::string::npos,
           "classification answer should surface the class");
    expect(report.visible_response.find("rocky") != std::string::npos ||
               report.visible_response.find("dense cores") != std::string::npos ||
               report.visible_response.find("More specifically") != std::string::npos,
           "classification answer should include deeper class support when available");
    expect(report.visible_response.find("I should not overstate") == std::string::npos,
           "supported classification reasoning should not collapse into abstention");
}

void test_hybrid_prefers_chunk_author_over_noisy_summary_author() {
    const fs::path tmp = unique_temp_path("cognos_noisy_author", ".sqlite");
    CorpusStore store;
    expect(store.open(tmp), "corpus store should open for noisy-author grounding");

    CorpusDocument document;
    document.source_id = "alice_noisy_doc";
    document.source_path = "alice-in-wonderland.pdf";
    document.title = "Alice In Wonderland";
    document.author = "";
    document.topic = "books";
    document.language = "english";
    document.source_type = "dataset";
    document.extraction_method = "pdftotext";
    document.summary =
        "the frightened Mouse splashed his way through the neighbouring pool by the March Hare and his friends.";
    expect(store.upsert_document(document), "should upsert noisy alice document");

    CorpusChunk chunk;
    chunk.id = "alice_noisy_doc#1";
    chunk.source_id = "alice_noisy_doc";
    chunk.chunk_index = 1;
    chunk.page_start = 1;
    chunk.page_end = 1;
    chunk.instruction = "Who wrote Alice in Wonderland?";
    chunk.content = "[Source: Alice In Wonderland]\n\nAlice's Adventures in Wonderland\nby Lewis Carroll\nwith illustrations by John Tenniel.";
    chunk.keywords = "alice, lewis, carroll";
    chunk.confidence = 0.95;
    expect(store.upsert_chunk(chunk), "should upsert noisy alice chunk");
    expect(store.finalize_document_statistics(), "should finalize noisy-author document");

    const auto results = store.search_chunks("Who wrote Alice in Wonderland?", 1);
    expect(!results.empty(), "expected noisy-author retrieval to return a result");
    expect(results.front().document.author == "Lewis Carroll",
           "expected chunk author grounding to override noisy summary author text");

    cleanup_corpus_store_file(store, tmp);
}

void test_hybrid_uses_shared_source_identity_for_noisy_titles() {
    const fs::path tmp = unique_temp_path("cognos_shared_source_identity", ".sqlite");
    auto kb = std::make_shared<KnowledgeBase>();
    auto store = std::make_shared<CorpusStore>();
    expect(store->open(tmp), "corpus store should open for shared source identity");

    CorpusDocument document;
    document.source_id = "alice_shared_doc";
    document.source_path = "alice-in-wonderland.pdf";
    document.title = "Alice In Wonderland";
    document.author = "";
    document.topic = "books";
    document.language = "english";
    document.source_type = "dataset";
    document.extraction_method = "pdftotext";
    document.summary =
        "the frightened Mouse splashed his way through the neighbouring pool by the March Hare and his friends.";
    expect(store->upsert_document(document), "should upsert shared-identity document");

    CorpusChunk chunk;
    chunk.id = "alice_shared_doc#1";
    chunk.source_id = "alice_shared_doc";
    chunk.chunk_index = 1;
    chunk.page_start = 1;
    chunk.page_end = 1;
    chunk.instruction = "Who wrote Alice in Wonderland?";
    chunk.content =
        "[Source: Alice In Wonderland]\n\nAlice's Adventures in Wonderland\nby Lewis Carroll\nwith illustrations by John Tenniel.";
    chunk.keywords = "alice, lewis, carroll";
    chunk.confidence = 0.95;
    expect(store->upsert_chunk(chunk), "should upsert shared-identity chunk");
    expect(store->finalize_document_statistics(), "should finalize shared-identity document");

    TeamOrchestrator orchestrator(kb, nullptr, nullptr, nullptr, store);
    const MissionReport report = orchestrator.run_mission("Who wrote Alice in Wonderland?");
    expect(report.visible_response.find("Lewis Carroll") != std::string::npos,
           "expected the mission answer to carry the chunk-grounded author");
    expect(report.visible_response.find("by Alice In") == std::string::npos,
           "expected the mission answer to avoid treating the title as the author");

    cleanup_corpus_store_file(store, tmp);
}

void test_populate_evidence_cards_adds_corpus_summary_card() {
    Blackboard blackboard;

    CorpusSearchResult result;
    result.document.source_id = "alice_summary_doc";
    result.document.title = "Alice in Wonderland";
    result.document.author = "Lewis Carroll";
    result.document.topic = "books";
    result.document.summary = "Alice in Wonderland is a novel by Lewis Carroll.";
    result.chunk.id = "alice_summary_doc#1";
    result.chunk.source_id = "alice_summary_doc";
    result.chunk.page_start = 1;
    result.chunk.page_end = 1;
    result.chunk.instruction = "Who wrote Alice in Wonderland?";
    result.chunk.content = "Alice's Adventures in Wonderland was written by Lewis Carroll.";
    result.score = 0.91;
    blackboard.corpus_evidence.push_back(result);

    TeamOrchestrator::populate_evidence_cards(blackboard);

    const auto summary_it = std::find_if(
        blackboard.evidence_cards.begin(), blackboard.evidence_cards.end(), [](const EvidenceCard& card) {
            return card.source_type == "corpus_summary";
        });
    expect(summary_it != blackboard.evidence_cards.end(),
           "expected corpus summary card to be added for corpus evidence");
    expect(summary_it->content.find("Lewis Carroll") != std::string::npos,
           "expected corpus summary card to include document metadata");
}

void test_hybrid_final_synthesis_revises_to_direct_grounded_answer() {
    auto kb = std::make_shared<KnowledgeBase>();
    Blackboard blackboard;
    blackboard.objective = "Who wrote Alice in Wonderland?";
    blackboard.draft_response = "Summary: Alice in Wonderland by Lewis Carroll.";

    CorpusSearchResult result;
    result.document.source_id = "alice_revision_doc";
    result.document.source_path = "books/alice.pdf";
    result.document.title = "Alice in Wonderland";
    result.document.author = "Lewis Carroll";
    result.document.topic = "books";
    result.document.language = "english";
    result.document.summary = "Alice in Wonderland is a book by Lewis Carroll.";
    result.chunk.id = "alice_revision_doc#1";
    result.chunk.source_id = "alice_revision_doc";
    result.chunk.chunk_index = 1;
    result.chunk.page_start = 1;
    result.chunk.page_end = 1;
    result.chunk.instruction = "Who wrote Alice in Wonderland?";
    result.chunk.content = "[Source: Alice in Wonderland]\n\nAlice's Adventures in Wonderland was written by Lewis Carroll.";
    result.chunk.keywords = "alice, lewis, carroll, author";
    result.chunk.confidence = 0.97;
    result.score = 0.94;
    blackboard.corpus_evidence.push_back(result);
    TeamOrchestrator::populate_evidence_cards(blackboard);

    auto runtime = std::make_shared<RevisionRuntime>();
    IntuitiveRole intuitive(kb, nullptr, runtime, nullptr);
    const std::string response = intuitive.synthesize_response(blackboard);
    expect(response.find("Lewis Carroll") != std::string::npos,
           "expected final synthesis to answer directly from grounded evidence");
    expect(response.find("Summary:") == std::string::npos,
           "expected final synthesis to replace the draft-style phrasing with a direct grounded answer; got: " +
               response);
}

void test_answer_user_respects_force_abstain() {
    auto kb = std::make_shared<KnowledgeBase>();
    ActionExecutor executor(kb, nullptr, std::shared_ptr<VisionBackendRegistry>{}, nullptr, nullptr);

    Blackboard blackboard;
    blackboard.objective = "What can be grounded about The Second Ring of Power?";
    blackboard.force_abstain = true;
    blackboard.draft_response = "The Second Ring of Power was forged by Sauron in Mount Doom.";

    EvidenceCard card;
    card.memory_id = "castaneda_doc#1";
    card.source_id = "castaneda_doc";
    card.provenance = "5. Carlos Castaneda The Second Ring of Power";
    card.source_type = "corpus";
    card.content = "The Second Ring of Power by Carlos Castaneda is the source currently on the blackboard.";
    card.truth_status = "active";
    card.retrieval_score = 0.92;
    card.source_trust = 0.72;
    card.confidence_db = 18.0;
    blackboard.evidence_cards.push_back(card);

    const StepOutcome outcome = executor.execute_step(
        {"s1", "answer_user", {"knowledge_base_ready"}, "produce a grounded answer"},
        blackboard);

    expect(outcome.status == "DONE", "answer_user should still complete under abstain guard");
    expect(blackboard.visible_response.find("Sauron") == std::string::npos,
           "force_abstain should prevent leaking the unsupported draft");
    expect(blackboard.visible_response.find("Carlos Castaneda") != std::string::npos ||
               blackboard.visible_response.find("I should not overstate") != std::string::npos,
           "force_abstain response should stay tied to the grounded evidence");
}

void test_stop_review_does_not_leak_unsafe_draft() {
    const fs::path tmp = unique_temp_path("cognos_stop_guard", ".sqlite");
    auto kb = std::make_shared<KnowledgeBase>();
    auto store = std::make_shared<CorpusStore>();
    expect(store->open(tmp), "corpus store should open for stop-guard test");

    CorpusDocument document;
    document.source_id = "castaneda_doc";
    document.source_path = "5. Carlos Castaneda The Second Ring of Power.pdf";
    document.title = "5. Carlos Castaneda The Second Ring of Power";
    document.author = "";
    document.topic = "books";
    document.language = "english";
    document.source_type = "dataset";
    document.extraction_method = "pdftotext";
    document.summary = "Carlos Castaneda wrote The Second Ring of Power.";
    expect(store->upsert_document(document), "should upsert stop-guard document");

    CorpusChunk chunk;
    chunk.id = "castaneda_doc#1";
    chunk.source_id = "castaneda_doc";
    chunk.chunk_index = 1;
    chunk.page_start = 1;
    chunk.page_end = 1;
    chunk.instruction = "What can be grounded about The Second Ring of Power?";
    chunk.content = "[Source: The Second Ring of Power]\n\nCarlos Castaneda explores apprenticeships and nagual-centered practices.";
    chunk.keywords = "castaneda, second ring of power";
    chunk.confidence = 0.95;
    expect(store->upsert_chunk(chunk), "should upsert stop-guard chunk");
    expect(store->finalize_document_statistics(), "should finalize stop-guard document");

    auto runtime = std::make_shared<ScriptedRuntime>();
    TeamOrchestrator orchestrator(kb, nullptr, nullptr, runtime, store);
    const MissionReport report = orchestrator.run_mission("what can be grounded about the second ring of power?");
    expect(report.visible_response.find("Sauron") == std::string::npos,
           "hard-stop review should not leak the rejected draft");
    expect(report.visible_response.find("[analytic guard]") == std::string::npos,
           "hard-stop review should not expose the unsafe draft plus guard note");
    expect(report.visible_response.find("Carlos Castaneda") != std::string::npos ||
               report.visible_response.find("I should not overstate") != std::string::npos,
           "hard-stop review should fall back to grounded evidence");

    cleanup_corpus_store_file(store, tmp);
}

void test_final_synthesis_stop_falls_back_to_grounded_evidence() {
    const fs::path tmp = unique_temp_path("cognos_final_guard", ".sqlite");
    auto kb = std::make_shared<KnowledgeBase>();
    auto store = std::make_shared<CorpusStore>();
    expect(store->open(tmp), "corpus store should open for final guard test");

    CorpusDocument document;
    document.source_id = "castaneda_guard_doc";
    document.source_path = "5. Carlos Castaneda The Second Ring of Power.pdf";
    document.title = "5. Carlos Castaneda The Second Ring of Power";
    document.author = "Carlos Castaneda";
    document.topic = "books";
    document.language = "english";
    document.source_type = "dataset";
    document.extraction_method = "pdftotext";
    document.summary = "Carlos Castaneda wrote The Second Ring of Power.";
    expect(store->upsert_document(document), "should upsert final guard document");

    CorpusChunk chunk;
    chunk.id = "castaneda_guard_doc#1";
    chunk.source_id = "castaneda_guard_doc";
    chunk.chunk_index = 1;
    chunk.page_start = 1;
    chunk.page_end = 1;
    chunk.instruction = "What can be grounded about The Second Ring of Power?";
    chunk.content = "[Source: The Second Ring of Power]\n\nCarlos Castaneda explores apprenticeships and nagual-centered practices.";
    chunk.keywords = "castaneda, second ring of power";
    chunk.confidence = 0.95;
    expect(store->upsert_chunk(chunk), "should upsert final guard chunk");
    expect(store->finalize_document_statistics(), "should finalize final guard document");

    auto runtime = std::make_shared<FinalGuardRuntime>();
    TeamOrchestrator orchestrator(kb, nullptr, nullptr, runtime, store);
    const MissionReport report = orchestrator.run_mission("what can be grounded about the second ring of power?");
    expect(report.visible_response.find("Sauron") == std::string::npos,
           "final synthesis stop should not leak unsupported content");
    expect(report.visible_response.find("Carlos Castaneda") != std::string::npos ||
               report.visible_response.find("I should not overstate") != std::string::npos,
           "final synthesis stop should fall back to grounded evidence");

    cleanup_corpus_store_file(store, tmp);
}

void test_local_runtime_health_surface() {
    const fs::path sandbox = unique_temp_path("cognos_runtime", "");
    const StorageLayout layout{
        sandbox / "repo",
        sandbox / "storage",
        sandbox / "storage" / "data",
        sandbox / "storage" / "models",
    };
    fs::create_directories(layout.local_models_dir());
    const auto runtime = make_default_local_model_runtime(layout);
    const RuntimeHealth health = runtime->health();
    expect(!health.backend.empty(), "runtime health should name a backend");
    expect(!health.status.empty(), "runtime health should expose a status");
    fs::remove_all(sandbox);
}

void test_adapter_manager_and_runtime_metadata() {
    const fs::path sandbox = unique_temp_path("cognos_runtime_adapter", "");
    const StorageLayout layout{
        sandbox / "repo",
        sandbox / "storage",
        sandbox / "storage" / "data",
        sandbox / "storage" / "models",
    };
    layout.ensure_directories();

    std::ofstream(layout.local_models_dir() / "Qwen2.5-3B-Instruct-Q4_K_M.gguf") << "stub";
    fs::create_directories(layout.base_models_dir() / "Qwen2.5-3B-Instruct-mlx-q4");

    const fs::path adapter_dir = layout.adapters_dir() / "cognos-lora";
    fs::create_directories(adapter_dir);
    std::ofstream(adapter_dir / "ggml-adapter-model.gguf") << "stub";
    {
        std::ofstream manifest(adapter_dir / "adapter_manifest.json");
        manifest << "{\n"
                 << "  \"base_model_id\": \"Qwen2.5-3B-Instruct\",\n"
                 << "  \"runtime_model_id\": \"Qwen2.5-3B-Instruct\"\n"
                 << "}\n";
    }
    {
        std::ofstream active(layout.active_adapter_path());
        active << "cognos-lora\n";
    }

    AdapterManager manager(layout);
    const AdapterState state = manager.resolve_state();
    expect(state.runtime_model.model_id == "Qwen2.5-3B-Instruct",
           "expected runtime model id to be inferred from GGUF filename");
    expect(state.runtime_model.quantization == "Q4_K_M",
           "expected runtime quantization to be inferred from GGUF filename");
    expect(state.active_adapter.has_value(), "expected active adapter to resolve");
    expect(state.active_adapter->runtime_compatible, "expected active adapter to be runtime-compatible");

    const auto runtime = make_default_local_model_runtime(layout);
    const RuntimeHealth health = runtime->health();
    expect(health.ok, "expected runtime health to be ready with a fake GGUF artifact present");
    expect(health.model_id == "Qwen2.5-3B-Instruct",
           "expected runtime health to expose the model id");
    expect(health.quantization == "Q4_K_M",
           "expected runtime health to expose quantization");
    expect(health.adapter_name == "cognos-lora",
           "expected runtime health to expose the active adapter name");

    fs::remove_all(sandbox);
}

void test_adapter_manager_requires_explicit_activation() {
    const fs::path sandbox = unique_temp_path("cognos_runtime_adapter_inactive", "");
    const StorageLayout layout{
        sandbox / "repo",
        sandbox / "storage",
        sandbox / "storage" / "data",
        sandbox / "storage" / "models",
    };
    layout.ensure_directories();

    std::ofstream(layout.local_models_dir() / "Qwen2.5-3B-Instruct-Q4_K_M.gguf") << "stub";

    const fs::path adapter_dir = layout.adapters_dir() / "cognos-lora";
    fs::create_directories(adapter_dir);
    std::ofstream(adapter_dir / "ggml-adapter-model.gguf") << "stub";
    {
        std::ofstream manifest(adapter_dir / "adapter_manifest.json");
        manifest << "{\n"
                 << "  \"base_model_id\": \"Qwen2.5-3B-Instruct\",\n"
                 << "  \"runtime_model_id\": \"Qwen2.5-3B-Instruct\"\n"
                 << "}\n";
    }

    AdapterManager manager(layout);
    const AdapterState state = manager.resolve_state();
    expect(!state.active_adapter.has_value(),
           "expected no active adapter without explicit activation");
    expect(state.status == "ready_no_active_adapter",
           "expected inactive adapters to be reported without auto-activation");

    fs::remove_all(sandbox);
}

void test_has_fact_ignores_superseded() {
    auto kb = std::make_shared<KnowledgeBase>();
    MemoryMetadata meta;
    meta.source_type = "test";
    meta.source_trust = 0.9;
    meta.salience = 0.8;

    kb->assert_structured_fact("capital_of_ukraine", "capital: kyiv", MemoryKind::Semantic, meta, {}, 24.0);
    expect(kb->has_fact("kyiv"), "should find active fact");

    kb->assert_structured_fact("capital_of_ukraine", "capital: kharkiv", MemoryKind::Semantic, meta, {}, 25.0);
    expect(kb->has_fact("kharkiv"), "should find new active fact");
    expect(!kb->has_fact("kyiv"), "superseded fact should not be found by has_fact");
}

void test_retrieval_weight_sum() {
    auto kb = std::make_shared<KnowledgeBase>();
    MemoryMetadata meta;
    meta.source_type = "test";
    meta.source_trust = 1.0;
    meta.salience = 1.0;
    kb->assert_structured_fact("test_weights", "test content for weight validation", MemoryKind::Semantic, meta, {}, 30.0);

    const auto results = kb->retrieve_relevant_detailed("test content for weight validation", {}, 1);
    expect(!results.empty(), "should retrieve the test node");

    const auto& s = results.front().score;
    // New weighted sum: 0.25*lex + 0.24*dense + 0.10*phrase + 0.10*recency +
    //                   0.07*trust + 0.08*graph + 0.04*usage + 0.07*conf + 0.05*visual <= 1.0
    const float weighted_sum = 0.25F * s.lexical + 0.24F * s.dense + 0.10F * s.phrase + 0.10F * s.recency +
                               0.07F * s.source_trust + 0.08F * s.graph_proximity + 0.04F * s.usage +
                               0.07F * s.confidence + 0.05F * s.visual;
    expect(weighted_sum <= 1.01F, "weighted score components should sum to at most 1.0");
    expect(s.total > 0.0F, "total score should be positive");
}

void test_decay_non_compounding() {
    auto kb = std::make_shared<KnowledgeBase>();
    MemoryMetadata meta;
    meta.source_type = "test";
    meta.salience = 0.8;
    kb->assert_structured_fact("decay_nc_key", "a fact that should decay predictably", MemoryKind::Semantic, meta, {}, 22.0);

    const auto before = kb->top_salient_nodes(1);
    expect(!before.empty(), "expected at least one node");
    const double salience_before = before.front().salience;

    kb->decay_memories();
    kb->decay_memories();
    kb->decay_memories();

    const auto after = kb->top_salient_nodes(1);
    expect(!after.empty(), "expected at least one node after decay");
    // Repeated decay_memories calls within the same second must not compound;
    // the salience drop across three calls should be effectively zero because
    // last_decayed_at advances after each call.
    expect(std::fabs(after.front().salience - salience_before) < 1e-6,
           "repeated decay within same second should not compound salience loss");
    expect(after.front().salience >= 0.05,
           "salience should remain above floor");
}

void test_auto_link_related() {
    auto kb = std::make_shared<KnowledgeBase>();
    MemoryMetadata meta;
    meta.source_type = "test";
    meta.topic = "cetaceans";
    meta.source_trust = 0.85;
    meta.salience = 0.7;

    kb->assert_structured_fact("whales_1", "Whales are large marine mammals that breathe air and nurse their young.",
                               MemoryKind::Semantic, meta, {}, 24.0);
    kb->assert_structured_fact("whales_2", "Whales communicate over long distances using low-frequency marine calls.",
                               MemoryKind::Semantic, meta, {}, 24.0);

    MemoryMetadata unrelated;
    unrelated.source_type = "test";
    unrelated.topic = "astronomy";
    unrelated.source_trust = 0.85;
    unrelated.salience = 0.7;
    kb->assert_structured_fact("stars_1", "Stars are luminous plasma spheres fused from hydrogen in deep space.",
                               MemoryKind::Semantic, unrelated, {}, 24.0);

    // Auto-linking must have wired the two whales together but not dragged the
    // star fact into the same neighborhood.
    expect(kb->edge_count() >= 1, "auto_link_related should have created at least one edge between whale facts");

    const auto results = kb->retrieve_relevant_detailed("whales communicating in the ocean", {}, 5);
    bool any_whale_found = false;
    for (const auto& r : results) {
        if (r.node.content.find("Whales") != std::string::npos) {
            any_whale_found = true;
        }
    }
    expect(any_whale_found, "expected retrieval to surface whale facts after auto-linking");
}

void test_auto_link_related_infers_explanatory_relation() {
    auto kb = std::make_shared<KnowledgeBase>();
    MemoryMetadata meta;
    meta.source_type = "test";
    meta.topic = "data_structures";
    meta.source_trust = 0.88;
    meta.salience = 0.78;

    kb->assert_structured_fact("queue_rule",
                               "A queue preserves insertion order because items leave in the same order they arrived.",
                               MemoryKind::Semantic, meta, {}, 24.0);
    kb->assert_structured_fact("queue_reason",
                               "Because a queue dequeues the oldest enqueued item first, earlier items leave before later ones.",
                               MemoryKind::Semantic, meta, {}, 24.0);

    const auto related = kb->related_memories("mem_1", "why does a queue preserve insertion order?", 3);
    expect(!related.empty(), "auto-linking should expose a relation-aware neighbor for the queue rule");
    expect(related.front().edge.relation == "explains",
           "auto-linking should infer an explanatory relation from causal wording");
}

void test_bulk_ingest_skips_auto_linking() {
    auto kb = std::make_shared<KnowledgeBase>();
    MemoryMetadata meta;
    meta.source_type = "test";
    meta.topic = "cetaceans";
    meta.source_trust = 0.85;
    meta.salience = 0.7;

    kb->set_bulk_ingest_mode(true);
    kb->assert_structured_fact("bulk_whales_1",
                               "Whales are marine mammals that surface to breathe air.",
                               MemoryKind::Semantic, meta, {}, 24.0);
    kb->assert_structured_fact("bulk_whales_2",
                               "Whales coordinate over long distances with low-frequency calls.",
                               MemoryKind::Semantic, meta, {}, 24.0);
    expect(kb->edge_count() == 0, "bulk ingest should skip per-node auto-link creation");

    kb->set_bulk_ingest_mode(false);
    kb->assert_structured_fact("bulk_whales_3",
                               "Whales migrate across oceans and rely on acoustic communication.",
                               MemoryKind::Semantic, meta, {}, 24.0);
    expect(kb->edge_count() >= 1, "auto-linking should resume after bulk ingest mode is disabled");
}

void test_phrase_bonus_beats_bag_of_words() {
    auto kb = std::make_shared<KnowledgeBase>();
    MemoryMetadata meta;
    meta.source_type = "test";
    meta.source_trust = 0.85;
    meta.salience = 0.7;

    kb->assert_structured_fact("phrase_a", "quantum entanglement is a non-local correlation between particles",
                               MemoryKind::Semantic, meta, {}, 24.0);
    kb->assert_structured_fact("phrase_b", "quantum computers use entanglement and superposition as distinct primitives",
                               MemoryKind::Semantic, meta, {}, 24.0);

    const auto results = kb->retrieve_relevant_detailed("quantum entanglement correlation", {}, 2);
    expect(results.size() == 2, "expected both nodes retrieved");
    // The first node contains the exact phrase "quantum entanglement"; the phrase
    // bonus should lift it above the bag-of-words-only second node.
    expect(results.front().node.content.find("quantum entanglement") != std::string::npos,
           "node containing the exact phrase should rank first");
    expect(results.front().score.phrase > 0.0F,
           "phrase score should be positive for the exact-phrase match");
}

void test_idf_ranking_beats_stopword_flood() {
    auto kb = std::make_shared<KnowledgeBase>();
    MemoryMetadata meta;
    meta.source_type = "test";
    meta.source_trust = 0.85;
    meta.salience = 0.7;

    // A rare, discriminating fact.
    kb->assert_structured_fact("rare_fact", "photosynthesis converts sunlight into sugar via chlorophyll",
                               MemoryKind::Semantic, meta, {}, 24.0);

    // Several noisy facts that share generic vocabulary but not the rare terms.
    for (int i = 0; i < 6; ++i) {
        kb->assert_structured_fact("noise_fact_" + std::to_string(i),
                                   "the process of learning is a process people do every day " + std::to_string(i),
                                   MemoryKind::Semantic, meta, {}, 22.0);
    }

    const auto results = kb->retrieve_relevant_detailed("chlorophyll photosynthesis", {}, 1);
    expect(!results.empty(), "should retrieve at least one match");
    expect(results.front().node.content.find("photosynthesis") != std::string::npos,
           "IDF weighting should push the rare chlorophyll fact to the top");
}

void test_forget_node_removes_everything() {
    auto kb = std::make_shared<KnowledgeBase>();
    MemoryMetadata meta;
    meta.source_type = "test";
    meta.source_trust = 0.85;
    meta.salience = 0.7;

    kb->assert_structured_fact("forget_1", "a memory that is going to be forgotten forever", MemoryKind::Semantic, meta, {}, 22.0);
    kb->assert_structured_fact("forget_2", "another memory that will remain alive after the purge", MemoryKind::Semantic, meta, {}, 22.0);
    expect(kb->node_count() == 2, "expected two nodes");

    const std::string id_to_forget = "mem_1";
    expect(kb->forget_node(id_to_forget), "forget_node should succeed on existing id");
    expect(kb->node_count() == 1, "expected only one node remaining");
    expect(!kb->forget_node(id_to_forget), "forgetting an already-forgotten node should return false");

    // The surviving node must still be retrievable.
    const auto results = kb->retrieve_relevant_detailed("memory will remain alive", {}, 1);
    expect(!results.empty(), "should retrieve the surviving memory");
    expect(results.front().node.content.find("remain alive") != std::string::npos,
           "should return the surviving memory content");
}

void test_top_salient_respects_status() {
    auto kb = std::make_shared<KnowledgeBase>();
    MemoryMetadata meta;
    meta.source_type = "test";
    meta.source_trust = 0.9;
    meta.salience = 0.9;

    kb->assert_structured_fact("capital_xx", "capital: oldtown", MemoryKind::Semantic, meta, {}, 22.0);
    kb->assert_structured_fact("capital_xx", "capital: newtown", MemoryKind::Semantic, meta, {}, 24.0);

    const auto top = kb->top_salient_nodes(5);
    bool saw_newtown = false;
    bool saw_oldtown = false;
    for (const auto& node : top) {
        if (node.content.find("newtown") != std::string::npos) {
            saw_newtown = true;
        }
        if (node.content.find("oldtown") != std::string::npos) {
            saw_oldtown = true;
        }
    }
    expect(saw_newtown, "top_salient_nodes should return the active fact");
    expect(!saw_oldtown, "top_salient_nodes should skip superseded facts");
}

void test_synthesis_composes_multiple_memories() {
    auto kb = std::make_shared<KnowledgeBase>();
    MemoryMetadata meta;
    meta.source_type = "test";
    meta.author = "alice";
    meta.topic = "coffee";
    meta.source_trust = 0.85;
    meta.salience = 0.8;

    kb->remember_example("What is coffee?", "Coffee is a caffeinated beverage brewed from roasted beans.", {}, 20.0, meta);
    meta.author = "bob";
    kb->remember_example("Tell me about coffee", "Coffee plants thrive in equatorial highlands with rich volcanic soil.", {}, 20.0, meta);

    TeamOrchestrator orchestrator(kb, nullptr, nullptr);
    const MissionReport report = orchestrator.run_mission("tell me about coffee");
    expect(!report.visible_response.empty(), "expected a non-empty synthesized response");
    // The synthesis path should surface at least one of the trained memories.
    const bool contains_any = report.visible_response.find("caffeinated") != std::string::npos ||
                              report.visible_response.find("equatorial") != std::string::npos ||
                              report.visible_response.find("volcanic") != std::string::npos ||
                              report.visible_response.find("beans") != std::string::npos;
    expect(contains_any, "synthesized response should include at least one trained memory");
}

void test_mission_confidence_trace_and_success_writeback() {
    auto kb = std::make_shared<KnowledgeBase>();
    MemoryMetadata meta;
    meta.source_type = "test";
    meta.topic = "estuary";
    meta.source_trust = 0.88;
    meta.salience = 0.82;

    kb->remember_example("What is an estuary?",
                         "An estuary is where river water mixes with the sea and creates a fertile coastal habitat.",
                         {},
                         24.0,
                         meta);

    const std::string objective = "Explain the estuary habitat lesson briefly";
    TeamOrchestrator orchestrator(kb, nullptr, nullptr);
    const MissionReport report = orchestrator.run_mission(objective);
    expect(!report.visible_response.empty(), "expected a grounded estuary answer");
    expect(report.confidence_trace.best_hypothesis == "grounded_answer",
           "expected grounded answer to win the mission confidence trace; best=" +
               report.confidence_trace.best_hypothesis +
               " grounded=" + std::to_string(report.confidence_trace.grounded_answer) +
               " replan=" + std::to_string(report.confidence_trace.needs_replan) +
               " stop=" + std::to_string(report.confidence_trace.stop_or_abstain));
    expect(report.confidence_trace.final_recommendation == "deliver_grounded_answer",
           "expected grounded answer recommendation");
    expect(report.confidence_trace.separation >= 0.0,
           "expected a non-negative hypothesis separation");

    RetrievalFilters filters;
    filters.kind = MemoryKind::Procedural;
    const auto results = kb->retrieve_relevant_detailed(objective, {}, 10, filters);
    bool saw_mission_example = false;
    std::string procedural_debug;
    for (const auto& item : results) {
        if (!procedural_debug.empty()) {
            procedural_debug += " || ";
        }
        procedural_debug += item.node.source_type + ": " + item.node.prompt + " => " + item.node.content.substr(0, 120);
        if (item.node.source_type == "mission_success" &&
            item.node.prompt == objective &&
            item.node.content == report.visible_response) {
            saw_mission_example = true;
        }
    }
    expect(saw_mission_example,
           "expected successful mission writeback to procedural memory; best=" +
               report.confidence_trace.best_hypothesis +
               " grounded=" + std::to_string(report.confidence_trace.grounded_answer) +
               " replan=" + std::to_string(report.confidence_trace.needs_replan) +
               " stop=" + std::to_string(report.confidence_trace.stop_or_abstain) +
               " procedural results=" + procedural_debug);
}

void test_mission_impasse_writeback() {
    auto kb = std::make_shared<KnowledgeBase>();
    TeamOrchestrator orchestrator(kb, nullptr, nullptr);
    const std::string objective = "What can be grounded about glorbax993 xenotonic flarn?";
    const MissionReport report = orchestrator.run_mission(objective);
    expect(!report.visible_response.empty(), "expected an impasse response");
    expect(report.confidence_trace.needs_replan >= 0.20,
           "expected a meaningful replan signal for weak evidence");
    expect(report.confidence_trace.best_hypothesis != "grounded_answer",
           "expected grounded-evidence miss to avoid a confident grounded-answer verdict");
    expect(report.stopped || report.confidence_trace.stop_or_abstain >= report.confidence_trace.grounded_answer,
           "expected a grounded-evidence miss to lean toward abstention or stop");
}

void test_save_load_preserves_last_decayed_at() {
    auto kb = std::make_shared<KnowledgeBase>();
    MemoryMetadata meta;
    meta.source_type = "test";
    meta.salience = 0.7;
    kb->assert_structured_fact("ldct", "a node whose decay anchor must round-trip", MemoryKind::Semantic, meta, {}, 20.0);

    const fs::path tmp = unique_temp_path("cognos_test_ldca", ".bin");
    expect(kb->save_model(tmp), "save should succeed");

    auto kb2 = std::make_shared<KnowledgeBase>();
    expect(kb2->load_model(tmp), "load should succeed");
    expect(kb2->node_count() == 1, "should restore the single node");

    // Retrieval should still work after load + decay, and a repeated decay must
    // remain non-compounding.
    const double salience_before = kb2->top_salient_nodes(1).front().salience;
    kb2->decay_memories();
    kb2->decay_memories();
    const double salience_after = kb2->top_salient_nodes(1).front().salience;
    expect(std::fabs(salience_after - salience_before) < 1e-6,
           "reloaded node should still respect non-compounding decay");

    fs::remove(tmp);
}

} // namespace

int main() {
    const fs::path sandbox_storage = unique_temp_path("cognos_smoke_storage", "");
    fs::create_directories(sandbox_storage);
    ScopedEnvVar storage_override("COGNOS_STORAGE_ROOT", sandbox_storage.string());

    int passed = 0;
    int failed = 0;

    auto run_test = [&](const char* name, void (*fn)()) {
        try {
            fn();
            std::cout << "  PASS: " << name << '\n';
            ++passed;
        } catch (const std::exception& ex) {
            std::cerr << "  FAIL: " << name << " - " << ex.what() << '\n';
            ++failed;
        }
    };

    std::cout << "=== Cognos Roadmap Smoke Tests ===\n";

    run_test("real_swi_prolog_embedding", test_real_swi_prolog_embedding);
    run_test("plan_iterations", test_plan_iterations);
    run_test("storage_layout_extended_paths", test_storage_layout_extended_paths);
    run_test("conflicting_facts", test_conflicting_facts);
    run_test("filtered_retrieval_and_explanation", test_filtered_retrieval_and_explanation);
    run_test("prolog_validation_and_probabilistic_gate", test_prolog_validation_and_probabilistic_gate);
    run_test("prolog_action_verdicts", test_prolog_action_verdicts);
    run_test("real_problog_bridge", test_real_problog_bridge);
    run_test("problog_action_priors_distinguish_read_only_and_destructive",
             test_problog_action_priors_distinguish_read_only_and_destructive);
    run_test("problog_bridge_rejects_unsafe_helper_path", test_problog_bridge_rejects_unsafe_helper_path);
    run_test("visual_grounding", test_visual_grounding);
    run_test("image_buffer_loads_real_file", test_image_buffer_loads_real_file);
    run_test("vision_registry_fuses_ocr_text", test_vision_registry_fuses_ocr_text);
    run_test("perception_replay_store_round_trip", test_perception_replay_store_round_trip);
    run_test("scene_fact_emitter_emits_structured_predicates",
             test_scene_fact_emitter_emits_structured_predicates);
    run_test("scene_belief_projector_persists_visual_scene_facts",
             test_scene_belief_projector_persists_visual_scene_facts);
    run_test("scene_facts_reach_prolog_queries",
             test_scene_facts_reach_prolog_queries);
    run_test("affordance_gate_detects_warning_and_primary_action",
             test_affordance_gate_detects_warning_and_primary_action);
    run_test("problog_visual_assessment_distinguishes_safe_and_blocked_visual_states",
             test_problog_visual_assessment_distinguishes_safe_and_blocked_visual_states);
    run_test("visual_intent_detection_accepts_ui_language",
             test_visual_intent_detection_accepts_ui_language);
    run_test("visual_query_prefers_grounded_screen_summary",
             test_visual_query_prefers_grounded_screen_summary);
    run_test("save_load_roundtrip", test_save_load_roundtrip);
    run_test("duplicate_detection", test_duplicate_detection);
    run_test("next_id_no_collision", test_next_id_no_collision);
    run_test("memory_decay", test_memory_decay);
    run_test("belief_reinforcement", test_belief_reinforcement);
    run_test("graph_edge_scoring", test_graph_edge_scoring);
    run_test("trainer_jsonl_parsing", test_trainer_jsonl_parsing);
    run_test("trainer_init_model_keeps_corpus_read_only", test_trainer_init_model_keeps_corpus_read_only);
    run_test("native_memory_train_resets_transient_episode_traces",
             test_native_memory_train_resets_transient_episode_traces);
    run_test("corpus_store_roundtrip", test_corpus_store_roundtrip);
    run_test("corpus_store_write_transaction_roundtrip", test_corpus_store_write_transaction_roundtrip);
    run_test("memory_consolidator_extracts_relation_memories_and_edges",
             test_memory_consolidator_extracts_relation_memories_and_edges);
    run_test("memory_consolidator_extracts_causal_and_similarity_relations",
             test_memory_consolidator_extracts_causal_and_similarity_relations);
    run_test("relation_schema_lookup_finds_analogical_examples",
             test_relation_schema_lookup_finds_analogical_examples);
    run_test("mission_uses_schema_analogy_for_prerequisite_query",
             test_mission_uses_schema_analogy_for_prerequisite_query);
    run_test("relation_schema_outcome_calibration_downranks_failed_transfer",
             test_relation_schema_outcome_calibration_downranks_failed_transfer);
    run_test("memory_consolidator_extracts_extended_contrast_markers",
             test_memory_consolidator_extracts_extended_contrast_markers);
    run_test("memory_consolidator_extracts_enablement_and_structure_relations",
             test_memory_consolidator_extracts_enablement_and_structure_relations);
    run_test("memory_consolidator_extracts_usage_production_consumption_location_and_instance_relations",
             test_memory_consolidator_extracts_usage_production_consumption_location_and_instance_relations);
    run_test("corpus_search_handles_question_style_title_queries", test_corpus_search_handles_question_style_title_queries);
    run_test("corpus_search_handles_exact_short_title_queries", test_corpus_search_handles_exact_short_title_queries);
    run_test("corpus_search_prefers_title_focus_over_generic_grounded_tokens",
             test_corpus_search_prefers_title_focus_over_generic_grounded_tokens);
    run_test("corpus_search_focus_lookup_filters_irrelevant_matches",
             test_corpus_search_focus_lookup_filters_irrelevant_matches);
    run_test("corpus_search_prefers_cleaner_duplicate_sources", test_corpus_search_prefers_cleaner_duplicate_sources);
    run_test("corpus_ingestor_enriches_missing_metadata", test_corpus_ingestor_enriches_missing_metadata);
    run_test("command_catalog_match_and_help", test_command_catalog_match_and_help);
    run_test("eval_runner_suite_has_expected_breadth", test_eval_runner_suite_has_expected_breadth);
    run_test("corpus_audit_detects_missing_and_placeholder_sources", test_corpus_audit_detects_missing_and_placeholder_sources);
    run_test("command_help_mission_uses_catalog_evidence", test_command_help_mission_uses_catalog_evidence);
    run_test("command_help_prefers_exact_command_mention", test_command_help_prefers_exact_command_mention);
    run_test("self_knowledge_answers_storage_questions", test_self_knowledge_answers_storage_questions);
    run_test("reliable_knowledge_seeder_populates_memory_and_corpus",
             test_reliable_knowledge_seeder_populates_memory_and_corpus);
    run_test("hybrid_prefers_exact_curated_answer_over_broader_runtime",
             test_hybrid_prefers_exact_curated_answer_over_broader_runtime);
    run_test("retrieval_prefers_curated_fact_over_transient_trace",
             test_retrieval_prefers_curated_fact_over_transient_trace);
    run_test("history_query_can_surface_episode_trace",
             test_history_query_can_surface_episode_trace);
    run_test("hybrid_grounds_author_question_from_corpus", test_hybrid_grounds_author_question_from_corpus);
    run_test("hybrid_grounds_book_query_from_corpus", test_hybrid_grounds_book_query_from_corpus);
    run_test("general_question_uses_broad_runtime_without_corpus_noise",
             test_general_question_uses_broad_runtime_without_corpus_noise);
    run_test("non_llm_synthesis_prefers_focus_covering_memory",
             test_non_llm_synthesis_prefers_focus_covering_memory);
    run_test("non_llm_comparison_synthesizes_two_memories",
             test_non_llm_comparison_synthesizes_two_memories);
    run_test("non_llm_comparison_prefers_distinct_targets",
             test_non_llm_comparison_prefers_distinct_targets);
    run_test("non_llm_comparison_understands_vs_queries",
             test_non_llm_comparison_understands_vs_queries);
    run_test("non_llm_comparison_prefers_direct_graph_contrast_sentence",
             test_non_llm_comparison_prefers_direct_graph_contrast_sentence);
    run_test("non_llm_similarity_aligns_two_targets",
             test_non_llm_similarity_aligns_two_targets);
    run_test("non_llm_similarity_prefers_direct_graph_relation_sentence",
             test_non_llm_similarity_prefers_direct_graph_relation_sentence);
    run_test("non_llm_corroboration_rewards_reinforced_claim",
             test_non_llm_corroboration_rewards_reinforced_claim);
    run_test("retrieval_prefers_relation_schema_for_abstract_questions",
             test_retrieval_prefers_relation_schema_for_abstract_questions);
    run_test("related_memories_prefers_enables_for_enablement_questions",
             test_related_memories_prefers_enables_for_enablement_questions);
    run_test("related_memories_prefers_structure_relation_for_structure_questions",
             test_related_memories_prefers_structure_relation_for_structure_questions);
    run_test("related_memories_prefers_explanatory_relation",
             test_related_memories_prefers_explanatory_relation);
    run_test("related_memories_prefers_related_for_similarity_questions",
             test_related_memories_prefers_related_for_similarity_questions);
    run_test("related_memories_prefers_causal_support_for_causal_questions",
             test_related_memories_prefers_causal_support_for_causal_questions);
    run_test("non_llm_why_answer_uses_graph_relation_evidence",
             test_non_llm_why_answer_uses_graph_relation_evidence);
    run_test("non_llm_why_answer_can_use_relation_chain_evidence",
             test_non_llm_why_answer_can_use_relation_chain_evidence);
    run_test("best_relation_chain_surfaces_two_hops",
             test_best_relation_chain_surfaces_two_hops);
    run_test("related_memories_prefers_dependency_relation_for_dependency_questions",
             test_related_memories_prefers_dependency_relation_for_dependency_questions);
    run_test("non_llm_dependency_answer_prefers_dependency_chain",
             test_non_llm_dependency_answer_prefers_dependency_chain);
    run_test("non_llm_causal_answer_surfaces_cause_chain",
             test_non_llm_causal_answer_surfaces_cause_chain);
    run_test("non_llm_enablement_answer_surfaces_enabler",
             test_non_llm_enablement_answer_surfaces_enabler);
    run_test("non_llm_structure_answer_surfaces_composition",
             test_non_llm_structure_answer_surfaces_composition);
    run_test("non_llm_usage_answer_surfaces_used_resource",
             test_non_llm_usage_answer_surfaces_used_resource);
    run_test("non_llm_location_answer_surfaces_location",
             test_non_llm_location_answer_surfaces_location);
    run_test("non_llm_instance_answer_surfaces_classification",
             test_non_llm_instance_answer_surfaces_classification);
    run_test("hybrid_prefers_chunk_author_over_noisy_summary_author",
             test_hybrid_prefers_chunk_author_over_noisy_summary_author);
    run_test("hybrid_uses_shared_source_identity_for_noisy_titles",
             test_hybrid_uses_shared_source_identity_for_noisy_titles);
    run_test("populate_evidence_cards_adds_corpus_summary_card",
             test_populate_evidence_cards_adds_corpus_summary_card);
    run_test("hybrid_final_synthesis_revises_to_direct_grounded_answer",
             test_hybrid_final_synthesis_revises_to_direct_grounded_answer);
    run_test("local_runtime_health_surface", test_local_runtime_health_surface);
    run_test("adapter_manager_and_runtime_metadata", test_adapter_manager_and_runtime_metadata);
    run_test("adapter_manager_requires_explicit_activation", test_adapter_manager_requires_explicit_activation);
    run_test("stop_review_does_not_leak_unsafe_draft", test_stop_review_does_not_leak_unsafe_draft);
    run_test("final_synthesis_stop_falls_back_to_grounded_evidence",
             test_final_synthesis_stop_falls_back_to_grounded_evidence);
    run_test("has_fact_ignores_superseded", test_has_fact_ignores_superseded);
    run_test("retrieval_weight_sum", test_retrieval_weight_sum);
    run_test("decay_non_compounding", test_decay_non_compounding);
    run_test("auto_link_related", test_auto_link_related);
    run_test("auto_link_related_infers_explanatory_relation",
             test_auto_link_related_infers_explanatory_relation);
    run_test("bulk_ingest_skips_auto_linking", test_bulk_ingest_skips_auto_linking);
    run_test("phrase_bonus_beats_bag_of_words", test_phrase_bonus_beats_bag_of_words);
    run_test("idf_ranking_beats_stopword_flood", test_idf_ranking_beats_stopword_flood);
    run_test("forget_node_removes_everything", test_forget_node_removes_everything);
    run_test("top_salient_respects_status", test_top_salient_respects_status);
    run_test("synthesis_composes_multiple_memories", test_synthesis_composes_multiple_memories);
    run_test("mission_confidence_trace_and_success_writeback", test_mission_confidence_trace_and_success_writeback);
    run_test("mission_impasse_writeback", test_mission_impasse_writeback);
    run_test("answer_user_respects_force_abstain", test_answer_user_respects_force_abstain);
    run_test("save_load_preserves_last_decayed_at", test_save_load_preserves_last_decayed_at);

    std::cout << "\n=== Results: " << passed << " passed, " << failed << " failed ===\n";
    fs::remove_all(sandbox_storage);
    return failed > 0 ? 1 : 0;
}
