#include "training/adapter_manager.h"

#include <algorithm>
#include <cctype>
#include <cstdlib>
#include <fstream>
#include <iterator>
#include <regex>
#include <sstream>

namespace cognos {
namespace fs = std::filesystem;

namespace {

bool has_payload_file(const fs::path& dir) {
    static const std::vector<std::string> candidates = {
        "adapter_model.safetensors",
        "adapters.safetensors",
        "adapter_manifest.json",
        "adapter_config.json",
        "ggml-adapter-model.gguf",
    };
    return std::any_of(candidates.begin(), candidates.end(), [&](const std::string& candidate) {
        return fs::exists(dir / candidate);
    });
}

std::string lowercase(std::string value) {
    std::transform(value.begin(), value.end(), value.begin(), [](unsigned char ch) {
        return static_cast<char>(std::tolower(ch));
    });
    return value;
}

std::string trim_copy(std::string value) {
    const auto not_space = [](unsigned char ch) { return !std::isspace(ch); };
    value.erase(value.begin(), std::find_if(value.begin(), value.end(), not_space));
    value.erase(std::find_if(value.rbegin(), value.rend(), not_space).base(), value.end());
    return value;
}

std::string basename_without_extension(const fs::path& path) {
    if (path.empty()) {
        return {};
    }
    return path.has_extension() ? path.stem().string() : path.filename().string();
}

std::string normalize_model_label(std::string value) {
    value = basename_without_extension(fs::path(value));
    if (value.empty()) {
        return value;
    }

    static const std::regex quant_suffix(
        R"(([-_](q\d(?:_[a-z0-9]+)+|q\d|q\d+k(?:_[a-z]+)?|f16|bf16|fp16|fp32|int4|int8))$)",
        std::regex::icase);
    value = std::regex_replace(value, quant_suffix, "");

    while (!value.empty() && (value.back() == '-' || value.back() == '_' || value.back() == '.')) {
        value.pop_back();
    }
    return value;
}

std::string detect_format(const fs::path& path) {
    if (path.empty()) {
        return {};
    }
    if (fs::is_directory(path)) {
        if (fs::exists(path / "adapter_model.safetensors") || fs::exists(path / "adapters.safetensors")) {
            return "mlx-lora";
        }
        if (fs::exists(path / "ggml-adapter-model.gguf")) {
            return "gguf-lora";
        }
        if (fs::exists(path / "config.json")) {
            return "mlx-model";
        }
        return "directory";
    }

    const std::string ext = lowercase(path.extension().string());
    if (ext == ".gguf") {
        return "gguf";
    }
    if (ext == ".safetensors") {
        return "safetensors";
    }
    if (ext == ".json") {
        return "json";
    }
    return ext.empty() ? "file" : ext.substr(1);
}

bool is_regular_or_directory(const fs::directory_entry& entry) {
    std::error_code ec;
    return entry.is_regular_file(ec) || entry.is_directory(ec);
}

} // namespace

AdapterManager::AdapterManager(StorageLayout layout)
    : layout_(std::move(layout)) {}

bool AdapterManager::adapters_available() const {
    return !installed_adapters().empty();
}

std::vector<AdapterArtifact> AdapterManager::installed_adapters() const {
    std::vector<AdapterArtifact> adapters;
    std::error_code ec;
    if (!fs::exists(layout_.adapters_dir(), ec)) {
        return adapters;
    }

    const ModelArtifact runtime_model = discover_runtime_model();
    std::vector<fs::directory_entry> entries;
    for (const auto& entry : fs::directory_iterator(layout_.adapters_dir(), ec)) {
        if (!is_regular_or_directory(entry)) {
            continue;
        }
        if (entry.path().filename() == "active_adapter.txt") {
            continue;
        }
        entries.push_back(entry);
    }

    std::sort(entries.begin(), entries.end(), [](const auto& lhs, const auto& rhs) {
        return lhs.path().filename().string() < rhs.path().filename().string();
    });

    for (const auto& entry : entries) {
        AdapterArtifact adapter;
        adapter.path = entry.path();
        adapter.name = basename_without_extension(entry.path());
        adapter.format = detect_format(entry.path());

        if (entry.is_directory()) {
            if (!has_payload_file(entry.path())) {
                continue;
            }
            const std::string manifest = read_text_file(entry.path() / "adapter_manifest.json");
            const std::string adapter_config = read_text_file(entry.path() / "adapter_config.json");
            (void)extract_json_string_field(manifest, "base_model_id", adapter.base_model_id);
            (void)extract_json_string_field(manifest, "runtime_model_id", adapter.runtime_model_id);
            if (adapter.base_model_id.empty()) {
                (void)extract_json_string_field(manifest, "model_id", adapter.base_model_id);
            }
            if (adapter.base_model_id.empty()) {
                (void)extract_json_string_field(adapter_config, "base_model_name_or_path", adapter.base_model_id);
            }
            if (fs::exists(entry.path() / "ggml-adapter-model.gguf")) {
                adapter.path = entry.path() / "ggml-adapter-model.gguf";
                adapter.format = "gguf-lora";
            }
        } else if (entry.path().extension() == ".gguf" || entry.path().extension() == ".safetensors") {
            const std::string manifest = read_text_file(entry.path().parent_path() / (adapter.name + ".json"));
            (void)extract_json_string_field(manifest, "base_model_id", adapter.base_model_id);
            (void)extract_json_string_field(manifest, "runtime_model_id", adapter.runtime_model_id);
        } else {
            continue;
        }

        if (adapter.base_model_id.empty()) {
            adapter.base_model_id = infer_model_id(entry.path());
        }
        if (adapter.runtime_model_id.empty()) {
            adapter.runtime_model_id = adapter.base_model_id;
        }

        adapter.runtime_compatible =
            !runtime_model.model_id.empty() &&
            adapter.format.find("gguf") != std::string::npos &&
            (adapter.runtime_model_id.empty() ||
             lowercase(adapter.runtime_model_id) == lowercase(runtime_model.model_id) ||
             lowercase(adapter.base_model_id) == lowercase(runtime_model.model_id));
        adapters.push_back(adapter);
    }

    return adapters;
}

std::optional<AdapterArtifact> AdapterManager::active_adapter() const {
    return resolve_active_adapter(installed_adapters());
}

AdapterState AdapterManager::resolve_state() const {
    AdapterState state;
    state.base_model = discover_base_model();
    state.runtime_model = discover_runtime_model();
    state.installed_adapters = installed_adapters();
    state.active_adapter = resolve_active_adapter(state.installed_adapters);

    if (!state.runtime_model.exists()) {
        state.status = "missing_runtime_model";
        state.detail = "No runtime GGUF model found in " + layout_.local_models_dir().string();
        return state;
    }

    if (state.active_adapter.has_value()) {
        if (state.active_adapter->runtime_compatible) {
            state.status = "ready_with_adapter";
            state.detail = "runtime model " + state.runtime_model.model_id +
                           " with active adapter " + state.active_adapter->name;
        } else {
            state.status = "ready_incompatible_adapter";
            state.detail = "runtime model " + state.runtime_model.model_id +
                           " is available but active adapter " + state.active_adapter->name +
                           " is not a GGUF-compatible runtime artifact";
        }
        return state;
    }

    if (!state.installed_adapters.empty()) {
        state.status = "ready_no_active_adapter";
        state.detail = "runtime model ready; " + std::to_string(state.installed_adapters.size()) +
                       " adapter artifact(s) discovered";
        return state;
    }

    state.status = "ready_base_model_only";
    state.detail = "runtime model ready without adapters";
    return state;
}

std::string AdapterManager::status_summary() const {
    const AdapterState state = resolve_state();
    std::ostringstream oss;
    oss << "AdapterManager: " << state.status;
    if (!state.runtime_model.model_id.empty()) {
        oss << ", runtime=" << state.runtime_model.model_id;
        if (!state.runtime_model.quantization.empty()) {
            oss << " (" << state.runtime_model.quantization << ")";
        }
    }
    if (!state.base_model.model_id.empty()) {
        oss << ", base=" << state.base_model.model_id;
    }
    if (state.active_adapter.has_value()) {
        oss << ", active_adapter=" << state.active_adapter->name;
        if (!state.active_adapter->runtime_compatible) {
            oss << " [not runtime-compatible]";
        }
    } else if (!state.installed_adapters.empty()) {
        oss << ", adapters=" << state.installed_adapters.size();
    } else {
        oss << ", adapters=0";
    }
    if (!state.detail.empty()) {
        oss << " — " << state.detail;
    }
    return oss.str();
}

StorageLayout AdapterManager::storage_layout() const {
    return layout_;
}

std::string AdapterManager::infer_model_id(const fs::path& path) {
    return normalize_model_label(path.filename().string());
}

std::string AdapterManager::infer_quantization(const fs::path& path) {
    const std::string stem = basename_without_extension(path);
    static const std::regex quant_pattern(
        R"((q\d(?:_[a-z0-9]+)+|q\d|q\d+k(?:_[a-z]+)?|f16|bf16|fp16|fp32|int4|int8))",
        std::regex::icase);
    std::smatch match;
    if (!std::regex_search(stem, match, quant_pattern)) {
        return {};
    }
    std::string quant = match.str(1);
    std::transform(quant.begin(), quant.end(), quant.begin(), [](unsigned char ch) {
        return static_cast<char>(std::toupper(ch));
    });
    return quant;
}

ModelArtifact AdapterManager::discover_base_model() const {
    ModelArtifact artifact;
    std::error_code ec;
    if (!fs::exists(layout_.base_models_dir(), ec)) {
        return artifact;
    }

    std::vector<fs::path> candidates;
    for (const auto& entry : fs::directory_iterator(layout_.base_models_dir(), ec)) {
        if (is_regular_or_directory(entry)) {
            candidates.push_back(entry.path());
        }
    }
    std::sort(candidates.begin(), candidates.end());
    if (candidates.empty()) {
        return artifact;
    }

    artifact.path = candidates.front();
    artifact.model_id = infer_model_id(artifact.path);
    artifact.quantization = infer_quantization(artifact.path);
    artifact.format = detect_format(artifact.path);

    const std::string manifest = read_text_file(artifact.path / "adapter_manifest.json");
    std::string model_id;
    if (extract_json_string_field(manifest, "base_model_id", model_id) ||
        extract_json_string_field(manifest, "model_id", model_id)) {
        artifact.model_id = model_id;
    }
    return artifact;
}

ModelArtifact AdapterManager::discover_runtime_model() const {
    ModelArtifact artifact;
    std::error_code ec;
    if (!fs::exists(layout_.local_models_dir(), ec)) {
        return artifact;
    }

    const std::string configured = trim_copy(read_text_file(layout_.active_runtime_model_path()));
    if (!configured.empty()) {
        const fs::path configured_path = fs::path(configured).is_absolute()
            ? fs::path(configured)
            : (layout_.local_models_dir() / configured);
        if (fs::exists(configured_path, ec)) {
            artifact.path = configured_path;
            artifact.model_id = infer_model_id(artifact.path);
            artifact.quantization = infer_quantization(artifact.path);
            artifact.format = "gguf";
            return artifact;
        }
    }

    std::vector<fs::path> candidates;
    for (const auto& entry : fs::directory_iterator(layout_.local_models_dir(), ec)) {
        if (entry.is_regular_file(ec) && lowercase(entry.path().extension().string()) == ".gguf") {
            candidates.push_back(entry.path());
        }
    }
    std::sort(candidates.begin(), candidates.end());
    if (candidates.empty()) {
        return artifact;
    }

    artifact.path = candidates.front();
    artifact.model_id = infer_model_id(artifact.path);
    artifact.quantization = infer_quantization(artifact.path);
    artifact.format = "gguf";
    return artifact;
}

std::optional<AdapterArtifact> AdapterManager::resolve_active_adapter(
    const std::vector<AdapterArtifact>& adapters) const {
    if (adapters.empty()) {
        return std::nullopt;
    }

    auto match_path = [&](const fs::path& candidate) -> std::optional<AdapterArtifact> {
        if (candidate.empty()) {
            return std::nullopt;
        }
        const fs::path absolute = candidate.is_absolute() ? candidate : (layout_.adapters_dir() / candidate);
        const std::string filename = candidate.filename().string();
        for (const auto& adapter : adapters) {
            std::error_code ec;
            if ((fs::exists(adapter.path, ec) && fs::exists(absolute, ec) && fs::equivalent(adapter.path, absolute, ec)) ||
                adapter.path.filename() == absolute.filename() ||
                adapter.name == filename) {
                return adapter;
            }
        }
        return std::nullopt;
    };

    if (const char* env = std::getenv("COGNOS_ACTIVE_ADAPTER")) {
        if (*env != '\0') {
            if (const auto matched = match_path(fs::path(env)); matched.has_value()) {
                return matched;
            }
        }
    }

    const std::string configured = trim_copy(read_text_file(layout_.active_adapter_path()));
    if (!configured.empty()) {
        if (const auto matched = match_path(fs::path(configured)); matched.has_value()) {
            return matched;
        }
    }

    if (adapters.size() == 1) {
        return adapters.front();
    }
    return std::nullopt;
}

std::string AdapterManager::read_text_file(const fs::path& path) {
    std::ifstream in(path);
    if (!in.is_open()) {
        return {};
    }
    return std::string(std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>());
}

bool AdapterManager::extract_json_string_field(const std::string& text,
                                               const std::string& key,
                                               std::string& value) {
    const std::string quoted_key = '"' + key + '"';
    const std::size_t key_pos = text.find(quoted_key);
    if (key_pos == std::string::npos) {
        return false;
    }

    std::size_t cursor = text.find(':', key_pos + quoted_key.size());
    if (cursor == std::string::npos) {
        return false;
    }
    ++cursor;
    while (cursor < text.size() && std::isspace(static_cast<unsigned char>(text[cursor]))) {
        ++cursor;
    }
    if (cursor >= text.size() || text[cursor] != '"') {
        return false;
    }
    ++cursor;

    value.clear();
    bool escaped = false;
    for (; cursor < text.size(); ++cursor) {
        const char ch = text[cursor];
        if (escaped) {
            value.push_back(ch);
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

} // namespace cognos
