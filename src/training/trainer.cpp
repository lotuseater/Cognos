#include "training/trainer.h"

#include "build_config.h"
#include "common/command_catalog.h"
#include "common/storage_paths.h"
#include "common/text_utils.h"
#include "corpus/corpus_store.h"
#include "core/probability.h"
#include "runtime/local_model_runtime.h"
#include "training/adapter_manager.h"
#include "training/corpus_audit.h"
#include "training/corpus_ingestor.h"
#include "training/eval_runner.h"
#include "training/memory_consolidator.h"
#include "training/reliable_knowledge.h"
#include "training/self_knowledge.h"

#include <algorithm>
#include <array>
#include <cctype>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <optional>
#include <regex>
#include <sstream>

namespace cognos {
namespace fs = std::filesystem;

namespace {
constexpr std::uint32_t kWeightsMagic = 0x43574754; // CWGT
constexpr std::uint32_t kWeightsVersion = 1;
constexpr std::size_t kTrainingProgressReportEvery = 1000;

class ScopedEnvVar final {
public:
    ScopedEnvVar(const char* name, const char* value)
        : name_(name) {
        if (const char* existing = std::getenv(name_)) {
            previous_value_ = existing;
        }
#if defined(_WIN32)
        _putenv_s(name_, value);
#else
        setenv(name_, value, 1);
#endif
    }

    ~ScopedEnvVar() {
        if (previous_value_.has_value()) {
#if defined(_WIN32)
            _putenv_s(name_, previous_value_->c_str());
#else
            setenv(name_, previous_value_->c_str(), 1);
#endif
        } else {
#if defined(_WIN32)
            _putenv_s(name_, "");
#else
            unsetenv(name_);
#endif
        }
    }

    ScopedEnvVar(const ScopedEnvVar&) = delete;
    ScopedEnvVar& operator=(const ScopedEnvVar&) = delete;

private:
    const char* name_;
    std::optional<std::string> previous_value_;
};

bool eval_mode_enabled() {
    if (const char* value = std::getenv("COGNOS_EVAL_MODE")) {
        return std::string(value) == "1";
    }
    return false;
}

bool instruction_requests_strict_grounding(const std::string& instruction) {
    const std::string normalized = normalize_text(instruction);
    const std::array<std::string_view, 15> explicit_grounding_markers = {
        "what can be grounded",
        "grounded",
        "according to",
        "from the corpus",
        "from corpus",
        "from memory",
        "from the book",
        "from the books",
        "who wrote",
        "author of",
        "what file",
        "which file",
        "stored in",
        "where are gguf",
        "show runtime gguf"
    };
    return std::any_of(explicit_grounding_markers.begin(),
                       explicit_grounding_markers.end(),
                       [&](const std::string_view marker) {
                           return normalized.find(marker) != std::string::npos;
                       });
}

std::string command_match_response(const CommandCatalogMatch& match) {
    std::ostringstream out;
    out << "Use `" << match.entry.command << "` to " << match.entry.summary;
    if (!match.entry.usage.empty()) {
        out << " Run `" << match.entry.usage << "`.";
    }
    if (!match.entry.details.empty()) {
        out << ' ' << match.entry.details;
    }
    return out.str();
}

void seed_training_bootstrap_facts(KnowledgeBase& kb) {
    MemoryMetadata semantic_meta;
    semantic_meta.source_type = "bootstrap";
    semantic_meta.source_trust = 0.9;
    semantic_meta.salience = 0.8;
    semantic_meta.topic = "identity";

    kb.assert_structured_fact("assistant_identity",
                              "You are Cognos, a native C++23 neuro-symbolic assistant.",
                              MemoryKind::Semantic,
                              semantic_meta,
                              {},
                              28.0);
    kb.remember_example("who are you?",
                        "You are Cognos, a native C++23 neuro-symbolic assistant.",
                        {},
                        28.0,
                        semantic_meta);

    MemoryMetadata procedural_meta;
    procedural_meta.source_type = "bootstrap";
    procedural_meta.source_trust = 0.88;
    procedural_meta.salience = 0.76;
    procedural_meta.topic = "procedure";

    kb.assert_structured_fact("click_procedure",
                              "To click a button, move the mouse to the button coordinates and issue a click event.",
                              MemoryKind::Procedural,
                              procedural_meta,
                              {},
                              24.0);
    MemoryMetadata planner_meta = procedural_meta;
    planner_meta.topic = "planning";
    kb.remember_example("what is an HTN planner?",
                        "A Hierarchical Task Network planner decomposes a task into smaller actionable steps.",
                        {},
                        26.0,
                        planner_meta);

    MemoryMetadata visual_meta = semantic_meta;
    visual_meta.source_type = "bootstrap_visual";
    visual_meta.topic = "visual_reasoning";
    kb.remember_example("analyze_visual_features: R:0.10 G:0.10 B:0.90 E:0.90 L:0.37 C:0.80 A:0.02 X:0.90 Y:0.70",
                        "This looks like a mostly blue interface element with strong edge density.",
                        {0.10F, 0.10F, 0.90F, 0.90F, 0.37F, 0.80F, 0.02F, 0.90F, 0.70F},
                        24.0,
                        visual_meta);
    kb.remember_example("analyze_visual_features: R:0.95 G:0.20 B:0.20 E:0.78 L:0.45 C:0.75 A:0.01 X:0.94 Y:0.12",
                        "This looks like a compact red alert or close control near the upper-right corner.",
                        {0.95F, 0.20F, 0.20F, 0.78F, 0.45F, 0.75F, 0.01F, 0.94F, 0.12F},
                        24.0,
                        visual_meta);
    kb.remember_example("analyze_visual_features: R:0.88 G:0.92 B:0.99 E:0.22 L:0.93 C:0.11 A:0.18 X:0.50 Y:0.40",
                        "This looks like a large bright document area with dense text.",
                        {0.88F, 0.92F, 0.99F, 0.22F, 0.93F, 0.11F, 0.18F, 0.50F, 0.40F},
                        23.0,
                        visual_meta);
    kb.assert_structured_fact("warning_color_red",
                              "Red zones usually indicate alerts or destructive actions.",
                              MemoryKind::Semantic,
                              semantic_meta,
                              {},
                              23.0);
    kb.assert_structured_fact("primary_color_blue",
                              "Blue zones often indicate informational or primary actions.",
                              MemoryKind::Semantic,
                              semantic_meta,
                              {},
                              23.0);
    kb.assert_structured_fact("text_dense_region_visual",
                              "A large bright region with dense dark strokes usually indicates document or reading content.",
                              MemoryKind::Visual,
                              visual_meta,
                              {},
                              22.0);
}

std::string read_pipe_output(FILE* pipe) {
    if (pipe == nullptr) {
        return {};
    }
    std::array<char, 4096> buffer{};
    std::string output;
    while (const std::size_t bytes = std::fread(buffer.data(), 1, buffer.size(), pipe)) {
        output.append(buffer.data(), bytes);
    }
    return output;
}

int close_pipe(FILE* pipe) {
    if (pipe == nullptr) {
        return -1;
    }
#if defined(_WIN32)
    return _pclose(pipe);
#else
    return pclose(pipe);
#endif
}

FILE* open_pipe(const std::string& command) {
#if defined(_WIN32)
    return _popen(command.c_str(), "r");
#else
    return popen(command.c_str(), "r");
#endif
}

void write_token_map(std::ofstream& out, const std::unordered_map<std::string, std::size_t>& values) {
    const std::uint64_t size = static_cast<std::uint64_t>(values.size());
    out.write(reinterpret_cast<const char*>(&size), sizeof(size));
    for (const auto& [token, count] : values) {
        const std::uint64_t token_size = static_cast<std::uint64_t>(token.size());
        out.write(reinterpret_cast<const char*>(&token_size), sizeof(token_size));
        out.write(token.data(), static_cast<std::streamsize>(token_size));
        const std::uint64_t persisted_count = static_cast<std::uint64_t>(count);
        out.write(reinterpret_cast<const char*>(&persisted_count), sizeof(persisted_count));
    }
}

bool read_token_map(std::ifstream& in, std::unordered_map<std::string, std::size_t>& values) {
    std::uint64_t size = 0;
    if (!in.read(reinterpret_cast<char*>(&size), sizeof(size))) {
        return false;
    }
    values.clear();
    for (std::uint64_t index = 0; index < size; ++index) {
        std::uint64_t token_size = 0;
        if (!in.read(reinterpret_cast<char*>(&token_size), sizeof(token_size))) {
            return false;
        }
        std::string token(static_cast<std::size_t>(token_size), '\0');
        if (!in.read(token.data(), static_cast<std::streamsize>(token_size))) {
            return false;
        }
        std::uint64_t count = 0;
        if (!in.read(reinterpret_cast<char*>(&count), sizeof(count))) {
            return false;
        }
        values[token] = static_cast<std::size_t>(count);
    }
    return true;
}

} // namespace

Tensor::Tensor(std::size_t size, float fill) : data(size, fill) {}
Tensor::Tensor(std::vector<float> values) : data(std::move(values)) {}

void Dataset::add_example(const TrainingExample& example) { examples_.push_back(example); }
void Dataset::clear() { examples_.clear(); }
const std::vector<TrainingExample>& Dataset::get_examples() const { return examples_; }
std::size_t Dataset::size() const { return examples_.size(); }

NativeTrainer::NativeTrainer(std::shared_ptr<KnowledgeBase> kb_ptr, double lr, int epochs)
    : learning_rate_(lr), epochs_(epochs), kb_(std::move(kb_ptr)) {}

bool NativeTrainer::load_and_extract_memories(const fs::path& filepath, std::size_t max_examples) {
    dataset_.clear();
    if (!fs::exists(filepath)) {
        std::cerr << "[Trainer] Could not open dataset: " << filepath << '\n';
        return false;
    }
    if (corpus_store_ == nullptr) {
        const StorageLayout layout = discover_storage_layout();
        corpus_store_ = std::make_shared<CorpusStore>();
        if (!corpus_store_->open(layout.corpus_db_path())) {
            std::cerr << "[Trainer] Could not open corpus store: " << layout.corpus_db_path() << '\n';
            return false;
        }
    }

    const StorageLayout layout = discover_storage_layout();
    CorpusIngestor ingestor(corpus_store_);
    IngestReport ingest_report;
    const auto started_at = std::chrono::steady_clock::now();
    if (!ingestor.ingest_jsonl(filepath, ingest_report, max_examples)) {
        std::cerr << "[Trainer] Dataset ingest failed for " << filepath << '\n';
        return false;
    }
    seed_self_knowledge(true);
    seed_reliable_knowledge(true);
    (void)ingestor.write_coverage_report(layout.coverage_report_path(), ingest_report);
    (void)ingestor.write_coverage_report(layout.dataset_coverage_report_path(), ingest_report);
    (void)corpus_store_->export_dense_index(layout.dense_index_path());

    MemoryConsolidator consolidator;
    const ConsolidationReport consolidation = consolidator.consolidate(corpus_store_, *kb_);

    std::size_t total_output_length = 0;
    std::size_t local_visual_examples = 0;
    for (const auto& document : corpus_store_->list_documents()) {
        for (const auto& chunk : corpus_store_->list_chunks(document.source_id)) {
            total_output_length += chunk.content.size();
            if (!extract_visual_features(chunk.instruction).empty()) {
                ++local_visual_examples;
            }
            for (const auto& token : tokenize(chunk.content)) {
                ++response_token_histogram_[token];
            }
        }
    }

    const std::size_t previous_examples = trained_examples_;
    const double previous_total_output_length = average_output_length_ * static_cast<double>(previous_examples);
    trained_examples_ += ingest_report.examples_ingested;
    visual_examples_ += local_visual_examples;
    if (trained_examples_ > 0) {
        average_output_length_ =
            (previous_total_output_length + static_cast<double>(total_output_length)) /
            static_cast<double>(trained_examples_);
    }

    const double elapsed_seconds =
        std::chrono::duration<double>(std::chrono::steady_clock::now() - started_at).count();
    std::cout << "[Trainer] Ingested " << ingest_report.examples_ingested << " examples";
    if (ingest_report.duplicates_skipped > 0) {
        std::cout << " (" << ingest_report.duplicates_skipped << " duplicates ignored)";
    }
    std::cout << ", documents=" << corpus_store_->document_count()
              << ", chunks=" << corpus_store_->chunk_count()
              << ", distilled semantic=" << consolidation.semantic_memories
              << ", procedural=" << consolidation.procedural_memories
              << ", relation_memories=" << consolidation.relation_memories
              << ", relation_edges=" << consolidation.relation_edges
              << ", schema_memories=" << consolidation.schema_memories
              << ", schema_edges=" << consolidation.schema_edges;
    if (elapsed_seconds > 0.0) {
        std::cout << ", " << std::fixed << std::setprecision(1)
                  << (static_cast<double>(ingest_report.examples_ingested) / elapsed_seconds) << " ex/s";
    }
    std::cout << std::endl;
    return ingest_report.examples_ingested > 0;
}

void NativeTrainer::init_model() {
    const StorageLayout layout = discover_storage_layout();
    layout.ensure_directories();
    if (corpus_store_ == nullptr) {
        corpus_store_ = std::make_shared<CorpusStore>();
    }
    if (!corpus_store_->is_open()) {
        (void)corpus_store_->open(layout.corpus_db_path());
    }
    if (local_model_ == nullptr) {
        local_model_ = make_default_local_model_runtime(layout);
    }
    if (adapter_manager_ == nullptr) {
        adapter_manager_ = std::make_shared<AdapterManager>(layout);
    }
    seed_self_knowledge(false);
    seed_reliable_knowledge(false);

    if (load_weights(layout.weights_path())) {
        std::cout << "[Trainer] Loaded native model summary from " << layout.weights_path() << std::endl;
    } else {
        std::cout << "[Trainer] Starting with a fresh native model summary." << std::endl;
    }

    if (local_model_ != nullptr) {
        const RuntimeHealth health = local_model_->health();
        std::cout << "[Trainer] Local model runtime: " << health.backend
                  << " [" << health.status << "] " << health.detail << std::endl;
    }
    std::cout << "[Trainer] " << adapter_manager_->status_summary() << std::endl;
}

void NativeTrainer::refresh_self_knowledge() const {
    seed_self_knowledge(false);
}

bool NativeTrainer::train_system1(std::size_t max_examples) {
    return run_native_memory_train(max_examples);
}

bool NativeTrainer::run_native_memory_train(std::size_t max_examples) {
    const StorageLayout layout = discover_storage_layout();
    layout.ensure_directories();
    init_model();
    if (kb_ != nullptr) {
        kb_->clear();
        seed_training_bootstrap_facts(*kb_);
    }
    if (!fs::exists(layout.training_data_path())) {
        std::cerr << "[Trainer] Training data not found at " << layout.training_data_path() << '\n';
        return false;
    }

    std::cout << "[Workflow native-memory-train] ingesting " << layout.training_data_path() << std::endl;
    trained_examples_ = 0;
    visual_examples_ = 0;
    average_output_length_ = 0.0;
    response_token_histogram_.clear();

    bool any_loaded = false;
    for (int epoch = 0; epoch < std::max(1, epochs_); ++epoch) {
        std::cout << "[Trainer] Epoch " << (epoch + 1) << '/' << std::max(1, epochs_) << std::endl;
        if (!load_and_extract_memories(layout.training_data_path(), max_examples)) {
            return any_loaded;
        }
        any_loaded = true;
    }

    const CorpusAuditReport audit = run_corpus_audit(layout.training_data_path());
    std::cout << "[Workflow corpus-audit] " << audit.summary() << std::endl;
    if (audit.has_blocking_issues()) {
        std::cerr << "[Workflow native-memory-train] audit detected blocking corpus issues. "
                  << "See " << layout.corpus_truth_report_path() << '\n';
        return false;
    }

    if (!save_weights(layout.weights_path())) {
        std::cerr << "[Trainer] Failed to persist weight summary.\n";
        return false;
    }
    if (!kb_->save_model(layout.model_path())) {
        std::cerr << "[Trainer] Failed to persist knowledge base.\n";
        return false;
    }

    std::cout << "[Workflow native-memory-train] finished. Examples=" << dataset_.size()
              << ", avg_output_length=" << std::fixed << std::setprecision(1) << average_output_length_
              << ", visuals=" << visual_examples_ << std::endl;
    return true;
}

CorpusAuditReport NativeTrainer::run_corpus_audit(const fs::path& dataset_path) {
    const StorageLayout layout = discover_storage_layout();
    layout.ensure_directories();
    init_model();
    CorpusAuditor auditor(corpus_store_, layout);
    const fs::path target_dataset = dataset_path.empty() ? layout.training_data_path() : dataset_path;
    const CorpusAuditReport report = auditor.audit(target_dataset, layout.coverage_report_path());
    (void)auditor.write_report(layout.corpus_truth_report_path(), report);
    return report;
}

NativeTrainer::AdapterTrainingReport NativeTrainer::run_adapter_training() const {
    return run_adapter_training(AdapterTrainingRequest{});
}

NativeTrainer::AdapterTrainingReport NativeTrainer::run_adapter_training(
    const AdapterTrainingRequest& request) const {
    AdapterTrainingReport report;
    const StorageLayout layout = discover_storage_layout();
    layout.ensure_directories();

    const fs::path dataset_path = request.dataset_path.empty() ? layout.sft_dataset_path() : request.dataset_path;
    const fs::path output_dir = request.output_dir.empty()
        ? (layout.adapters_dir() / "qwen2_5_3b_instruct_cognos")
        : request.output_dir;
    report.dataset_path = dataset_path;
    report.output_dir = output_dir;

    const fs::path script = layout.repo_root / "tools" / "train_local_adapter.py";
    if (!fs::exists(script)) {
        report.status_message = "adapter training script missing at " + script.string();
        return report;
    }

    std::ostringstream command;
    command << shell_escape(std::string(build_config::python_executable))
            << ' ' << shell_escape(script.string())
            << " --storage-root " << shell_escape(layout.storage_root.string())
            << " --output-dir " << shell_escape(output_dir.string())
            << " --sft-output " << shell_escape(dataset_path.string())
            << " --base-model-id " << shell_escape(request.base_model_id)
            << " --runtime-model-repo " << shell_escape(request.runtime_model_repo)
            << " --runtime-quant " << shell_escape(request.runtime_quantization)
            << " --iters " << request.iterations
            << " --batch-size " << request.batch_size
            << " --max-seq-length " << request.max_seq_length;
    if (request.dry_run) {
        command << " --dry-run";
    }
    command << " 2>&1";

    std::cout << "[Workflow adapter-train] starting MLX adapter pipeline" << std::endl;
    FILE* pipe = open_pipe(command.str());
    const std::string output = read_pipe_output(pipe);
    report.exit_code = close_pipe(pipe);
    report.ok = report.exit_code == 0;
    report.status_message = trim(output);

    if (!report.status_message.empty()) {
        std::cout << report.status_message << std::endl;
    }
    if (report.ok) {
        std::cout << "[Workflow adapter-train] completed" << std::endl;
    } else {
        std::cout << "[Workflow adapter-train] failed with exit code " << report.exit_code << std::endl;
    }
    return report;
}

bool NativeTrainer::save_weights(const fs::path& path) const {
    std::error_code ec;
    fs::create_directories(path.parent_path(), ec);
    std::ofstream out(path, std::ios::binary);
    if (!out.is_open()) {
        return false;
    }
    out.write(reinterpret_cast<const char*>(&kWeightsMagic), sizeof(kWeightsMagic));
    out.write(reinterpret_cast<const char*>(&kWeightsVersion), sizeof(kWeightsVersion));
    out.write(reinterpret_cast<const char*>(&learning_rate_), sizeof(learning_rate_));
    out.write(reinterpret_cast<const char*>(&epochs_), sizeof(epochs_));
    const std::uint64_t trained = static_cast<std::uint64_t>(trained_examples_);
    const std::uint64_t visuals = static_cast<std::uint64_t>(visual_examples_);
    out.write(reinterpret_cast<const char*>(&trained), sizeof(trained));
    out.write(reinterpret_cast<const char*>(&visuals), sizeof(visuals));
    out.write(reinterpret_cast<const char*>(&average_output_length_), sizeof(average_output_length_));
    write_token_map(out, response_token_histogram_);
    return static_cast<bool>(out);
}

bool NativeTrainer::load_weights(const fs::path& path) {
    std::ifstream in(path, std::ios::binary);
    if (!in.is_open()) {
        return false;
    }
    std::uint32_t magic = 0;
    std::uint32_t version = 0;
    if (!in.read(reinterpret_cast<char*>(&magic), sizeof(magic)) ||
        !in.read(reinterpret_cast<char*>(&version), sizeof(version)) ||
        magic != kWeightsMagic || version > kWeightsVersion) {
        return false;
    }

    double persisted_lr = learning_rate_;
    int persisted_epochs = epochs_;
    std::uint64_t trained = 0;
    std::uint64_t visuals = 0;
    if (!in.read(reinterpret_cast<char*>(&persisted_lr), sizeof(persisted_lr)) ||
        !in.read(reinterpret_cast<char*>(&persisted_epochs), sizeof(persisted_epochs)) ||
        !in.read(reinterpret_cast<char*>(&trained), sizeof(trained)) ||
        !in.read(reinterpret_cast<char*>(&visuals), sizeof(visuals)) ||
        !in.read(reinterpret_cast<char*>(&average_output_length_), sizeof(average_output_length_)) ||
        !read_token_map(in, response_token_histogram_)) {
        return false;
    }

    learning_rate_ = persisted_lr;
    epochs_ = persisted_epochs;
    trained_examples_ = static_cast<std::size_t>(trained);
    visual_examples_ = static_cast<std::size_t>(visuals);
    return true;
}

std::string NativeTrainer::generate_response(const std::string& instruction,
                                            ResponseMode mode) const {
    const auto command_catalog = load_command_catalog();
    if (const auto match = match_command_catalog_query(instruction, command_catalog);
        match.has_value() && match->score >= 0.72 && mode != ResponseMode::LocalModelOnly) {
        return command_match_response(*match);
    }

    const bool allow_local = mode != ResponseMode::NativeOnly;
    const bool allow_native = mode != ResponseMode::LocalModelOnly;
    const bool strict_grounding = instruction_requests_strict_grounding(instruction);
    const bool retrieval_preferred = strict_grounding || local_model_ == nullptr || !allow_local;
    const auto visual_features = extract_visual_features(instruction);
    const auto matches = retrieval_preferred
        ? kb_->retrieve_relevant_detailed(instruction, visual_features, 3)
        : std::vector<RetrievedMemory>{};
    const auto corpus_matches = (retrieval_preferred && corpus_store_ != nullptr)
        ? corpus_store_->search_chunks(instruction, 3)
        : std::vector<CorpusSearchResult>{};

    if (allow_local && local_model_ != nullptr) {
        ChatResponse response;
        if (strict_grounding && (!matches.empty() || !corpus_matches.empty())) {
            std::ostringstream evidence;
            for (std::size_t index = 0; index < matches.size(); ++index) {
                evidence << "[graph evidence " << (index + 1) << "] "
                         << matches[index].node.content << '\n';
            }
            for (std::size_t index = 0; index < corpus_matches.size(); ++index) {
                evidence << "[corpus evidence " << (index + 1) << "] "
                         << corpus_matches[index].document.title << ": "
                         << corpus_matches[index].chunk.content.substr(0, 420) << '\n';
            }

            response = local_model_->chat({
                {"system",
                 "You are Cognos. Answer only from the supplied evidence. "
                 "If evidence is weak, say so. Reply with exactly one final answer prefixed by 'FINAL:'."},
                {"user",
                 "Objective:\n" + instruction +
                     "\n\nEvidence:\n" + evidence.str() +
                     "\nAnswer in one grounded voice. Mention uncertainty if evidence is weak."}},
                {.max_tokens = eval_mode_enabled() ? 80 : 192,
                 .context_size = 4096,
                 .temperature = 0.05F});
        } else {
            response = local_model_->chat({
                {"system",
                 "You are Cognos, a broadly useful local assistant. "
                 "Answer the user's question directly and helpfully. "
                 "Do not invent Cognos-specific commands, file paths, or project facts unless they are explicitly provided. "
                 "If the question asks for a very specific factual identification and you are unsure, say you are unsure instead of inventing a name, office-holder, or title. "
                 "For general questions, you may answer from general knowledge. "
                 "Reply with exactly one final answer prefixed by 'FINAL:'."},
                {"user",
                 "Objective:\n" + instruction +
                     "\nProvide a concise helpful answer in one Cognos voice."}},
                {.max_tokens = eval_mode_enabled() ? 80 : 192,
                 .context_size = 4096,
                 .temperature = 0.10F});
        }
        if (response.ok && !response.text.empty()) {
            return response.text;
        }
    }

    if (!allow_native && allow_local) {
        const RuntimeHealth health = local_model_ != nullptr ? local_model_->health() : RuntimeHealth{};
        if (!health.ok) {
            return "Local model runtime unavailable: " + health.detail;
        }
        return "Local model is available, but I could not produce a reliable answer this time.";
    }

    if (allow_native && !matches.empty()) {
        std::vector<std::string> touched_ids;
        for (const auto& match : matches) {
            touched_ids.push_back(match.node.id);
        }
        kb_->note_memory_access(touched_ids);

        if (!matches.front().node.prompt.empty()) {
            return matches.front().node.content;
        }

        std::ostringstream oss;
        oss << matches.front().node.content;
        if (!matches.front().reason.empty()) {
            oss << "\n[retrieval] " << matches.front().reason;
        }
        for (std::size_t index = 1; index < matches.size(); ++index) {
            if (matches[index].node.prompt.empty() && matches[index].node.content != matches.front().node.content) {
                oss << '\n' << matches[index].node.content;
            }
        }
        return oss.str();
    }

    if (allow_native && !corpus_matches.empty()) {
        std::ostringstream oss;
        const auto& primary = corpus_matches.front();
        oss << primary.chunk.content;
        if (!primary.document.title.empty()) {
            oss << "\n[source] " << primary.document.title;
            if (!primary.document.author.empty()) {
                oss << " by " << primary.document.author;
            }
        }
        for (std::size_t index = 1; index < corpus_matches.size(); ++index) {
            if (corpus_matches[index].chunk.content == primary.chunk.content) {
                continue;
            }
            oss << "\n[also] " << corpus_matches[index].chunk.content.substr(0, 240);
        }
        return oss.str();
    }

    if (allow_native && !response_token_histogram_.empty()) {
        const auto it = std::max_element(
            response_token_histogram_.begin(), response_token_histogram_.end(),
            [](const auto& lhs, const auto& rhs) { return lhs.second < rhs.second; });
        return "I do not have a direct memory for that yet. My strongest learned response token is '" + it->first +
               "'. Try `train` or ask about something closer to the dataset.";
    }

    return "I do not have enough memory yet. Train me first, or ask me to look at the screen.";
}

void NativeTrainer::run_comprehensive_tests() const {
    std::cout << "\n--- Workflow hybrid-eval ---\n";
    const ScopedEnvVar eval_mode("COGNOS_EVAL_MODE", "1");
    EvalRunner eval_runner;
    const auto suite = eval_runner.build_default_suite();
    std::cout << "suite-size: " << suite.size() << '\n';
    const EvaluationMatrix matrix = eval_runner.run_workflow_matrix(*this);
    auto print_summary = [](const std::string& label, const EvaluationSummary& summary) {
        std::cout << label << ": " << summary.passed << '/' << summary.total;
        if (summary.skipped > 0) {
            std::cout << " (skipped " << summary.skipped << ")";
        }
        if (summary.abstained > 0) {
            std::cout << " abstained=" << summary.abstained;
        }
        std::cout << '\n';
        if (!summary.category_scores.empty()) {
            std::cout << "  by-category:\n";
            for (const auto& [category, score] : summary.category_scores) {
                std::cout << "    " << category << ": " << score.first << '/' << score.second << '\n';
            }
        }
        if (!summary.failing_prompts.empty()) {
            std::cout << "  failing-prompts (" << summary.failing_prompts.size() << "):";
            for (std::size_t index = 0; index < std::min<std::size_t>(summary.failing_prompts.size(), 12); ++index) {
                std::cout << ' ' << summary.failing_prompts[index];
            }
            if (summary.failing_prompts.size() > 12) {
                std::cout << " ...";
            }
            std::cout << '\n';
        }
        if (!summary.abstained_prompts.empty()) {
            std::cout << "  abstained-prompts (" << summary.abstained_prompts.size() << "):";
            for (std::size_t index = 0; index < std::min<std::size_t>(summary.abstained_prompts.size(), 12); ++index) {
                std::cout << ' ' << summary.abstained_prompts[index];
            }
            if (summary.abstained_prompts.size() > 12) {
                std::cout << " ...";
            }
            std::cout << '\n';
        }
        if (!summary.failures.empty()) {
            std::cout << "  sample-failures:\n";
            for (std::size_t index = 0; index < std::min<std::size_t>(summary.failures.size(), 6); ++index) {
                const auto& failure = summary.failures[index];
                std::cout << "    [" << failure.category << "] " << failure.prompt << '\n';
                if (failure.expect_abstention) {
                    std::cout << "      expected: abstention\n";
                } else if (!failure.expected_keywords.empty()) {
                    std::cout << "      expected:";
                    for (const auto& keyword : failure.expected_keywords) {
                        std::cout << ' ' << keyword;
                    }
                    std::cout << (failure.require_all_keywords ? " (all)\n" : " (any)\n");
                }
                std::string compact_answer = failure.answer;
                std::replace(compact_answer.begin(), compact_answer.end(), '\n', ' ');
                if (compact_answer.size() > 180) {
                    compact_answer = compact_answer.substr(0, 180) + "...";
                }
                std::cout << "      got: " << compact_answer << '\n';
            }
        }
    };

    print_summary("native-only", matrix.native_only);
    print_summary("local-model-only", matrix.local_model_only);
    print_summary("hybrid", matrix.hybrid);
    if (!matrix.local_model_available) {
        std::cout << "local-model-only skipped because no GGUF runtime is active\n";
    }
}

void NativeTrainer::apply_jaynesian_evidence(Tensor& logits, const std::string& logic_constraint) const {
    if (logits.data.empty()) {
        return;
    }
    double current_db = JaynesianConfidence::prob_to_db(std::clamp(static_cast<double>(logits.data.front()), 0.001, 0.999));
    const double evidence = logic_constraint.empty() ? 0.0 : 1.5;
    current_db = JaynesianConfidence::update_belief(current_db, evidence);
    logits.data.front() = static_cast<float>(JaynesianConfidence::db_to_prob(current_db));
}

std::size_t NativeTrainer::training_example_count() const { return trained_examples_; }
std::size_t NativeTrainer::visual_example_count() const { return visual_examples_; }
double NativeTrainer::average_output_length() const { return average_output_length_; }
std::shared_ptr<KnowledgeBase> NativeTrainer::knowledge_base() const { return kb_; }
std::shared_ptr<CorpusStore> NativeTrainer::corpus_store() const { return corpus_store_; }
std::shared_ptr<LocalModelRuntime> NativeTrainer::local_model() const { return local_model_; }
std::shared_ptr<AdapterManager> NativeTrainer::adapter_manager() const { return adapter_manager_; }

void NativeTrainer::seed_self_knowledge(bool update_corpus_store) const {
    if (kb_ == nullptr) {
        return;
    }
    const StorageLayout layout = discover_storage_layout();
    SelfKnowledgeSeeder seeder(layout);
    (void)seeder.seed(*kb_, update_corpus_store ? corpus_store_ : nullptr);
}

void NativeTrainer::seed_reliable_knowledge(bool update_corpus_store) const {
    if (kb_ == nullptr) {
        return;
    }
    const StorageLayout layout = discover_storage_layout();
    ReliableKnowledgeSeeder seeder(layout);
    (void)seeder.seed(*kb_, update_corpus_store ? corpus_store_ : nullptr);
}

std::vector<float> NativeTrainer::extract_visual_features(const std::string& instruction) {
    std::vector<float> features;
    const std::regex rich_pattern(
        R"(R:([0-9]*\.?[0-9]+)\s+G:([0-9]*\.?[0-9]+)\s+B:([0-9]*\.?[0-9]+)\s+E:([0-9]*\.?[0-9]+)\s+L:([0-9]*\.?[0-9]+)\s+C:([0-9]*\.?[0-9]+)\s+A:([0-9]*\.?[0-9]+)\s+X:([0-9]*\.?[0-9]+)\s+Y:([0-9]*\.?[0-9]+))");
    const std::regex legacy_pattern(
        R"(R:([0-9]*\.?[0-9]+)\s+G:([0-9]*\.?[0-9]+)\s+B:([0-9]*\.?[0-9]+)\s+E:([0-9]*\.?[0-9]+))");
    std::smatch match;
    if (std::regex_search(instruction, match, rich_pattern)) {
        for (std::size_t index = 1; index <= 9; ++index) {
            features.push_back(std::stof(match[index].str()));
        }
        return features;
    }
    if (std::regex_search(instruction, match, legacy_pattern)) {
        for (std::size_t index = 1; index <= 4; ++index) {
            features.push_back(std::stof(match[index].str()));
        }
        const float brightness = (features[0] + features[1] + features[2]) / 3.0F;
        const float colorfulness =
            std::max({features[0], features[1], features[2]}) -
            std::min({features[0], features[1], features[2]});
        features.push_back(brightness);
        features.push_back(colorfulness);
        features.push_back(0.05F);
        features.push_back(0.5F);
        features.push_back(0.5F);
    }
    return features;
}

bool NativeTrainer::extract_json_string_field(const std::string& line,
                                              const std::string& key,
                                              std::string& value) {
    const std::string quoted_key = '"' + key + '"';
    const std::size_t key_pos = line.find(quoted_key);
    if (key_pos == std::string::npos) {
        return false;
    }

    std::size_t cursor = line.find(':', key_pos + quoted_key.size());
    if (cursor == std::string::npos) {
        return false;
    }
    ++cursor;
    while (cursor < line.size() && std::isspace(static_cast<unsigned char>(line[cursor]))) {
        ++cursor;
    }
    if (cursor >= line.size() || line[cursor] != '"') {
        return false;
    }
    ++cursor;

    value.clear();
    bool escaped = false;
    for (; cursor < line.size(); ++cursor) {
        const char ch = line[cursor];
        if (escaped) {
            switch (ch) {
                case 'n': value.push_back('\n'); break;
                case 't': value.push_back('\t'); break;
                case 'r': value.push_back('\r'); break;
                case '"': value.push_back('"'); break;
                case '\\': value.push_back('\\'); break;
                default: value.push_back(ch); break;
            }
            escaped = false;
            continue;
        }
        if (ch == '\\') {
            escaped = true;
            continue;
        }
        if (ch == '"') {
            return true;
        }
        value.push_back(ch);
    }
    return false;
}

std::vector<std::string> NativeTrainer::tokenize(const std::string& text) {
    std::string normalized;
    normalized.reserve(text.size());
    for (const unsigned char ch : text) {
        normalized.push_back(std::isalnum(ch) ? static_cast<char>(std::tolower(ch)) : ' ');
    }
    std::istringstream iss(normalized);
    std::vector<std::string> tokens;
    std::string token;
    while (iss >> token) {
        if (token.size() > 1) {
            tokens.push_back(token);
        }
    }
    return tokens;
}

std::string NativeTrainer::shell_escape(const std::string& value) {
#if defined(_WIN32)
    std::string escaped = "\"";
    for (const char ch : value) {
        if (ch == '"') {
            escaped += "\\\"";
        } else {
            escaped.push_back(ch);
        }
    }
    escaped += "\"";
    return escaped;
#else
    std::string escaped = "'";
    for (const char ch : value) {
        if (ch == '\'') {
            escaped += "'\\''";
        } else {
            escaped.push_back(ch);
        }
    }
    escaped += "'";
    return escaped;
#endif
}

} // namespace cognos
