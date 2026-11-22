#include "runtime/local_model_output.h"

#include <algorithm>
#include <array>
#include <cctype>

namespace cognos {
namespace {

// Exact banner from llama.cpp's tools/cli/cli-context.cpp. Do not remove
// arbitrary lines containing block characters: those may be the answer.
constexpr std::string_view kLlamaLogo =
    "▄▄ ▄▄\n"
    "██ ██\n"
    "██ ██  ▀▀█▄ ███▄███▄  ▀▀█▄    ▄████ ████▄ ████▄\n"
    "██ ██ ▄█▀██ ██ ██ ██ ▄█▀██    ██    ██ ██ ██ ██\n"
    "██ ██ ▀█▄██ ██ ██ ██ ▀█▄██ ██ ▀████ ████▀ ████▀\n"
    "                                    ██    ██\n"
    "                                    ▀▀    ▀▀\n";

bool is_space(char value) {
    return std::isspace(static_cast<unsigned char>(value)) != 0;
}

std::string_view trim_view(std::string_view text) {
    while (!text.empty() && is_space(text.front())) {
        text.remove_prefix(1);
    }
    while (!text.empty() && is_space(text.back())) {
        text.remove_suffix(1);
    }
    return text;
}

std::string normalize_newlines(std::string_view text) {
    std::string result;
    result.reserve(text.size());
    for (std::size_t i = 0; i < text.size(); ++i) {
        if (text[i] == '\r' && i + 1 < text.size() && text[i + 1] == '\n') {
            continue;
        }
        result.push_back(text[i]);
    }
    return result;
}

std::string_view first_line(std::string_view text) {
    return text.substr(0, text.find('\n'));
}

void remove_first_line(std::string_view& text) {
    const auto newline = text.find('\n');
    text.remove_prefix(newline == std::string_view::npos ? text.size() : newline + 1);
}

void trim_leading_blank_lines(std::string_view& text) {
    while (!text.empty() && trim_view(first_line(text)).empty()) {
        remove_first_line(text);
    }
}

void trim_blank_lines(std::string_view& text) {
    trim_leading_blank_lines(text);
    while (!text.empty()) {
        const auto newline = text.rfind('\n');
        const auto start = newline == std::string_view::npos ? 0 : newline + 1;
        if (!trim_view(text.substr(start)).empty()) {
            break;
        }
        text = text.substr(0, newline == std::string_view::npos ? 0 : newline);
    }
}

bool consume_line(std::string_view& text, std::string_view expected) {
    if (trim_view(first_line(text)) != expected) {
        return false;
    }
    remove_first_line(text);
    return true;
}

bool consume_metadata_line(std::string_view& text, std::string_view prefix) {
    if (!first_line(text).starts_with(prefix)) {
        return false;
    }
    remove_first_line(text);
    return true;
}

void remove_cli_banner(std::string_view& text) {
    std::string_view candidate = text;
    trim_leading_blank_lines(candidate);
    if (consume_line(candidate, "Loading model...")) {
        trim_leading_blank_lines(candidate);
    }
    if (!candidate.starts_with(kLlamaLogo)) {
        return;
    }
    candidate.remove_prefix(kLlamaLogo.size());
    trim_leading_blank_lines(candidate);
    if (!consume_metadata_line(candidate, "build      : ") ||
        !consume_metadata_line(candidate, "model      : ")) {
        return;
    }
    consume_metadata_line(candidate, "ftype      : ");
    if (!consume_metadata_line(candidate, "modalities : ")) {
        return;
    }
    consume_line(candidate, "using custom system prompt");
    trim_leading_blank_lines(candidate);
    if (!consume_line(candidate, "available commands:")) {
        return;
    }
    constexpr std::array commands{
        std::string_view("/exit or Ctrl+C     stop or exit"),
        std::string_view("/regen              regenerate the last response"),
        std::string_view("/clear              clear the chat history"),
        std::string_view("/read <file>        add a text file"),
        std::string_view("/glob <pattern>     add text files using globbing pattern"),
    };
    for (const auto command : commands) {
        if (!consume_line(candidate, command)) {
            return;
        }
    }
    constexpr std::array optional_commands{
        std::string_view("/image <file>       add an image file"),
        std::string_view("/audio <file>       add an audio file"),
        std::string_view("/video <file>       add a video file"),
    };
    for (const auto command : optional_commands) {
        consume_line(candidate, command);
    }

    // Commit only after the complete known banner has matched. A model may
    // legitimately begin its answer with "Loading model..." or a menu example.
    text = candidate;
}

bool is_timing_line(std::string_view line) {
    if (line.starts_with("    ") || line.starts_with('\t')) {
        return false;
    }
    line = trim_view(line);
    return line.starts_with("[ Prompt: ") &&
           line.find(" t/s | Generation: ") != std::string_view::npos &&
           line.ends_with(" t/s ]");
}

std::string_view last_line(std::string_view text) {
    const auto newline = text.rfind('\n');
    return text.substr(newline == std::string_view::npos ? 0 : newline + 1);
}

void remove_last_line(std::string_view& text) {
    const auto newline = text.rfind('\n');
    text = text.substr(0, newline == std::string_view::npos ? 0 : newline);
}

void remove_cli_footer(std::string_view& text) {
    // cli-context.cpp prints exactly one exit message after the response loop.
    // Repeated matching lines before it belong to the model, not the trailer.
    if (last_line(text) != "Exiting...") {
        return;
    }
    remove_last_line(text);
    trim_blank_lines(text);
    if (is_timing_line(last_line(text))) {
        remove_last_line(text);
        trim_blank_lines(text);
    }
}

bool remove_echo(std::string_view& text, const std::string& echo) {
    if (!text.starts_with(echo) ||
        (text.size() > echo.size() && text[echo.size()] != '\n')) {
        return false;
    }
    text.remove_prefix(echo.size());
    trim_blank_lines(text);
    return true;
}

bool starts_with_final_label(std::string_view text) {
    constexpr std::string_view label = "final:";
    if (text.size() < label.size()) {
        return false;
    }
    for (std::size_t i = 0; i < label.size(); ++i) {
        if (std::tolower(static_cast<unsigned char>(text[i])) != label[i]) {
            return false;
        }
    }
    return text.size() == label.size() || is_space(text[label.size()]);
}

} // namespace

std::string clean_llama_cli_output(std::string_view output,
                                   std::string_view expected_prompt) {
    const std::string normalized = normalize_newlines(output);
    std::string_view answer = normalized;

    // Only inspect framing at the boundaries. Once the answer begins, its
    // whitespace, quotes, code and diagnostic-looking text belong to the model.
    remove_cli_banner(answer);
    trim_leading_blank_lines(answer);

    if (!expected_prompt.empty()) {
        // Current llama-cli echoes at most 500 original bytes. Match that
        // complete known echo, never a generic leading '>' or an arbitrary block.
        bool removed = false;
        if (expected_prompt.size() > 500) {
            removed = remove_echo(answer, "> " + normalize_newlines(expected_prompt.substr(0, 500)) +
                                              " ... (truncated)");
        }
        if (!removed) {
            remove_echo(answer, "> " + normalize_newlines(expected_prompt));
        }
    }

    trim_blank_lines(answer);
    remove_cli_footer(answer);

    // Existing Cognos prompts request a leading FINAL: envelope. Embedded
    // occurrences (including examples in code blocks) must never truncate text.
    // VERDICT: is kept verbatim for the analytic role's response parser.
    if (starts_with_final_label(answer)) {
        answer.remove_prefix(6);
        while (!answer.empty() && (answer.front() == ' ' || answer.front() == '\t')) {
            answer.remove_prefix(1);
        }
        trim_blank_lines(answer);
    }
    return std::string(answer);
}

bool has_usable_llama_output(std::string_view output) {
    return std::any_of(output.begin(), output.end(), [](char value) {
        return !is_space(value);
    });
}

} // namespace cognos
