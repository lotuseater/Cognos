#include "training/trainer.h"

#include "common/storage_paths.h"
#include "common/text_utils.h"
#include "corpus/corpus_store.h"
#include "core/probability.h"
#include "runtime/local_model_runtime.h"
#include "training/adapter_manager.h"
#include "training/corpus_ingestor.h"
#include "training/eval_runner.h"
#include "training/memory_consolidator.h"

#include <algorithm>
#include <cctype>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <regex>
#include <sstream>

namespace cognos {
namespace fs = std::filesystem;

namespace {
constexpr std::uint32_t kWeightsMagic = 0x43574754; // CWGT
constexpr std::uint32_t kWeightsVersion = 1;
constexpr std::size_t kTrainingProgressReportEvery = 1000;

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
    (void)ingestor.write_coverage_report(layout.coverage_report_path(), ingest_report);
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
              << ", procedural=" << consolidation.procedural_memories;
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
    AdapterManager adapter_manager(layout.models_dir / "adapters");
    std::cout << "[Trainer] " << adapter_manager.status_summary() << std::endl;
}

bool NativeTrainer::train_system1(std::size_t max_examples) {
    const StorageLayout layout = discover_storage_layout();
    layout.ensure_directories();
    init_model();
    if (!fs::exists(layout.training_data_path())) {
        std::cerr << "[Trainer] Training data not found at " << layout.training_data_path() << '\n';
        return false;
    }

    std::cout << "[Trainer] Training from " << layout.training_data_path() << std::endl;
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

    if (!save_weights(layout.weights_path())) {
        std::cerr << "[Trainer] Failed to persist weight summary.\n";
        return false;
    }
    if (!kb_->save_model(layout.model_path())) {
        std::cerr << "[Trainer] Failed to persist knowledge base.\n";
        return false;
    }

    std::cout << "[Trainer] Training finished. Examples=" << dataset_.size()
              << ", avg_output_length=" << std::fixed << std::setprecision(1) << average_output_length_
              << ", visuals=" << visual_examples_ << std::endl;
    return true;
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

std::string NativeTrainer::generate_response(const std::string& instruction) const {
    const auto visual_features = extract_visual_features(instruction);
    const auto matches = kb_->retrieve_relevant_detailed(instruction, visual_features, 3);
    const auto corpus_matches = corpus_store_ != nullptr
        ? corpus_store_->search_chunks(instruction, 3)
        : std::vector<CorpusSearchResult>{};

    if (local_model_ != nullptr && (!matches.empty() || !corpus_matches.empty())) {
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

        const ChatResponse response = local_model_->chat({
            {"user",
             "Objective:\n" + instruction +
                 "\n\nEvidence:\n" + evidence.str() +
                 "\nAnswer in one grounded voice. Mention uncertainty if evidence is weak."}},
            {.max_tokens = 192, .context_size = 4096, .temperature = 0.15F});
        if (response.ok && !response.text.empty()) {
            return response.text;
        }
    }

    if (!matches.empty()) {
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

    if (!corpus_matches.empty()) {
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

    if (!response_token_histogram_.empty()) {
        const auto it = std::max_element(
            response_token_histogram_.begin(), response_token_histogram_.end(),
            [](const auto& lhs, const auto& rhs) { return lhs.second < rhs.second; });
        return "I do not have a direct memory for that yet. My strongest learned response token is '" + it->first +
               "'. Try `train` or ask about something closer to the dataset.";
    }

    return "I do not have enough memory yet. Train me first, or ask me to look at the screen.";
}

void NativeTrainer::run_comprehensive_tests() const {
    std::cout << "\n--- Cognos native evaluation ---\n";
    EvalRunner eval_runner;
    const EvaluationSummary summary = eval_runner.run_native_suite(*this);
    std::cout << "Native evaluation score: " << summary.passed << '/' << summary.total << '\n';
    if (!summary.failing_prompts.empty()) {
        std::cout << "Failing prompts:";
        for (const auto& prompt : summary.failing_prompts) {
            std::cout << ' ' << prompt;
        }
        std::cout << '\n';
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
std::shared_ptr<CorpusStore> NativeTrainer::corpus_store() const { return corpus_store_; }
std::shared_ptr<LocalModelRuntime> NativeTrainer::local_model() const { return local_model_; }

std::vector<float> NativeTrainer::extract_visual_features(const std::string& instruction) {
    std::vector<float> features;
    const std::regex pattern(R"(R:([0-9]*\.?[0-9]+)\s+G:([0-9]*\.?[0-9]+)\s+B:([0-9]*\.?[0-9]+)\s+E:([0-9]*\.?[0-9]+))");
    std::smatch match;
    if (std::regex_search(instruction, match, pattern)) {
        for (std::size_t index = 1; index <= 4; ++index) {
            features.push_back(std::stof(match[index].str()));
        }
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

} // namespace cognos
