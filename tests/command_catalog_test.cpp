#include "common/command_catalog.h"

#include <iostream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace {

int checks = 0;

void expect(bool condition, std::string_view description) {
    ++checks;
    if (!condition) {
        throw std::runtime_error(std::string(description));
    }
}

void expect_command(const std::vector<cognos::CommandCatalogEntry>& catalog,
                    const std::string& query, std::string_view command,
                    std::string_view description) {
    const auto match = cognos::match_command_catalog_query(query, catalog);
    expect(match.has_value() && match->entry.command == command && match->score >= 0.90,
           description);
}

void test_command_mentions(const std::vector<cognos::CommandCatalogEntry>& catalog) {
    expect_command(catalog, "native-memory-train", "native-memory-train", "exact command is preserved");
    expect_command(catalog, "TRAIN", "native-memory-train", "case-insensitive exact alias is preserved");
    expect_command(catalog, "NATIVE-TRAIN", "native-memory-train", "hyphenated alias is preserved");
    expect_command(catalog, "How do I use STATS?", "stats", "punctuated command help is preserved");
    expect_command(catalog, "Show (MODEL-STATUS), please.", "model-status",
                   "parentheses and terminal punctuation bound a command");
    expect_command(catalog, "Show FINE-TUNE usage, please.", "adapter-train",
                   "punctuated multiword alias is preserved");
    expect_command(catalog, "Show native   memory\ntrain usage.", "native-memory-train",
                   "command phrases allow normalized whitespace");
    expect_command(catalog, "Show ./build/cognos native-memory-train usage.", "native-memory-train",
                   "a command in its invocation remains recognizable");
    expect_command(catalog, "Show memory usage, then native-memory-train.", "native-memory-train",
                   "earlier repeated words do not break a later command phrase");
}

void test_word_boundaries(const std::vector<cognos::CommandCatalogEntry>& catalog) {
    const std::vector<std::string> unrelated_queries{
        "Start constraint solving for this Python function.",
        "Implement window(items, start, count). Return a new list of selected integers. "
        "Inputs obey the stated types and constraints. Do not modify the supplied lists.",
        "Show a calculation for stats_total in this ordinary Python function, returning integer values.",
        "Start a retriever implementation for an ordinary Python collection of integer values.",
    };
    for (const auto& query : unrelated_queries) {
        expect(!cognos::match_command_catalog_query(query, catalog).has_value(),
               "a substring inside an unrelated word or identifier must not route to a command");
    }
}

void test_ordered_phrases() {
    const std::vector<cognos::CommandCatalogEntry> catalog{
        {"sync sync", "repeat repeat", "", "", "", "", ""},
        {"native memory train", "native train", "", "", "", "", ""},
    };
    expect_command(catalog, "show sync sync usage", "sync sync",
                   "repeated command words are preserved during phrase matching");
    expect_command(catalog, "show repeat repeat usage", "sync sync",
                   "repeated alias words are preserved during phrase matching");
    for (const std::string query : {"show sync unrelated sync usage", "show repeat unrelated repeat usage"}) {
        const auto match = cognos::match_command_catalog_query(query, catalog);
        expect(!match.has_value() || match->score < 0.90,
               "separated words must not become an exact command or alias mention");
    }
    expect_command(catalog, "show native memory train usage", "native memory train",
                   "a multiword command is recognized in order");
    const auto reversed = cognos::match_command_catalog_query("show train memory native usage", catalog);
    expect(!reversed.has_value() || reversed->score < 0.90,
           "bag-of-words overlap is not an exact phrase mention");
}

} // namespace

int main() {
    try {
        const auto catalog = cognos::load_command_catalog();
        test_command_mentions(catalog);
        test_word_boundaries(catalog);
        test_ordered_phrases();
        std::cout << "command_catalog_test: " << checks << " checks passed\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "command_catalog_test failed: " << error.what() << '\n';
        return 1;
    }
}
