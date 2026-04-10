#pragma once

#include "memory/knowledge_base.h"

#include <filesystem>
#include <memory>
#include <string>
#include <unordered_map>
#include <vector>

namespace cognos {

class CorpusStore;
class LocalModelRuntime;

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
    explicit NativeTrainer(std::shared_ptr<KnowledgeBase> kb_ptr,
                           double lr = 0.01,
                           int epochs = 1);

    bool load_and_extract_memories(const std::filesystem::path& filepath,
                                   std::size_t max_examples = 0);
    void init_model();
    bool train_system1(std::size_t max_examples = 0);
    bool save_weights(const std::filesystem::path& path) const;
    bool load_weights(const std::filesystem::path& path);

    [[nodiscard]] std::string generate_response(const std::string& instruction) const;
    [[nodiscard]] std::shared_ptr<CorpusStore> corpus_store() const;
    [[nodiscard]] std::shared_ptr<LocalModelRuntime> local_model() const;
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

    static std::vector<float> extract_visual_features(const std::string& instruction);
    static bool extract_json_string_field(const std::string& line,
                                          const std::string& key,
                                          std::string& value);
    static std::vector<std::string> tokenize(const std::string& text);
};

} // namespace cognos
