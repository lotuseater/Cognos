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

bool contains_digit(const std::string& value) {
    return std::any_of(value.begin(), value.end(), [](unsigned char ch) {
        return std::isdigit(ch);
    });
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
    candidate = collapse_whitespace(candidate);
    auto tokens = split_tokens(candidate);
    while (!tokens.empty() && !looks_like_name_token(tokens.back())) {
        tokens.pop_back();
    }
    if (tokens.empty() || tokens.size() > 4) {
        return {};
    }
    const std::string first_lower = lowercase(tokens.front());
    if (first_lower == "the" || first_lower == "a" || first_lower == "an") {
        return {};
    }
    const std::size_t capitalized_tokens = static_cast<std::size_t>(std::count_if(
        tokens.begin(), tokens.end(), [](const std::string& token) {
            return looks_like_name_token(token);
        }));
    if (capitalized_tokens < 2) {
        return {};
    }
    return collapse_whitespace(join_tokens(tokens));
}

std::string strip_source_banner(const std::string& text) {
    std::string cleaned = trim(text);
    if (const std::size_t banner = cleaned.find("[Source:"); banner != std::string::npos) {
        cleaned = cleaned.substr(banner);
    }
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
        std::size_t pos = lower_compact.find(marker);
        while (pos != std::string::npos) {
            const std::string candidate = sanitize_author_candidate(compact.substr(pos + marker.size()));
            if (!candidate.empty() && lowercase(candidate) != "unknown") {
                return candidate;
            }
            pos = lower_compact.find(marker, pos + marker.size());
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

bool looks_like_noisy_title(const std::string& candidate) {
    const std::string cleaned = collapse_whitespace(trim(candidate));
    if (cleaned.empty()) {
        return true;
    }
    if (contains_digit(cleaned)) {
        return true;
    }
    const auto tokens = split_tokens(cleaned);
    if (tokens.empty()) {
        return true;
    }
    const std::size_t capitalized_tokens = static_cast<std::size_t>(std::count_if(
        tokens.begin(), tokens.end(), [](const std::string& token) {
            return !token.empty() && std::isupper(static_cast<unsigned char>(token.front()));
        }));
    return capitalized_tokens == 0;
}

bool is_title_stop_line(const std::string& normalized) {
    static const std::array<std::string, 14> markers = {
        "about ",
        "author:",
        "by ",
        "categories",
        "copyright",
        "feedbooks",
        "first ",
        "notes",
        "published",
        "source:",
        "synopsis",
        "this book",
        "a modern library giant",
        "complete and unexpurgated",
    };
    return std::any_of(markers.begin(), markers.end(), [&](const std::string& marker) {
        return normalized.rfind(marker, 0) == 0;
    });
}

bool looks_like_title_line(const std::string& line) {
    const std::string compact = collapse_whitespace(trim(line));
    if (compact.empty() || compact.size() < 3 || compact.size() > 80 || contains_digit(compact)) {
        return false;
    }
    const auto tokens = split_tokens(compact);
    if (tokens.empty() || tokens.size() > 8) {
        return false;
    }
    const std::string normalized = lowercase(normalize_text(compact));
    if (normalized.find("copyright") != std::string::npos ||
        normalized.find("edition") != std::string::npos ||
        normalized.find("ltd") != std::string::npos ||
        normalized.find("modern library") != std::string::npos ||
        normalized.find("press") != std::string::npos ||
        normalized.find("published") != std::string::npos ||
        normalized.find("unexpurgated") != std::string::npos ||
        normalized.find("synopsis") != std::string::npos ||
        normalized.find("source") != std::string::npos) {
        return false;
    }
    const std::size_t capitalized_tokens = static_cast<std::size_t>(std::count_if(
        tokens.begin(), tokens.end(), [](const std::string& token) {
            return !token.empty() && std::isupper(static_cast<unsigned char>(token.front()));
        }));
    return capitalized_tokens >= std::max<std::size_t>(1, (tokens.size() + 1) / 2);
}

std::string title_from_text_hint(const std::string& text_hint) {
    if (trim(text_hint).empty()) {
        return {};
    }

    const std::string cleaned = strip_source_banner(text_hint);
    std::istringstream iss(cleaned);
    std::vector<std::string> title_lines;
    std::string line;
    std::size_t inspected = 0;
    while (std::getline(iss, line) && inspected < 10) {
        ++inspected;
        line = collapse_whitespace(trim(line));
        if (line.empty()) {
            if (!title_lines.empty()) {
                break;
            }
            continue;
        }
        const std::string normalized = lowercase(normalize_text(line));
        if (is_title_stop_line(normalized)) {
            if (!title_lines.empty()) {
                break;
            }
            continue;
        }
        if (!looks_like_title_line(line)) {
            if (!title_lines.empty()) {
                break;
            }
            continue;
        }
        title_lines.push_back(line);
        if (title_lines.size() >= 2) {
            break;
        }
    }

    if (title_lines.empty()) {
        return {};
    }
    return collapse_whitespace(join_tokens(title_lines));
}

std::string author_from_title_page_layout(const std::string& text_hint) {
    if (trim(text_hint).empty()) {
        return {};
    }

    const std::string cleaned = strip_source_banner(text_hint);
    std::istringstream iss(cleaned);
    std::string line;
    bool previous_was_title = false;
    std::size_t inspected = 0;
    while (std::getline(iss, line) && inspected < 10) {
        ++inspected;
        line = collapse_whitespace(trim(line));
        if (line.empty()) {
            continue;
        }
        if (previous_was_title) {
            if (const std::string candidate = sanitize_author_candidate(line); !candidate.empty()) {
                return candidate;
            }
        }
        previous_was_title = looks_like_title_line(line);
    }
    return {};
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
                               const std::string& source_path,
                               const std::string& text_hint) {
    const std::string inferred = title_from_candidate(trim(title));
    if (!inferred.empty() && !looks_like_noisy_title(inferred)) {
        return inferred;
    }
    if (const std::string hint_title = title_from_text_hint(text_hint); !hint_title.empty()) {
        return hint_title;
    }
    if (const std::string path_title = title_from_candidate(trim(source_path)); !path_title.empty()) {
        return path_title;
    }
    return inferred;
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
    if (const std::string layout_author = author_from_title_page_layout(text_hint); !layout_author.empty()) {
        return layout_author;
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
