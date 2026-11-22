#include "runtime/local_model_output.h"

#include <iostream>
#include <stdexcept>
#include <string>
#include <string_view>

namespace {

int checks = 0;

void expect(bool condition, std::string_view description) {
    ++checks;
    if (!condition) {
        throw std::runtime_error(std::string(description));
    }
}

void expect_output(std::string_view raw, std::string_view expected,
                   std::string_view description, std::string_view prompt = {}) {
    expect(cognos::clean_llama_cli_output(raw, prompt) == expected, description);
}

void test_short_answers() {
    for (const std::string_view answer : {"42", "Yes", "0", "OK", "No", "Так"}) {
        expect_output(answer, answer, "short answer must survive cleanup");
        expect(cognos::has_usable_llama_output(answer), "short answer must be usable");
    }
    expect(!cognos::has_usable_llama_output(" \t\r\n"), "whitespace is not an answer");
    expect_output("\n\t\n", "", "blank output must remain empty");
}

void test_markup_is_preserved() {
    const std::string quote = "> Source evidence\nIts explanation follows immediately.\n\nNext paragraph.";
    expect_output(quote, quote, "blockquote must not swallow the following paragraph");
    const std::string code =
        "```cpp\n"
        "    if (x > 0) {\n"
        "        log(\"Final: do not truncate this code\");\n"
        "        log(\"VERDICT: keep this example\");\n"
        "    }\n"
        "```\n\n"
        "A line with a hard break.  \nNext line.";
    expect_output(code, code, "code indentation, blank lines and hard breaks must survive");
    expect_output("    return 0;\n    // indented code", "    return 0;\n    // indented code",
                  "first-line indentation is content");
    expect_output("    build      : example\n    Exiting...", "    build      : example\n    Exiting...",
                  "indented diagnostic examples are code, not transport framing");
    expect_output("██ a bar chart ▄▄\n██", "██ a bar chart ▄▄\n██",
                  "block characters alone must not be classified as the CLI logo");
    expect_output("Loading model weights takes time.", "Loading model weights takes time.",
                  "ordinary prose about model loading must survive");
    expect_output("Loading model...\nDone.", "Loading model...\nDone.",
                  "a bare loading message is model content without a complete CLI banner");
    expect_output("available commands:\nTry :help.", "available commands:\nTry :help.",
                  "a model's command menu must survive without a complete CLI banner");
    expect_output("build      : release\nDetails.", "build      : release\nDetails.",
                  "a metadata example must survive without a complete CLI banner");
    expect_output("First paragraph.\n\nbuild      : example\nExiting...\nLast paragraph.",
                  "First paragraph.\n\nbuild      : example\nExiting...\nLast paragraph.",
                  "diagnostic-looking lines inside an answer are content");
}

void test_response_labels() {
    expect_output("FINAL: 42", "42", "leading final envelope must be removed");
    expect_output("final:\n    return 0;", "    return 0;", "final envelope must preserve code indentation");
    expect_output("FINAL:", "", "an empty final envelope is not an answer");
    expect_output("The final: value is zero; verdict: accepted.",
                  "The final: value is zero; verdict: accepted.", "inline markers must not truncate prose");
    expect_output("First result.\nFINAL: quoted example", "First result.\nFINAL: quoted example",
                  "a later final marker is not a response envelope");
    expect_output("VERDICT: APPROVE\nREASON: Grounded.\nREVISION: None.",
                  "VERDICT: APPROVE\nREASON: Grounded.\nREVISION: None.",
                  "analytic verdict format must remain intact");
}

void test_prompt_echoes() {
    const std::string prompt = "Explain this quote.\n\n> It has two lines.\nPreserve them.";
    expect_output("> " + prompt + "\n\n> Actual answer\nExplanation.\n\nExiting...\n",
                  "> Actual answer\nExplanation.", "only the exact multiline prompt echo is removed", prompt);
    expect_output("> An unrelated quote\nExplanation", "> An unrelated quote\nExplanation",
                  "a nonmatching blockquote must survive", prompt);
    expect_output("> Explain this quote.extra\nAnswer", "> Explain this quote.extra\nAnswer",
                  "a prompt prefix is not an exact prompt echo", "Explain this quote.");
    const std::string long_prompt(620, 'q');
    expect_output("> " + long_prompt.substr(0, 500) + " ... (truncated)\n\nFINAL: Yes\n",
                  "Yes", "the CLI's 500-byte abbreviated prompt echo is removed", long_prompt);
    expect_output("> " + long_prompt + "\n0\n", "0", "full long prompt echoes remain supported", long_prompt);
    expect_output("> just input\n\nExiting...\n", "", "echo-only output is not an answer", "just input");
    expect_output("> question\r\n\r\nFINAL: 0\r\n\r\nExiting...\r\n", "0",
                  "CRLF transport output is normalized", "question");
    expect_output("> first\r\nsecond\r\n\r\n42\r\n", "42",
                  "CRLF in the known prompt is normalized before matching", "first\r\nsecond");
    const std::string padded_prompt = "\n\nquestion\n";
    expect_output("\n> " + padded_prompt + "\n\nFINAL: Yes\n\nExiting...\n", "Yes",
                  "the exact prompt echo includes its leading and trailing newlines", padded_prompt);
}

void test_cli_footer_is_removed_once() {
    expect_output("FINAL: The last output line is:\nExiting...\n\nExiting...\n",
                  "The last output line is:\nExiting...",
                  "only one exit footer may be removed, preserving the model's last line");
    expect_output("Exiting...\n\nExiting...\n", "Exiting...",
                  "a literal exit-message answer must survive the real CLI footer");
    const std::string timing = "[ Prompt: 100.0 t/s | Generation: 20.0 t/s ]";
    expect_output(timing, timing, "a timing example without an exit footer is model content");
    expect_output("An example:\n" + timing + "\n\n" + timing + "\n\nExiting...\n",
                  "An example:\n" + timing,
                  "only the one timing line adjacent to the exit footer may be removed");
}

void test_known_cli_framing() {
    // Fixture follows llama.cpp tools/cli/cli-context.cpp, including its logo,
    // metadata, command menu, timing trailer and exit message.
    const std::string banner =
        "\nLoading model...\n\n"
        "▄▄ ▄▄\n"
        "██ ██\n"
        "██ ██  ▀▀█▄ ███▄███▄  ▀▀█▄    ▄████ ████▄ ████▄\n"
        "██ ██ ▄█▀██ ██ ██ ██ ▄█▀██    ██    ██ ██ ██ ██\n"
        "██ ██ ▀█▄██ ██ ██ ██ ▀█▄██ ██ ▀████ ████▀ ████▀\n"
        "                                    ██    ██\n"
        "                                    ▀▀    ▀▀\n\n"
        "build      : test-build\nmodel      : test-model\nftype      : Q4_K_M\n"
        "modalities : text, vision\nusing custom system prompt\n\n"
        "available commands:\n"
        "  /exit or Ctrl+C     stop or exit\n"
        "  /regen              regenerate the last response\n"
        "  /clear              clear the chat history\n"
        "  /read <file>        add a text file\n"
        "  /glob <pattern>     add text files using globbing pattern\n"
        "  /image <file>       add an image file\n"
        "  /audio <file>       add an audio file\n"
        "  /video <file>       add a video file\n\n";
    expect_output(banner + "> question\n\nFINAL: 42\n\n"
                  "[ Prompt: 100.0 t/s | Generation: 20.0 t/s ]\n\nExiting...\n",
                  "42", "known CLI framing must not become answer text", "question");
    expect_output(banner + "Loading model...\nDone.\n\nExiting...\n",
                  "Loading model...\nDone.",
                  "startup-like model content after the complete banner must survive");
    const std::string partial_banner = banner.substr(0, banner.find("available commands:"));
    expect_output(partial_banner + "An example of metadata.",
                  partial_banner.substr(1) + "An example of metadata.",
                  "an incomplete banner must not authorize stripping generic startup text");
    const std::string noise = cognos::clean_llama_cli_output(banner + "Exiting...\n");
    expect(noise.empty(), "noise-only CLI output must clean to empty");
    expect(!cognos::has_usable_llama_output(noise), "noise-only CLI output must not be usable");
}

} // namespace

int main() {
    try {
        test_short_answers();
        test_markup_is_preserved();
        test_response_labels();
        test_prompt_echoes();
        test_cli_footer_is_removed_once();
        test_known_cli_framing();
        std::cout << "local_model_output_test: " << checks << " checks passed\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "local_model_output_test failed: " << error.what() << '\n';
        return 1;
    }
}
