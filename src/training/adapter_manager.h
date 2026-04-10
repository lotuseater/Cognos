#pragma once

#include <filesystem>
#include <string>
#include <vector>

namespace cognos {

class AdapterManager {
public:
    explicit AdapterManager(std::filesystem::path adapter_root = {});

    [[nodiscard]] bool adapters_available() const;
    [[nodiscard]] std::vector<std::filesystem::path> installed_adapters() const;
    [[nodiscard]] std::string status_summary() const;

private:
    std::filesystem::path adapter_root_;
};

} // namespace cognos
