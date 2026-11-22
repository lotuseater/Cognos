#include "runtime/local_model_runtime.h"
#include "runtime/local_model_output.h"

#include "common/text_utils.h"
#include "training/adapter_manager.h"

#include <algorithm>
#include <array>
#include <atomic>
#include <cctype>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <numeric>
#include <sstream>

namespace cognos {
namespace fs = std::filesystem;

namespace {

constexpr std::size_t kFallbackEmbeddingDim = 128;
std::atomic<std::uint64_t> g_prompt_file_counter{0};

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

std::string read_text_file(const fs::path& path) {
    std::ifstream in(path);
    if (!in.is_open()) {
        return {};
    }
    return trim(std::string(std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()));
}

std::string unique_temp_suffix() {
    const auto tick = static_cast<std::uint64_t>(
        std::chrono::steady_clock::now().time_since_epoch().count());
    const auto counter = g_prompt_file_counter.fetch_add(1, std::memory_order_relaxed);
    return std::to_string(tick) + "_" + std::to_string(counter);
}

} // namespace

LlamaCppRuntime::LlamaCppRuntime(const StorageLayout& layout)
    : llama_cli_path_(find_executable("COGNOS_LLAMA_CLI", "llama-cli")),
      llama_embedding_path_(find_executable("COGNOS_LLAMA_EMBEDDING", "llama-embedding")),
      model_path_(find_model_path(layout)) {
    AdapterManager adapters(layout);
    const AdapterState state = adapters.resolve_state();
    if (state.runtime_model.exists()) {
        model_path_ = state.runtime_model.path;
        model_id_ = state.runtime_model.model_id;
        quantization_ = state.runtime_model.quantization;
    } else if (!model_path_.empty()) {
        model_id_ = AdapterManager::infer_model_id(model_path_);
        quantization_ = AdapterManager::infer_quantization(model_path_);
    }

    if (state.active_adapter.has_value()) {
        if (state.active_adapter->runtime_compatible) {
            adapter_path_ = state.active_adapter->path;
            adapter_name_ = state.active_adapter->name;
        } else {
            adapter_warning_ = "active adapter " + state.active_adapter->name +
                               " is not runtime-compatible yet";
        }
    }
}

ChatResponse LlamaCppRuntime::chat(const std::vector<ChatMessage>& messages,
                                   const ChatOptions& options) const {
    ChatResponse response;
    response.backend = "llama.cpp";

    const RuntimeHealth runtime = health();
    if (!runtime.ok || llama_cli_path_.empty()) {
        response.error_message = runtime.detail;
        return response;
    }

    std::string system_prompt =
        "You are Cognos, a local-first neuro-symbolic assistant.\n"
        "Be truthful, useful, and concise.\n"
        "Respect any project-specific context the caller supplies, and do not invent missing project facts.\n";
    std::ostringstream user_prompt;
    for (const auto& message : messages) {
        if (message.content.empty()) {
            continue;
        }
        if (message.role == "system") {
            system_prompt += "\n" + message.content;
            continue;
        }
        if (user_prompt.tellp() > 0) {
            user_prompt << "\n\n";
        }
        if (message.role == "assistant") {
            user_prompt << "Assistant draft:\n" << message.content;
        } else if (message.role == "user") {
            user_prompt << message.content;
        } else {
            user_prompt << "[" << message.role << "]\n" << message.content;
        }
    }

    const std::string temp_suffix = unique_temp_suffix();
    const fs::path prompt_file =
        fs::temp_directory_path() / ("cognos_llama_prompt_" + temp_suffix + ".txt");
    const fs::path system_file =
        fs::temp_directory_path() / ("cognos_llama_system_" + temp_suffix + ".txt");
    std::ofstream prompt_out(prompt_file, std::ios::binary | std::ios::trunc);
    std::ofstream system_out(system_file, std::ios::binary | std::ios::trunc);
    if (!prompt_out.is_open() || !system_out.is_open()) {
        response.error_message = "could not create temporary llama prompt files";
        return response;
    }
    prompt_out << user_prompt.str();
    system_out << system_prompt;
    prompt_out.close();
    system_out.close();

    std::ostringstream command;
    command << shell_escape(llama_cli_path_.string())
            << " --log-disable"
            << " -m " << shell_escape(model_path_.string())
            << " --single-turn --simple-io --reasoning off"
            // Prompt files contain literal code/JSON. llama.cpp otherwise
            // interprets backslash escapes after loading them from disk.
            << " --no-escape --no-display-prompt --no-show-timings --no-warmup"
            << " -sysf " << shell_escape(system_file.string())
            << " -f " << shell_escape(prompt_file.string())
            << " -n " << std::max(32, options.max_tokens)
            << " -c " << std::max(1024, options.context_size)
            << " --temp " << std::max(0.0F, options.temperature);
    if (!adapter_path_.empty()) {
        command << " --lora " << shell_escape(adapter_path_.string());
    }
#ifdef _WIN32
    command << " 2>NUL";
#else
    command << " 2>/dev/null";
#endif

    FILE* pipe = open_pipe(command.str());
    response.text = clean_llama_cli_output(read_pipe_output(pipe), user_prompt.str());
    const int status = close_pipe(pipe);
    std::error_code ec;
    fs::remove(prompt_file, ec);
    fs::remove(system_file, ec);

    if (status != 0 || !has_usable_llama_output(response.text)) {
        response.error_message = response.text.empty()
            ? "llama-cli did not return usable output"
            : "llama-cli returned unusable output";
        response.text.clear();
        return response;
    }

    response.ok = true;
    return response;
}

EmbeddingResponse LlamaCppRuntime::embed(const std::vector<std::string>& texts) const {
    EmbeddingResponse response;
    response.backend = "hash-fallback";
    response.ok = true;
    response.vectors.reserve(texts.size());
    for (const auto& text : texts) {
        response.vectors.push_back(hash_embedding(text));
    }
    return response;
}

RuntimeHealth LlamaCppRuntime::health() const {
    RuntimeHealth status;
    status.backend = "llama.cpp";
    status.model_path = model_path_;
    status.model_id = model_id_;
    status.quantization = quantization_;
    status.adapter_path = adapter_path_;
    status.adapter_name = adapter_name_;

    if (model_path_.empty()) {
        status.status = "missing_model";
        status.detail = "No GGUF model found in COGNOS_LOCAL_MODEL or models/gguf";
        return status;
    }
    status.ok = true;
    if (llama_cli_path_.empty()) {
        status.status = adapter_path_.empty() ? "metadata_only_no_cli" : "metadata_only_with_adapter";
        status.detail = "runtime model metadata is available, but llama-cli is not on PATH";
        return status;
    }
    if (!adapter_path_.empty()) {
        status.status = "ready_with_adapter";
        status.detail = "local llama.cpp runtime ready with adapter " + adapter_name_;
        return status;
    }
    if (!adapter_warning_.empty()) {
        status.status = "ready_base_model_only";
        status.detail = "local llama.cpp runtime ready; " + adapter_warning_;
        return status;
    }
    status.status = "ready_base_model_only";
    status.detail = "local llama.cpp runtime ready";
    return status;
}

fs::path LlamaCppRuntime::find_executable(const char* env_name,
                                          const std::string& fallback_name) {
    if (const char* override_path = std::getenv(env_name)) {
        if (*override_path != '\0') {
            return fs::path(override_path);
        }
    }

    if (const char* path_env = std::getenv("PATH")) {
        std::stringstream path_stream(path_env);
        std::string segment;
        while (std::getline(path_stream, segment, ':')) {
            if (segment.empty()) {
                continue;
            }
            fs::path candidate = fs::path(segment) / fallback_name;
            if (fs::exists(candidate)) {
                return candidate;
            }
        }
    }

    return {};
}

fs::path LlamaCppRuntime::find_model_path(const StorageLayout& layout) {
    if (const char* override_path = std::getenv("COGNOS_LOCAL_MODEL")) {
        if (*override_path != '\0') {
            const fs::path resolved = fs::path(override_path);
            if (fs::exists(resolved)) {
                return resolved;
            }
        }
    }

    const std::string configured = read_text_file(layout.active_runtime_model_path());
    if (!configured.empty()) {
        const fs::path configured_path = fs::path(configured).is_absolute()
            ? fs::path(configured)
            : (layout.local_models_dir() / configured);
        if (fs::exists(configured_path)) {
            return configured_path;
        }
    }

    std::vector<fs::path> candidates;
    std::error_code ec;
    if (fs::exists(layout.local_models_dir(), ec)) {
        for (const auto& entry : fs::directory_iterator(layout.local_models_dir(), ec)) {
            if (entry.is_regular_file() && entry.path().extension() == ".gguf") {
                candidates.push_back(entry.path());
            }
        }
    }
    std::sort(candidates.begin(), candidates.end());
    return candidates.empty() ? fs::path{} : candidates.front();
}

std::string LlamaCppRuntime::render_prompt(const std::vector<ChatMessage>& messages) {
    std::ostringstream oss;
    oss << "You are Cognos, a local-first neuro-symbolic assistant.\n"
           "Be truthful, useful, and concise.\n"
           "Respect any project-specific context the caller supplies, and do not invent missing project facts.\n\n";
    for (const auto& message : messages) {
        oss << "[" << message.role << "]\n" << message.content << "\n\n";
    }
    oss << "[assistant]\n";
    return oss.str();
}

std::string LlamaCppRuntime::trim(std::string value) {
    return cognos::trim(value);
}

std::string LlamaCppRuntime::shell_escape(const std::string& value) {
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

std::vector<float> LlamaCppRuntime::hash_embedding(const std::string& text) {
    std::vector<float> embedding(kFallbackEmbeddingDim, 0.0F);
    const std::string normalized = normalize_text(text);
    if (normalized.empty()) {
        return embedding;
    }

    std::size_t position = 0;
    for (const char ch : normalized) {
        const std::size_t bucket = (static_cast<unsigned char>(ch) * 131U + position) % embedding.size();
        embedding[bucket] += 1.0F;
        ++position;
    }

    const float norm = std::sqrt(std::inner_product(embedding.begin(), embedding.end(),
                                                    embedding.begin(), 0.0F));
    if (norm > 0.0F) {
        for (float& value : embedding) {
            value /= norm;
        }
    }
    return embedding;
}

std::shared_ptr<LocalModelRuntime> make_default_local_model_runtime(const StorageLayout& layout) {
    return std::make_shared<LlamaCppRuntime>(layout);
}

} // namespace cognos
