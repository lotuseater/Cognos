#pragma once

#include <charconv>
#include <cmath>
#include <limits>
#include <string>
#include <string_view>
#include <system_error>

namespace cognos::json {

// Escape a UTF-8 string's JSON syntax and all U+0000..U+001F controls.
// Non-ASCII UTF-8 bytes remain unchanged; callers retain the original text.
[[nodiscard]] inline std::string escape(std::string_view value) {
    constexpr char hex[] = "0123456789abcdef";
    std::string result;
    result.reserve(value.size());
    for (const unsigned char ch : value) {
        switch (ch) {
            case '\\': result += "\\\\"; break;
            case '"': result += "\\\""; break;
            case '\b': result += "\\b"; break;
            case '\f': result += "\\f"; break;
            case '\n': result += "\\n"; break;
            case '\r': result += "\\r"; break;
            case '\t': result += "\\t"; break;
            default:
                if (ch < 0x20) {
                    result += "\\u00";
                    result.push_back(hex[ch >> 4]);
                    result.push_back(hex[ch & 0x0f]);
                } else {
                    result.push_back(static_cast<char>(ch));
                }
        }
    }
    return result;
}

// JSON has no NaN or infinity literals. Keep invalid raw observations auditable
// as null without emitting an invalid JSONL record or a fabricated finite value.
[[nodiscard]] inline std::string number(double value) {
    if (!std::isfinite(value)) {
        return "null";
    }
    char buffer[64];
    const auto [end, error] = std::to_chars(
        buffer, buffer + sizeof(buffer), value, std::chars_format::general,
        std::numeric_limits<double>::max_digits10);
    return error == std::errc{} ? std::string(buffer, end) : "null";
}

} // namespace cognos::json
