#include "training/adapter_manager.h"

#include <filesystem>
#include <sstream>

namespace cognos {
namespace fs = std::filesystem;

AdapterManager::AdapterManager(fs::path adapter_root)
    : adapter_root_(std::move(adapter_root)) {}

bool AdapterManager::adapters_available() const {
    return !installed_adapters().empty();
}

std::vector<fs::path> AdapterManager::installed_adapters() const {
    std::vector<fs::path> adapters;
    std::error_code ec;
    if (adapter_root_.empty() || !fs::exists(adapter_root_, ec)) {
        return adapters;
    }

    for (const auto& entry : fs::directory_iterator(adapter_root_, ec)) {
        if (entry.is_regular_file() &&
            (entry.path().extension() == ".gguf" || entry.path().extension() == ".safetensors")) {
            adapters.push_back(entry.path());
        }
    }
    return adapters;
}

std::string AdapterManager::status_summary() const {
    const auto adapters = installed_adapters();
    if (adapters.empty()) {
        return "AdapterManager: no local adapters discovered yet";
    }
    std::ostringstream oss;
    oss << "AdapterManager: " << adapters.size() << " adapter artifacts available";
    return oss.str();
}

} // namespace cognos
