#pragma once

#include <string>
#include <vector>

namespace cognos {

/// Normalize text for matching: lowercase, keep alnum/space/_/:/./, replace rest with space.
[[nodiscard]] std::string normalize_text(const std::string& text);

/// Normalize to a Prolog-safe atom: lowercase, keep alnum/_, replace space/-/:/. with _.
[[nodiscard]] std::string sanitize_atom(const std::string& text);

/// Trim leading and trailing whitespace.
[[nodiscard]] std::string trim(const std::string& text);

/// Strip trailing full stop (period) and surrounding whitespace.
[[nodiscard]] std::string strip_full_stop(const std::string& text);

} // namespace cognos
