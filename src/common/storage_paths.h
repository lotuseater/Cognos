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
    [[nodiscard]] std::filesystem::path model_path() const;
    [[nodiscard]] std::filesystem::path weights_path() const;
    [[nodiscard]] std::filesystem::path corpus_db_path() const;
    [[nodiscard]] std::filesystem::path dense_index_path() const;
    [[nodiscard]] std::filesystem::path coverage_report_path() const;
    [[nodiscard]] std::filesystem::path ocr_cache_dir() const;
    [[nodiscard]] std::filesystem::path local_models_dir() const;
    void ensure_directories() const;
};

[[nodiscard]] StorageLayout discover_storage_layout(
    const std::filesystem::path& start = std::filesystem::current_path());

[[nodiscard]] std::string storage_summary(const StorageLayout& layout);

} // namespace cognos
