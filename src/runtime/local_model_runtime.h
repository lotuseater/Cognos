#pragma once

#include "common/storage_paths.h"

#include <filesystem>
#include <memory>
#include <string>
#include <vector>

namespace cognos {

struct ChatMessage {
    std::string role;
    std::string content;
};

struct ChatOptions {
    int max_tokens = 192;
    int context_size = 4096;
    float temperature = 0.2F;
};

struct ChatResponse {
    bool ok = false;
    std::string text;
    std::string backend;
    std::string error_message;
};

struct EmbeddingResponse {
    bool ok = false;
    std::vector<std::vector<float>> vectors;
    std::string backend;
    std::string error_message;
};

struct RuntimeHealth {
    bool ok = false;
    std::string backend;
    std::string status;
    std::string detail;
    std::filesystem::path model_path;
    std::string model_id;
    std::string quantization;
    std::filesystem::path adapter_path;
    std::string adapter_name;
};

class LocalModelRuntime {
public:
    virtual ~LocalModelRuntime() = default;

    [[nodiscard]] virtual ChatResponse chat(const std::vector<ChatMessage>& messages,
                                            const ChatOptions& options = {}) const = 0;
    [[nodiscard]] virtual EmbeddingResponse embed(const std::vector<std::string>& texts) const = 0;
    [[nodiscard]] virtual RuntimeHealth health() const = 0;
};

class LlamaCppRuntime final : public LocalModelRuntime {
public:
    explicit LlamaCppRuntime(const StorageLayout& layout);

    [[nodiscard]] ChatResponse chat(const std::vector<ChatMessage>& messages,
                                    const ChatOptions& options = {}) const override;
    [[nodiscard]] EmbeddingResponse embed(const std::vector<std::string>& texts) const override;
    [[nodiscard]] RuntimeHealth health() const override;

private:
    std::filesystem::path llama_cli_path_;
    std::filesystem::path llama_embedding_path_;
    std::filesystem::path model_path_;
    std::filesystem::path adapter_path_;
    std::string model_id_;
    std::string quantization_;
    std::string adapter_name_;
    std::string adapter_warning_;

    [[nodiscard]] static std::filesystem::path find_executable(const char* env_name,
                                                               const std::string& fallback_name);
    [[nodiscard]] static std::filesystem::path find_model_path(const StorageLayout& layout);
    [[nodiscard]] static std::string render_prompt(const std::vector<ChatMessage>& messages);
    [[nodiscard]] static std::string trim(std::string value);
    [[nodiscard]] static std::string shell_escape(const std::string& value);
    [[nodiscard]] static std::vector<float> hash_embedding(const std::string& text);
};

[[nodiscard]] std::shared_ptr<LocalModelRuntime> make_default_local_model_runtime(
    const StorageLayout& layout = discover_storage_layout());

} // namespace cognos
