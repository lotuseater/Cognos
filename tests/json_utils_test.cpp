#include "common/json_utils.h"

#include <charconv>
#include <iostream>
#include <limits>
#include <locale>
#include <stdexcept>
#include <string>

namespace {
void expect(bool condition, const char* message) {
    if (!condition) throw std::runtime_error(message);
}

struct CommaDecimal final : std::numpunct<char> {
    char do_decimal_point() const override { return ','; }
};

void test_syntax_and_controls() {
    expect(cognos::json::escape("a\"b\\c\n\r\t\b\f") ==
               "a\\\"b\\\\c\\n\\r\\t\\b\\f", "JSON syntax/control escaping failed");
    const std::string controls{'\0', '\x01', '\x1f'};
    expect(cognos::json::escape(controls) == "\\u0000\\u0001\\u001f",
           "low controls must not remain literal in JSON");
    expect(cognos::json::escape("Привіт, Qwen") == "Привіт, Qwen",
           "UTF-8 text must be preserved");
}

void test_nonfinite_numbers() {
    expect(cognos::json::number(std::numeric_limits<double>::quiet_NaN()) == "null",
           "NaN must serialize as null");
    expect(cognos::json::number(std::numeric_limits<double>::infinity()) == "null" &&
               cognos::json::number(-std::numeric_limits<double>::infinity()) == "null",
           "infinities must serialize as null");
}

void test_finite_roundtrip() {
    for (double original : {0.0, -0.0, 0.1, 1.25, -17.0,
                            std::numeric_limits<double>::min(),
                            std::numeric_limits<double>::max()}) {
        const auto encoded = cognos::json::number(original);
        double decoded = 0;
        const auto [end, error] = std::from_chars(encoded.data(), encoded.data() + encoded.size(), decoded);
        expect(error == std::errc{} && end == encoded.data() + encoded.size() && decoded == original,
               "finite JSON numbers must round-trip without losing precision");
    }
}

void test_locale_independence() {
    const std::locale previous = std::locale();
    std::locale::global(std::locale(previous, new CommaDecimal));
    const auto encoded = cognos::json::number(1.25);
    std::locale::global(previous);
    expect(encoded == "1.25", "JSON decimal separator must not depend on the process locale");
}
} // namespace

int main() {
    try {
        test_syntax_and_controls();
        test_nonfinite_numbers();
        test_finite_roundtrip();
        test_locale_independence();
        std::cout << "JSON utilities: 4 regression tests passed\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "JSON regression failed: " << error.what() << '\n';
        return 1;
    }
}
