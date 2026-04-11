#pragma once

#include <string>

namespace cognos {

[[nodiscard]] std::string normalize_source_id(const std::string& source_id,
                                              const std::string& source_path,
                                              const std::string& title);

[[nodiscard]] bool looks_like_placeholder_content(const std::string& text);

} // namespace cognos
