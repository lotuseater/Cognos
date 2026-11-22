#include "common/command_catalog.h"

#include "common/text_utils.h"

#include <algorithm>
#include <cctype>
#include <fstream>
#include <sstream>
#include <unordered_set>
#include <utility>

namespace cognos {
namespace fs = std::filesystem;

namespace {

bool extract_json_string_field(const std::string& line,
                               const std::string& key,
                               std::string& value) {
    const std::string quoted_key = '"' + key + '"';
    const std::size_t key_pos = line.find(quoted_key);
    if (key_pos == std::string::npos) {
        return false;
    }

    std::size_t cursor = line.find(':', key_pos + quoted_key.size());
    if (cursor == std::string::npos) {
        return false;
    }
    ++cursor;
    while (cursor < line.size() && std::isspace(static_cast<unsigned char>(line[cursor]))) {
        ++cursor;
    }
    if (cursor >= line.size() || line[cursor] != '"') {
        return false;
    }
    ++cursor;

    value.clear();
    bool escaped = false;
    for (; cursor < line.size(); ++cursor) {
        const char ch = line[cursor];
        if (escaped) {
            switch (ch) {
                case 'n': value.push_back('\n'); break;
                case 'r': value.push_back('\r'); break;
                case 't': value.push_back('\t'); break;
                case '\\': value.push_back('\\'); break;
                case '"': value.push_back('"'); break;
                default: value.push_back(ch); break;
            }
            escaped = false;
            continue;
        }
        if (ch == '\\') {
            escaped = true;
            continue;
        }
        if (ch == '"') {
            return true;
        }
        value.push_back(ch);
    }
    return false;
}

std::vector<std::string> tokenize_catalog_text(const std::string& text) {
    std::vector<std::string> tokens;
    std::unordered_set<std::string> seen;
    std::istringstream iss(normalize_text(text));
    std::string token;
    while (iss >> token) {
        if (token.size() < 2) {
            continue;
        }
        if (seen.insert(token).second) {
            tokens.push_back(token);
        }
    }
    return tokens;
}

double overlap_score(const std::vector<std::string>& lhs,
                     const std::vector<std::string>& rhs) {
    if (lhs.empty() || rhs.empty()) {
        return 0.0;
    }
    std::unordered_set<std::string> rhs_set(rhs.begin(), rhs.end());
    std::size_t hits = 0;
    for (const auto& token : lhs) {
        if (rhs_set.contains(token)) {
            ++hits;
        }
    }
    return static_cast<double>(hits) / static_cast<double>(lhs.size());
}

bool looks_like_help_intent(const std::vector<std::string>& query_tokens) {
    std::ostringstream joined;
    for (std::size_t index = 0; index < query_tokens.size(); ++index) {
        if (index > 0) {
            joined << ' ';
        }
        joined << query_tokens[index];
    }
    const std::string joined_text = joined.str();

    if (joined_text.find("how do i use") != std::string::npos ||
        joined_text.find("how do use") != std::string::npos ||
        joined_text.find("how to use") != std::string::npos ||
        joined_text.find("what command") != std::string::npos ||
        joined_text.find("show help") != std::string::npos ||
        joined_text.find("available commands") != std::string::npos) {
        return true;
    }
    static const std::unordered_set<std::string> help_tokens = {
        "command", "commands", "help", "usage", "show",
        "status", "train", "training", "eval", "evaluate", "workflow",
        "adapter", "model", "memory", "corpus", "setup", "start"
    };
    return std::any_of(query_tokens.begin(), query_tokens.end(), [](const std::string& token) {
        return help_tokens.contains(token);
    });
}

std::vector<std::string> tokenize_catalog_phrase(const std::string& text) {
    std::vector<std::string> tokens;
    std::string token;
    for (const unsigned char ch : normalize_text(text)) {
        if (std::isalnum(ch) || ch == '_') {
            token.push_back(static_cast<char>(ch));
        } else if (!token.empty()) {
            tokens.push_back(std::move(token));
            token.clear();
        }
    }
    if (!token.empty()) {
        tokens.push_back(std::move(token));
    }
    return tokens;
}

bool query_mentions_phrase(const std::vector<std::string>& query_tokens,
                           const std::string& candidate_text) {
    const auto candidate_tokens = tokenize_catalog_phrase(candidate_text);
    if (candidate_tokens.empty() || candidate_tokens.size() > query_tokens.size()) {
        return false;
    }
    for (std::size_t start = 0; start + candidate_tokens.size() <= query_tokens.size(); ++start) {
        bool matches = true;
        for (std::size_t offset = 0; offset < candidate_tokens.size(); ++offset) {
            if (query_tokens[start + offset] != candidate_tokens[offset]) {
                matches = false;
                break;
            }
        }
        if (matches) {
            return true;
        }
    }
    return false;
}

std::vector<CommandCatalogEntry> builtin_catalog() {
    return {
        {"help", "?", "workflow", "Show the available commands.", "Print the interactive command list and workflow summary.", "./build/cognos help", "show help|what commands are available|how do i use cognos"},
        {"native-memory-train", "train|native-train", "workflow", "Ingest the dataset into native memory and corpus storage.", "Refresh corpus.sqlite, corpus_dense.bin, cognos_v1.bin, and system1_weights.bin from training_data.jsonl.", "./build/cognos native-memory-train", "how do i train native memory|ingest the dataset|refresh corpus"},
        {"corpus-audit", "audit-corpus|audit", "workflow", "Audit dataset-vs-corpus truth coverage.", "Compare training_data.jsonl, corpus.sqlite, and coverage artifacts to find missing, placeholder-only, duplicate-only, or non-searchable sources.", "./build/cognos corpus-audit", "audit corpus coverage|why is a book missing from corpus|check searchable sources"},
        {"adapter-train", "lora-train|fine-tune", "workflow", "Build the SFT dataset and run the MLX LoRA pipeline.", "Create grounded SFT JSONL splits, train a local adapter with MLX, fuse it, and export a GGUF runtime artifact.", "./build/cognos adapter-train", "how do i fine tune the local model|train the adapter|run mlx lora|how do i use adapter-train?|what does adapter-train do?"},
        {"hybrid-eval", "eval|evaluate", "workflow", "Compare native-only, local-only, and fused hybrid responses.", "Run the hybrid evaluation matrix and print workflow summaries for the current runtime and memory stack.", "./build/cognos hybrid-eval", "how do i evaluate cognos|run hybrid eval|test the model"},
        {"model-status", "status|llm-status", "workflow", "Show runtime GGUF and adapter status.", "Print the active llama.cpp backend, model id, quantization, adapter state, and adapter-manager summary.", "./build/cognos model-status", "what command shows runtime gguf and adapter status|check local model status|show adapter status"},
        {"look", "inspect-screen|screen", "interaction", "Capture and analyze the current screen.", "Run the visual grounding path so Cognos can reason over simulated or live screen evidence.", "look", "inspect the screen|analyze the current screen|look at the ui"},
        {"stats", "memory-stats", "inspection", "Show memory counts and training summary.", "Print native memory counts together with training summary information already loaded by the trainer.", "stats", "show stats|memory counts|training summary|how do i use stats?|what does stats do?"},
        {"memory", "top-memory", "inspection", "Show the most salient memories.", "Display the top-N most salient memory nodes. The default count is 5 when no number is supplied.", "memory 5", "show top memories|most salient memories|inspect memory list|how do i use memory?|what does memory do?"},
        {"recall", "retrieve", "inspection", "Retrieve the best memories for a free-form query.", "Search the native memory graph for the best matching memories and print the grounded results.", "recall <query>", "retrieve memory for a query|recall evidence|search memory|how do i use recall?|what does recall do?"},
        {"explain", "why-retrieved", "inspection", "Explain the retrieval scoring breakdown.", "Search memory and print the detailed score explanation for each returned match.", "explain <query>", "why did this memory match|explain retrieval scoring|debug recall|how do i use explain?|what does explain do?"},
        {"forget", "delete-memory", "memory", "Remove a memory node by id.", "Forget a specific memory node such as mem_12 without resetting the whole model.", "forget mem_12", "remove a memory node|delete mem_12|forget one memory"},
        {"decay", "age-memories", "memory", "Run one decay cycle over all memories.", "Advance the forgetting/decay process for the current native memory graph.", "decay", "decay memories|age memories|run forgetting|how do i use decay?|what does decay do?"},
        {"quit", "exit", "interaction", "Exit the interactive shell.", "Stop the interactive Cognos terminal session.", "quit", "exit cognos|leave the shell|quit"},
    };
}

} // namespace

fs::path default_command_catalog_path(const StorageLayout& layout) {
    return layout.repo_root / "docs" / "command_catalog.jsonl";
}

std::vector<std::string> split_catalog_field(const std::string& text) {
    std::vector<std::string> values;
    std::string current;
    std::istringstream iss(text);
    while (std::getline(iss, current, '|')) {
        current = trim(current);
        if (!current.empty()) {
            values.push_back(current);
        }
    }
    return values;
}

std::vector<CommandCatalogEntry> load_command_catalog(const StorageLayout& layout) {
    const fs::path path = default_command_catalog_path(layout);
    std::ifstream in(path);
    if (!in.is_open()) {
        return builtin_catalog();
    }

    std::vector<CommandCatalogEntry> entries;
    std::string line;
    while (std::getline(in, line)) {
        line = trim(line);
        if (line.empty()) {
            continue;
        }
        CommandCatalogEntry entry;
        if (!extract_json_string_field(line, "command", entry.command)) {
            continue;
        }
        (void)extract_json_string_field(line, "aliases", entry.aliases);
        (void)extract_json_string_field(line, "category", entry.category);
        (void)extract_json_string_field(line, "summary", entry.summary);
        (void)extract_json_string_field(line, "details", entry.details);
        (void)extract_json_string_field(line, "usage", entry.usage);
        (void)extract_json_string_field(line, "prompts", entry.prompts);
        entries.push_back(std::move(entry));
    }
    return entries.empty() ? builtin_catalog() : entries;
}

std::optional<CommandCatalogEntry> find_command_entry(
    const std::string& command,
    const std::vector<CommandCatalogEntry>& entries) {
    const std::string normalized_command = sanitize_atom(command);
    for (const auto& entry : entries) {
        if (sanitize_atom(entry.command) == normalized_command) {
            return entry;
        }
        for (const auto& alias : split_catalog_field(entry.aliases)) {
            if (sanitize_atom(alias) == normalized_command) {
                return entry;
            }
        }
    }
    return std::nullopt;
}

std::optional<CommandCatalogMatch> match_command_catalog_query(
    const std::string& query,
    const std::vector<CommandCatalogEntry>& entries) {
    const std::string normalized_query = sanitize_atom(query);
    const std::vector<std::string> query_tokens = tokenize_catalog_text(query);
    // Mention matching needs ordered words with boundaries, not the deduplicated
    // scoring tokens or a substring search ("constraints" is not alias "train").
    const std::vector<std::string> query_phrase_tokens = tokenize_catalog_phrase(query);
    const bool help_intent = looks_like_help_intent(query_tokens);
    CommandCatalogMatch best_match;
    bool found = false;

    for (const auto& entry : entries) {
        double score = 0.0;
        std::string rationale;
        if (sanitize_atom(entry.command) == normalized_query) {
            score = 0.99;
            rationale = "exact command match";
        } else {
            for (const auto& alias : split_catalog_field(entry.aliases)) {
                if (sanitize_atom(alias) == normalized_query) {
                    score = 0.95;
                    rationale = "exact alias match";
                    break;
                }
            }
        }

        if (score < 0.96) {
            for (const auto& prompt : split_catalog_field(entry.prompts)) {
                if (sanitize_atom(prompt) == normalized_query) {
                    score = 0.96;
                    rationale = "exact prompt example match";
                    break;
                }
            }
        }

        if (score < 0.90 && help_intent) {
            const auto entry_tokens = tokenize_catalog_text(entry.command + " " + entry.aliases + " " +
                                                            entry.summary + " " + entry.details + " " +
                                                            entry.prompts);
            const double overlap = overlap_score(query_tokens, entry_tokens);
            const bool mentions_command = query_mentions_phrase(query_phrase_tokens, entry.command);
            bool mentions_alias = false;
            for (const auto& alias : split_catalog_field(entry.aliases)) {
                if (query_mentions_phrase(query_phrase_tokens, alias)) {
                    mentions_alias = true;
                    break;
                }
            }
            if (mentions_command) {
                score = std::max(score, 0.94);
            } else if (mentions_alias) {
                score = std::max(score, 0.90);
            }
            score = std::max(score,
                             0.72 * overlap +
                                 (mentions_command ? 0.26 : 0.0) +
                                 (mentions_alias ? 0.18 : 0.0));
            if (score > 0.0 && rationale.empty()) {
                if (mentions_command) {
                    rationale = "query mentions the command name";
                } else if (mentions_alias) {
                    rationale = "query mentions a command alias";
                } else {
                    rationale = "prompt overlap with command catalog";
                }
            }
        }

        if (!found || score > best_match.score) {
            best_match.entry = entry;
            best_match.score = score;
            best_match.rationale = rationale;
            found = true;
        }
    }

    if (!found || best_match.score < 0.28) {
        return std::nullopt;
    }
    return best_match;
}

std::string render_command_help(const std::vector<CommandCatalogEntry>& entries) {
    std::ostringstream out;
    out << "Commands:\n";
    for (const auto& entry : entries) {
        out << "  " << entry.command;
        if (entry.command.size() < 25) {
            out << std::string(25 - entry.command.size(), ' ');
        } else {
            out << ' ';
        }
        out << " - " << entry.summary << '\n';
    }
    out << "Any other input is routed through the Planner/Reviewer loop.\n";
    return out.str();
}

} // namespace cognos
