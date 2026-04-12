#include "common/storage_paths.h"

#include <cstdlib>
#include <sstream>

namespace cognos {
namespace fs = std::filesystem;

namespace {

fs::path find_repo_root(fs::path current) {
    current = fs::absolute(current);
    if (fs::is_regular_file(current)) {
        current = current.parent_path();
    }

    while (!current.empty()) {
        if (fs::exists(current / "src") && fs::exists(current / "tests")) {
            return current;
        }
        const fs::path parent = current.parent_path();
        if (parent == current) {
            break;
        }
        current = parent;
    }
    return fs::current_path();
}

fs::path env_path(const char* name) {
    if (const char* value = std::getenv(name)) {
        if (*value != '\0') {
            return fs::path(value);
        }
    }
    return {};
}

} // namespace

fs::path StorageLayout::training_data_path() const {
    return data_dir / "training_data.jsonl";
}

fs::path StorageLayout::dataset_coverage_report_path() const {
    return data_dir / "dataset_coverage.json";
}

fs::path StorageLayout::sft_dataset_path() const {
    return data_dir / "training_data_sft.jsonl";
}

fs::path StorageLayout::sft_dataset_dir() const {
    return data_dir / "sft_dataset";
}

fs::path StorageLayout::mission_traces_path() const {
    return data_dir / "mission_traces.jsonl";
}

fs::path StorageLayout::model_path() const {
    return models_dir / "cognos_v1.bin";
}

fs::path StorageLayout::weights_path() const {
    return models_dir / "system1_weights.bin";
}

fs::path StorageLayout::corpus_db_path() const {
    return data_dir / "corpus.sqlite";
}

fs::path StorageLayout::dense_index_path() const {
    return data_dir / "corpus_dense.bin";
}

fs::path StorageLayout::coverage_report_path() const {
    return data_dir / "corpus_coverage.json";
}

fs::path StorageLayout::corpus_truth_report_path() const {
    return data_dir / "corpus_truth_report.json";
}

fs::path StorageLayout::ocr_cache_dir() const {
    return data_dir / "ocr_cache";
}

fs::path StorageLayout::visual_replay_dir() const {
    return data_dir / "visual_replay";
}

fs::path StorageLayout::local_models_dir() const {
    return models_dir / "gguf";
}

fs::path StorageLayout::active_runtime_model_path() const {
    return local_models_dir() / "active_model.txt";
}

fs::path StorageLayout::base_models_dir() const {
    return models_dir / "base";
}

fs::path StorageLayout::adapters_dir() const {
    return models_dir / "adapters";
}

fs::path StorageLayout::active_adapter_path() const {
    return adapters_dir() / "active_adapter.txt";
}

fs::path StorageLayout::vision_models_dir() const {
    return models_dir / "vision";
}

fs::path StorageLayout::active_vision_model_path() const {
    return vision_models_dir() / "active_vision_model.txt";
}

void StorageLayout::ensure_directories() const {
    std::error_code ec;
    fs::create_directories(data_dir, ec);
    fs::create_directories(models_dir, ec);
    fs::create_directories(ocr_cache_dir(), ec);
    fs::create_directories(visual_replay_dir(), ec);
    fs::create_directories(sft_dataset_dir(), ec);
    fs::create_directories(local_models_dir(), ec);
    fs::create_directories(base_models_dir(), ec);
    fs::create_directories(adapters_dir(), ec);
    fs::create_directories(vision_models_dir(), ec);
}

StorageLayout discover_storage_layout(const fs::path& start) {
    const fs::path repo_override = env_path("COGNOS_REPO_ROOT");
    const fs::path repo_root = repo_override.empty() ? find_repo_root(start) : fs::absolute(repo_override);

    const fs::path storage_override = env_path("COGNOS_STORAGE_ROOT");
    const fs::path storage_root = storage_override.empty()
        ? repo_root.parent_path() / "Cognos_Storage"
        : fs::absolute(storage_override);

    return {
        repo_root,
        storage_root,
        storage_root / "data",
        storage_root / "models"
    };
}

std::string storage_summary(const StorageLayout& layout) {
    std::ostringstream oss;
    oss << "repo=" << layout.repo_root.string()
        << ", storage=" << layout.storage_root.string()
        << ", data=" << layout.training_data_path().string()
        << ", dataset_coverage=" << layout.dataset_coverage_report_path().string()
        << ", sft=" << layout.sft_dataset_path().string()
        << ", model=" << layout.model_path().string()
        << ", corpus=" << layout.corpus_db_path().string()
        << ", corpus_truth=" << layout.corpus_truth_report_path().string()
        << ", visual_replay=" << layout.visual_replay_dir().string()
        << ", gguf=" << layout.local_models_dir().string()
        << ", vision_models=" << layout.vision_models_dir().string()
        << ", adapters=" << layout.adapters_dir().string();
    return oss.str();
}

} // namespace cognos
