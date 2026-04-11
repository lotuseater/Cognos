#pragma once

#include "common/storage_paths.h"

#include <filesystem>
#include <optional>
#include <string>
#include <vector>

namespace cognos {

struct ModelArtifact {
    std::filesystem::path path;
    std::string model_id;
    std::string quantization;
    std::string format;

    [[nodiscard]] bool exists() const { return !path.empty(); }
};

struct AdapterArtifact {
    std::filesystem::path path;
    std::string name;
    std::string base_model_id;
    std::string runtime_model_id;
    std::string format;
    bool runtime_compatible = false;
};

struct AdapterState {
    ModelArtifact base_model;
    ModelArtifact runtime_model;
    std::vector<AdapterArtifact> installed_adapters;
    std::optional<AdapterArtifact> active_adapter;
    std::string status;
    std::string detail;
};

class AdapterManager {
public:
    explicit AdapterManager(StorageLayout layout = discover_storage_layout());

    [[nodiscard]] bool adapters_available() const;
    [[nodiscard]] std::vector<AdapterArtifact> installed_adapters() const;
    [[nodiscard]] std::optional<AdapterArtifact> active_adapter() const;
    [[nodiscard]] AdapterState resolve_state() const;
    [[nodiscard]] std::string status_summary() const;
    [[nodiscard]] StorageLayout storage_layout() const;

    [[nodiscard]] static std::string infer_model_id(const std::filesystem::path& path);
    [[nodiscard]] static std::string infer_quantization(const std::filesystem::path& path);

private:
    StorageLayout layout_;

    [[nodiscard]] ModelArtifact discover_base_model() const;
    [[nodiscard]] ModelArtifact discover_runtime_model() const;
    [[nodiscard]] std::optional<AdapterArtifact> resolve_active_adapter(
        const std::vector<AdapterArtifact>& adapters) const;
    [[nodiscard]] static std::string read_text_file(const std::filesystem::path& path);
    [[nodiscard]] static bool extract_json_string_field(const std::string& text,
                                                        const std::string& key,
                                                        std::string& value);
};

} // namespace cognos
