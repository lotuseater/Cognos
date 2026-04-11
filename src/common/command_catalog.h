#pragma once

#include "common/storage_paths.h"

#include <filesystem>
#include <optional>
#include <string>
#include <vector>

namespace cognos {

struct CommandCatalogEntry {
    std::string command;
    std::string aliases;
    std::string category;
    std::string summary;
    std::string details;
    std::string usage;
    std::string prompts;
};

struct CommandCatalogMatch {
    CommandCatalogEntry entry;
    double score = 0.0;
    std::string rationale;
};

[[nodiscard]] std::filesystem::path default_command_catalog_path(
    const StorageLayout& layout = discover_storage_layout());

[[nodiscard]] std::vector<CommandCatalogEntry> load_command_catalog(
    const StorageLayout& layout = discover_storage_layout());

[[nodiscard]] std::optional<CommandCatalogEntry> find_command_entry(
    const std::string& command,
    const std::vector<CommandCatalogEntry>& entries);

[[nodiscard]] std::optional<CommandCatalogMatch> match_command_catalog_query(
    const std::string& query,
    const std::vector<CommandCatalogEntry>& entries);

[[nodiscard]] std::string render_command_help(
    const std::vector<CommandCatalogEntry>& entries);

[[nodiscard]] std::vector<std::string> split_catalog_field(const std::string& text);

} // namespace cognos
