#pragma once

#include <filesystem>
#include <string>

namespace cognos {

struct StorageLayout {
    std::filesystem::path repo_root;
    std::filesystem::path storage_root;
    std::filesystem::path data_dir;
    std::filesystem::path models_dir;

    [[nodiscard]] std::filesystem::path training_data_path() const;
    [[nodiscard]] std::filesystem::path dataset_coverage_report_path() const;
    [[nodiscard]] std::filesystem::path sft_dataset_path() const;
    [[nodiscard]] std::filesystem::path sft_dataset_dir() const;
    [[nodiscard]] std::filesystem::path mission_traces_path() const;
    [[nodiscard]] std::filesystem::path model_path() const;
    [[nodiscard]] std::filesystem::path weights_path() const;
    [[nodiscard]] std::filesystem::path corpus_db_path() const;
    [[nodiscard]] std::filesystem::path dense_index_path() const;
    [[nodiscard]] std::filesystem::path coverage_report_path() const;
    [[nodiscard]] std::filesystem::path corpus_truth_report_path() const;
    [[nodiscard]] std::filesystem::path ocr_cache_dir() const;
    [[nodiscard]] std::filesystem::path visual_replay_dir() const;
    [[nodiscard]] std::filesystem::path local_models_dir() const;
    [[nodiscard]] std::filesystem::path active_runtime_model_path() const;
    [[nodiscard]] std::filesystem::path base_models_dir() const;
    [[nodiscard]] std::filesystem::path adapters_dir() const;
    [[nodiscard]] std::filesystem::path active_adapter_path() const;
    [[nodiscard]] std::filesystem::path vision_models_dir() const;
    [[nodiscard]] std::filesystem::path active_vision_model_path() const;
    void ensure_directories() const;
};

[[nodiscard]] StorageLayout discover_storage_layout(
    const std::filesystem::path& start = std::filesystem::current_path());

[[nodiscard]] std::string storage_summary(const StorageLayout& layout);

} // namespace cognos
