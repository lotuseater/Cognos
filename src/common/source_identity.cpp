#include "common/source_identity.h"

#include "common/text_utils.h"

#include <algorithm>
#include <cctype>

namespace cognos {
namespace {

std::string lowercase(std::string value) {
    std::transform(value.begin(), value.end(), value.begin(), [](unsigned char ch) {
        return static_cast<char>(std::tolower(ch));
    });
    return value;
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
