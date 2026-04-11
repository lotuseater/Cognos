#include "common/source_identity.h"

#include "common/text_utils.h"

#include <algorithm>
#include <array>
#include <cctype>
#include <filesystem>
#include <sstream>
#include <unordered_set>
#include <vector>

namespace cognos {
namespace {

std::string lowercase(std::string value) {
    std::transform(value.begin(), value.end(), value.begin(), [](unsigned char ch) {
        return static_cast<char>(std::tolower(ch));
    });
    return value;
}

std::string collapse_whitespace(std::string value) {
    std::string collapsed;
    collapsed.reserve(value.size());
    bool previous_space = false;
    for (const unsigned char ch : value) {
        if (std::isspace(ch)) {
            if (!previous_space) {
                collapsed.push_back(' ');
                previous_space = true;
            }
        } else {
            collapsed.push_back(static_cast<char>(ch));
            previous_space = false;
        }
    }
    return trim(collapsed);
}

std::vector<std::string> split_tokens(const std::string& value) {
    std::vector<std::string> tokens;
    std::string current;
    for (const unsigned char ch : value) {
        if (std::isalnum(ch) || ch == '\'' || ch == '-') {
            current.push_back(static_cast<char>(ch));
        } else if (!current.empty()) {
            tokens.push_back(current);
            current.clear();
        }
    }
    if (!current.empty()) {
        tokens.push_back(current);
    }
    return tokens;
}

void strip_leading_numeric_tokens(std::vector<std::string>& tokens) {
    while (!tokens.empty()) {
        const bool numeric =
            std::all_of(tokens.front().begin(), tokens.front().end(), [](unsigned char ch) {
                return std::isdigit(ch);
            });
        if (!numeric) {
            break;
        }
        tokens.erase(tokens.begin());
    }
}

std::string join_tokens(const std::vector<std::string>& tokens,
                        std::size_t start_index = 0) {
    std::ostringstream oss;
    for (std::size_t index = start_index; index < tokens.size(); ++index) {
        if (index > start_index) {
            oss << ' ';
        }
        oss << tokens[index];
    }
    return oss.str();
}

bool has_numeric_prefix(const std::string& value) {
    const std::string trimmed = trim(value);
    if (trimmed.empty()) {
        return false;
    }
    std::size_t index = 0;
    while (index < trimmed.size() && std::isdigit(static_cast<unsigned char>(trimmed[index]))) {
        ++index;
    }
    return index > 0;
}

bool has_author_separator(const std::string& value) {
    return value.find(" - ") != std::string::npos ||
           value.find(" — ") != std::string::npos ||
           value.find("–") != std::string::npos;
}

bool looks_like_name_token(const std::string& token) {
    static const std::unordered_set<std::string> banned = {
        "a", "an", "and", "at", "by", "for", "from", "in", "of", "on",
        "or", "the", "to", "with"
    };

    if (token.size() < 2) {
        return false;
    }
    const std::string lower = lowercase(token);
    if (banned.contains(lower)) {
        return false;
    }
    if (!std::isupper(static_cast<unsigned char>(token.front()))) {
        return false;
    }
    return std::all_of(token.begin() + 1, token.end(), [](unsigned char ch) {
        return std::isalpha(ch) || ch == '\'' || ch == '-';
    });
}

std::string sanitize_author_candidate(std::string candidate) {
    candidate = collapse_whitespace(trim(candidate));
    if (candidate.empty()) {
        return {};
    }

    const std::string lower_candidate = lowercase(candidate);
    std::size_t stop = candidate.find_first_of(".,;:!?(|]");
    const std::array<std::string, 10> stop_markers = {
        " with ",
        " illustrated ",
        " illustrations ",
        " translated ",
        " edited ",
        " notes at eof",
        " synopsis",
        " volumeone",
        " publishing",
        " all rights reserved",
    };
    for (const auto& marker : stop_markers) {
        if (const std::size_t marker_pos = lower_candidate.find(marker); marker_pos != std::string::npos) {
            stop = stop == std::string::npos ? marker_pos : std::min(stop, marker_pos);
        }
    }
    if (stop != std::string::npos) {
        candidate = trim(candidate.substr(0, stop));
    }
    return collapse_whitespace(candidate);
}

std::string strip_source_banner(const std::string& text) {
    std::string cleaned = trim(text);
    if (cleaned.rfind("[Source:", 0) != 0) {
        return cleaned;
    }
    const std::size_t separator = cleaned.find("\n\n");
    if (separator == std::string::npos) {
        return cleaned;
    }
    return trim(cleaned.substr(separator + 2));
}

std::string extract_author_from_text_hint(const std::string& text_hint) {
    if (trim(text_hint).empty()) {
        return {};
    }

    const std::string compact = collapse_whitespace(strip_source_banner(text_hint));
    const std::string lower_compact = lowercase(compact);
    for (const std::string marker : {"author: ", "by "}) {
        const std::size_t pos = lower_compact.find(marker);
        if (pos == std::string::npos) {
            continue;
        }
        const std::string candidate = sanitize_author_candidate(compact.substr(pos + marker.size()));
        if (!candidate.empty() && lowercase(candidate) != "unknown") {
            return candidate;
        }
    }
    return {};
}

std::vector<std::string> cleaned_source_tokens(const std::string& value) {
    std::string stem = value;
    if (!stem.empty()) {
        stem = std::filesystem::path(stem).stem().string();
    }
    std::replace(stem.begin(), stem.end(), '_', ' ');
    std::replace(stem.begin(), stem.end(), '-', ' ');
    const std::vector<std::string> raw_tokens = split_tokens(stem);
    std::vector<std::string> tokens = raw_tokens;
    strip_leading_numeric_tokens(tokens);
    return tokens;
}

bool can_infer_author_from_source(const std::string& value) {
    const std::string stem = std::filesystem::path(value).stem().string();
    return has_numeric_prefix(stem) || has_author_separator(value);
}

std::string infer_author_from_source_tokens(const std::string& value) {
    if (!can_infer_author_from_source(value)) {
        return {};
    }
    const std::vector<std::string> tokens = cleaned_source_tokens(value);
    if (tokens.size() < 3) {
        return {};
    }
    if (looks_like_name_token(tokens[0]) && looks_like_name_token(tokens[1])) {
        return tokens[0] + " " + tokens[1];
    }
    return {};
}

std::string title_from_candidate(const std::string& candidate_value) {
    std::vector<std::string> tokens = cleaned_source_tokens(candidate_value);
    if (tokens.empty()) {
        return {};
    }

    if (can_infer_author_from_source(candidate_value) &&
        tokens.size() >= 3 &&
        looks_like_name_token(tokens[0]) &&
        looks_like_name_token(tokens[1])) {
        tokens.erase(tokens.begin(), tokens.begin() + 2);
    }
    return collapse_whitespace(join_tokens(tokens));
}

} // namespace

std::string normalize_source_id(const std::string& source_id,
                                const std::string& source_path,
                                const std::string& title) {
    if (!trim(source_id).empty()) {
        return sanitize_atom(source_id);
    }
    if (!trim(source_path).empty()) {
        return sanitize_atom(source_path);
    }
    if (!trim(title).empty()) {
        return sanitize_atom(title);
    }
    return "dataset";
}

std::string infer_source_title(const std::string& title,
                               const std::string& source_path) {
    const std::string inferred = title_from_candidate(trim(title));
    if (!inferred.empty()) {
        return inferred;
    }
    return title_from_candidate(trim(source_path));
}

std::string infer_source_author(const std::string& author,
                                const std::string& title,
                                const std::string& source_path,
                                const std::string& text_hint) {
    const std::string cleaned_author = sanitize_author_candidate(author);
    if (!cleaned_author.empty() && lowercase(cleaned_author) != "unknown") {
        return cleaned_author;
    }

    if (const std::string text_author = extract_author_from_text_hint(text_hint); !text_author.empty()) {
        return text_author;
    }

    if (const std::string title_author = infer_author_from_source_tokens(title); !title_author.empty()) {
        return title_author;
    }
    if (const std::string path_author = infer_author_from_source_tokens(source_path); !path_author.empty()) {
        return path_author;
    }
    return {};
}

std::string canonical_work_key(const std::string& title,
                               const std::string& source_path) {
    const std::string inferred_title = infer_source_title(title, source_path);
    if (!inferred_title.empty()) {
        return sanitize_atom(inferred_title);
    }
    return sanitize_atom(source_path);
}

bool looks_like_placeholder_content(const std::string& text) {
    const std::string normalized = lowercase(normalize_text(text));
    return normalized.find("placeholder") != std::string::npos ||
           normalized.find("no usable text") != std::string::npos ||
           normalized.find("no recoverable text") != std::string::npos ||
           normalized.find("could not recover enough usable text") != std::string::npos ||
           normalized.find("could not be extracted") != std::string::npos ||
           normalized.find("extraction failed") != std::string::npos ||
           normalized.find("pending better extraction") != std::string::npos ||
           normalized.find("pending better ocr") != std::string::npos ||
           normalized.find("present in source books but the current extraction pass") != std::string::npos ||
           normalized.find("near_empty") != std::string::npos;
}

} // namespace cognos
