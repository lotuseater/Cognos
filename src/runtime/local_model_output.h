#pragma once

#include <string>
#include <string_view>

namespace cognos {

// Remove known llama-cli framing without interpreting Markdown or arbitrary
// answer text. expected_prompt identifies an echoed input, including the CLI's
// 500-byte abbreviated form; an unrelated leading blockquote is left intact.
[[nodiscard]] std::string clean_llama_cli_output(std::string_view output,
                                                std::string_view expected_prompt = {});

// A successful generation may legitimately be a single character, e.g. "0".
[[nodiscard]] bool has_usable_llama_output(std::string_view output);

} // namespace cognos
