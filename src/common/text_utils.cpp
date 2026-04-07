#include "common/text_utils.h"

#include <algorithm>
#include <cctype>

namespace cognos {

std::string normalize_text(const std::string& text) {
    std::string out;
    out.reserve(text.size());
    for (const unsigned char ch : text) {
        if (std::isalnum(ch) || std::isspace(ch) || ch == '_' || ch == ':' || ch == '/' || ch == '.') {
            out.push_back(static_cast<char>(std::tolower(ch)));
        } else {
            out.push_back(' ');
        }
    }
    return out;
}

std::string sanitize_atom(const std::string& text) {
    const std::string trimmed = trim(text);
    std::string out;
    out.reserve(trimmed.size());
    for (const unsigned char ch : trimmed) {
        if (std::isalnum(ch) || ch == '_') {
            out.push_back(static_cast<char>(std::tolower(ch)));
        } else if (std::isspace(ch) || ch == '-' || ch == '/' || ch == ':') {
            out.push_back('_');
        }
    }
    if (out.empty()) {
        out = "unnamed_atom";
    }
    return out;
}

std::string trim(const std::string& text) {
    const auto begin = std::find_if_not(text.begin(), text.end(), [](unsigned char ch) {
        return std::isspace(ch);
    });
    if (begin == text.end()) {
        return {};
    }
    const auto end = std::find_if_not(text.rbegin(), text.rend(), [](unsigned char ch) {
        return std::isspace(ch);
    }).base();
    return std::string(begin, end);
}

std::string strip_full_stop(const std::string& text) {
    std::string cleaned = trim(text);
    if (!cleaned.empty() && cleaned.back() == '.') {
        cleaned.pop_back();
        cleaned = trim(cleaned);
    }
    return cleaned;
}

} // namespace cognos
