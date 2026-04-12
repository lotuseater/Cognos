#pragma once

#include "training/corpus_audit.h"

#include "memory/knowledge_base.h"

#include <filesystem>
#include <memory>
#include <string>
#include <unordered_map>
#include <vector>

namespace cognos {

class CorpusStore;
class LocalModelRuntime;
class AdapterManager;

class Tensor {
public:
    std::vector<float> data;
    explicit Tensor(std::size_t size = 0, float fill = 0.0F);
    explicit Tensor(std::vector<float> values);
};

struct TrainingExample {
    std::string instruction;
    std::string output;
    std::vector<float> visual_features;
    MemoryMetadata metadata;
};

class Dataset {
public:
    void add_example(const TrainingExample& example);
    void clear();
    [[nodiscard]] const std::vector<TrainingExample>& get_examples() const;
    [[nodiscard]] std::size_t size() const;

private:
    std::vector<TrainingExample> examples_;
};

class NativeTrainer {
public:
    enum class ResponseMode {
        NativeOnly,
        LocalModelOnly,
        Hybrid
    };

    struct AdapterTrainingRequest {
        std::filesystem::path dataset_path;
        std::filesystem::path output_dir;
        std::string base_model_id = "Qwen/Qwen2.5-3B-Instruct";
        std::string runtime_model_repo = "Qwen/Qwen2.5-3B-Instruct-GGUF";
        std::string runtime_quantization = "Q4_K_M";
        int iterations = 120;
        int batch_size = 1;
        int max_seq_length = 2048;
        bool dry_run = false;
    };

    struct AdapterTrainingReport {
        bool ok = false;
        std::string workflow = "adapter-train";
        std::filesystem::path dataset_path;
        std::filesystem::path output_dir;
        std::string status_message;
        int exit_code = -1;
    };

    explicit NativeTrainer(std::shared_ptr<KnowledgeBase> kb_ptr,
                           double lr = 0.01,
                           int epochs = 1);

    bool load_and_extract_memories(const std::filesystem::path& filepath,
                                   std::size_t max_examples = 0);
    void init_model();
    void refresh_self_knowledge() const;
    bool train_system1(std::size_t max_examples = 0);
    bool run_native_memory_train(std::size_t max_examples = 0);
    [[nodiscard]] CorpusAuditReport run_corpus_audit(
        const std::filesystem::path& dataset_path = {});
    [[nodiscard]] AdapterTrainingReport run_adapter_training() const;
    [[nodiscard]] AdapterTrainingReport run_adapter_training(
        const AdapterTrainingRequest& request) const;
    bool save_weights(const std::filesystem::path& path) const;
    bool load_weights(const std::filesystem::path& path);

    [[nodiscard]] std::string generate_response(const std::string& instruction,
                                                ResponseMode mode = ResponseMode::Hybrid) const;
    [[nodiscard]] std::shared_ptr<KnowledgeBase> knowledge_base() const;
    [[nodiscard]] std::shared_ptr<CorpusStore> corpus_store() const;
    [[nodiscard]] std::shared_ptr<LocalModelRuntime> local_model() const;
    [[nodiscard]] std::shared_ptr<AdapterManager> adapter_manager() const;
    void run_comprehensive_tests() const;
    void apply_jaynesian_evidence(Tensor& logits, const std::string& logic_constraint) const;

    [[nodiscard]] std::size_t training_example_count() const;
    [[nodiscard]] std::size_t visual_example_count() const;
    [[nodiscard]] double average_output_length() const;

private:
    Dataset dataset_;
    double learning_rate_;
    int epochs_;
    std::shared_ptr<KnowledgeBase> kb_;
    std::size_t trained_examples_ = 0;
    std::size_t visual_examples_ = 0;
    double average_output_length_ = 0.0;
    std::unordered_map<std::string, std::size_t> response_token_histogram_;
    std::shared_ptr<CorpusStore> corpus_store_;
    std::shared_ptr<LocalModelRuntime> local_model_;
    std::shared_ptr<AdapterManager> adapter_manager_;

    void seed_self_knowledge(bool update_corpus_store) const;
    void seed_reliable_knowledge(bool update_corpus_store) const;

    static std::vector<float> extract_visual_features(const std::string& instruction);
    static bool extract_json_string_field(const std::string& line,
                                          const std::string& key,
                                          std::string& value);
    static std::vector<std::string> tokenize(const std::string& text);
    static std::string shell_escape(const std::string& value);
};

} // namespace cognos
