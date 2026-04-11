#pragma once

#include <string>

namespace cognos {

[[nodiscard]] std::string normalize_source_id(const std::string& source_id,
                                              const std::string& source_path,
                                              const std::string& title);

[[nodiscard]] std::string infer_source_title(const std::string& title,
                                             const std::string& source_path,
                                             const std::string& text_hint = {});

[[nodiscard]] std::string infer_source_author(const std::string& author,
                                              const std::string& title,
                                              const std::string& source_path,
                                              const std::string& text_hint = {});

[[nodiscard]] std::string canonical_work_key(const std::string& title,
                                             const std::string& source_path);

[[nodiscard]] bool looks_like_placeholder_content(const std::string& text);

} // namespace cognos
