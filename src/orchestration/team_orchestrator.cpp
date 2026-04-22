#include "orchestration/team_orchestrator.h"

#include "common/source_identity.h"
#include "common/text_utils.h"

#include <algorithm>
#include <array>
#include <cctype>
#include <cstdlib>
#include <fstream>
#include <numeric>
#include <optional>
#include <sstream>
#include <string_view>
#include <unordered_set>

namespace cognos {
namespace {

std::string strip_source_banner(const std::string& text);
std::string collapse_whitespace(const std::string& text);
std::string first_sentence_or_excerpt(const std::string& text, std::size_t max_chars = 220);
std::string synthesize_evidence_only_comparison(const Blackboard& blackboard);
std::string synthesize_evidence_only_similarity(const Blackboard& blackboard);
std::string synthesize_evidence_only_schema_answer(const Blackboard& blackboard);
std::string synthesize_evidence_only_relation_answer(const Blackboard& blackboard,
                                                     const KnowledgeBase* kb);
double corroborated_evidence_score(const Blackboard& blackboard);
bool objective_requests_comparison(const Blackboard& blackboard);
bool objective_requests_similarity_reasoning(const Blackboard& blackboard);
bool objective_requests_explanation(const Blackboard& blackboard);
bool objective_requests_how_reasoning(const Blackboard& blackboard);
bool objective_requests_why_reasoning(const Blackboard& blackboard);
bool objective_requests_causal_reasoning(const Blackboard& blackboard);
bool objective_requests_dependency_reasoning(const Blackboard& blackboard);
bool objective_requests_visual_action(const Blackboard& blackboard);
void append_relation_evidence_cards(Blackboard& blackboard, const KnowledgeBase& kb);
const EvidenceCard* best_relation_support_for_anchor(const Blackboard& blackboard,
                                                     const EvidenceCard& anchor,
                                                     int min_depth,
                                                     int max_depth,
                                                     std::string_view parent_linked_memory_id = {},
                                                     std::string_view preferred_relation = {});
double relation_alignment_score(const EvidenceCard& card, const Blackboard& blackboard);
double relation_chain_compatibility(std::string_view parent_relation,
                                    std::string_view child_relation,
                                    const Blackboard& blackboard);
double text_focus_coverage(const std::string& text,
                           const std::vector<std::string>& focus_terms);
double clamp_unit(double value);
std::vector<std::string> sentence_candidates(const std::string& text);
std::string decapitalize_leading_alpha(std::string text);

struct SupportedSentenceCandidate {
    std::string sentence;
    std::string signature;
    std::string source_key;
    double base_score = 0.0;
    double corroboration = 0.0;
    double score = 0.0;
    std::size_t supporter_count = 1;
    std::size_t distinct_source_count = 1;
};

struct ComparisonTargets {
    std::string left;
    std::string right;
};

std::string lowercase(std::string value) {
    std::transform(value.begin(), value.end(), value.begin(), [](unsigned char ch) {
        return static_cast<char>(std::tolower(ch));
    });
    return value;
}

bool contains_token(const std::string& haystack, const std::string& needle) {
    return lowercase(haystack).find(lowercase(needle)) != std::string::npos;
}

std::string trim_ascii_whitespace(std::string value) {
    auto is_space = [](unsigned char ch) {
        return std::isspace(ch) != 0;
    };
    while (!value.empty() && is_space(static_cast<unsigned char>(value.front()))) {
        value.erase(value.begin());
    }
    while (!value.empty() && is_space(static_cast<unsigned char>(value.back()))) {
        value.pop_back();
    }
    return value;
}

std::optional<std::string> match_self_knowledge_query(const std::string& objective) {
    const std::string normalized = normalize_text(objective);
    if (normalized.find("who are you") != std::string::npos ||
        normalized.find("what are you") != std::string::npos ||
        normalized.find("what is cognos") != std::string::npos) {
        return "I am Cognos, a local-first hybrid cognitive assistant written in C++23. "
               "I combine a native memory graph, a grounded corpus store, dual-role orchestration, "
               "and a local llama.cpp runtime.";
    }
    if (normalized.find("how does cognos work") != std::string::npos ||
        normalized.find("how cognos works") != std::string::npos) {
        return "Cognos works as a local-first hybrid system: books and other sources become training_data.jsonl, "
               "native-memory-train ingests that data into corpus.sqlite, distilled native memory artifacts such as "
               "cognos_v1.bin and system1_weights.bin, and a local llama.cpp runtime helps with grounded synthesis.";
    }
    if ((normalized.find("file") != std::string::npos || normalized.find("stores") != std::string::npos) &&
        normalized.find("corpus") != std::string::npos) {
        return "The corpus is stored in `corpus.sqlite`.";
    }
    if ((normalized.find("file") != std::string::npos || normalized.find("stores") != std::string::npos) &&
        (normalized.find("knowledge base") != std::string::npos ||
         normalized.find("native knowledge base") != std::string::npos ||
         normalized.find("native model") != std::string::npos)) {
        return "The native knowledge base is stored in `cognos_v1.bin`.";
    }
    if ((normalized.find("file") != std::string::npos || normalized.find("stores") != std::string::npos) &&
        normalized.find("system1") != std::string::npos) {
        return "System1 weights are stored in `system1_weights.bin`.";
    }
    if (normalized.find("gguf") != std::string::npos &&
        (normalized.find("where") != std::string::npos || normalized.find("stored") != std::string::npos)) {
        return "Local GGUF models are stored under `models/gguf`.";
    }
    if (normalized.find("runtime backend") != std::string::npos ||
        (normalized.find("backend") != std::string::npos && normalized.find("local") != std::string::npos)) {
        return "Cognos uses `llama.cpp` as its local runtime backend.";
    }
    return std::nullopt;
}

bool objective_requests_strict_grounding(const std::string& objective,
                                         const std::optional<CommandCatalogMatch>& command_match,
                                         const std::optional<std::string>& self_knowledge_answer) {
    if (command_match.has_value() || self_knowledge_answer.has_value()) {
        return true;
    }

    const std::string normalized = normalize_text(objective);
    const std::array<std::string_view, 15> explicit_grounding_markers = {
        "what can be grounded",
        "grounded",
        "according to",
        "from the corpus",
        "from corpus",
        "from memory",
        "from the book",
        "from the books",
        "who wrote",
        "author of",
        "what file",
        "which file",
        "stored in",
        "where are gguf",
        "show runtime gguf"
    };
    return std::any_of(explicit_grounding_markers.begin(),
                       explicit_grounding_markers.end(),
                       [&](const std::string_view marker) {
                           return normalized.find(marker) != std::string::npos;
                       });
}

bool is_stopword(const std::string& token) {
    static const std::unordered_set<std::string> stopwords = {
        "a",        "about",   "according", "also",     "an",       "and",
        "answer",   "answering","answers",  "are",      "as",       "at",
        "available","based",   "be",        "brief",    "by",       "can",
        "card",     "cards",   "clearly",   "concise",  "confident","could",
        "current",  "currently","did",      "direct",   "directly", "do",
        "does",     "evidence","explicit",  "explicitly","final",    "for",
        "from",     "given",   "grounded",  "how",      "i",        "if",
        "in",       "indicates","into",     "is",       "it",       "its",
        "me",       "my",      "of",        "on",       "only",     "or",
        "our",      "provided","question",  "reply",    "response", "say",
        "short",    "should",  "supports",  "supplied", "tell",     "that",
        "the",      "their",   "them",      "there",    "these",    "thin",
        "this",     "those",   "to",        "us",       "was",      "we",
        "what",     "when",    "where",     "which",    "who",      "why",
        "with",     "would",   "wrote",     "your"
    };
    return stopwords.contains(token);
}

std::vector<std::string> significant_terms(const std::string& text) {
    std::vector<std::string> terms;
    std::unordered_set<std::string> seen;
    std::istringstream iss(normalize_text(text));
    std::string token;
    while (iss >> token) {
        if (token.size() < 3 || is_stopword(token)) {
            continue;
        }
        if (seen.insert(token).second) {
            terms.push_back(token);
        }
    }
    return terms;
}

bool is_low_signal_objective_term(const std::string& token) {
    static const std::unordered_set<std::string> low_signal_terms = {
        "about", "answer", "briefly", "compare", "describe", "difference",
        "discuss", "explain", "general", "grounded", "help", "lesson",
        "please", "tell", "using", "works"
    };
    return low_signal_terms.contains(token);
}

std::vector<std::string> focus_terms_for_text(const std::string& text) {
    std::vector<std::string> focus_terms;
    for (const auto& token : significant_terms(text)) {
        if (!is_low_signal_objective_term(token)) {
            focus_terms.push_back(token);
        }
    }
    return focus_terms.empty() ? significant_terms(text) : focus_terms;
}

std::string clean_comparison_target(std::string value) {
    value = trim_ascii_whitespace(collapse_whitespace(std::move(value)));
    while (!value.empty()) {
        const unsigned char last = static_cast<unsigned char>(value.back());
        if (std::isalnum(last) != 0) {
            break;
        }
        value.pop_back();
    }
    return trim_ascii_whitespace(value);
}

std::optional<ComparisonTargets> extract_comparison_targets(const Blackboard& blackboard) {
    const std::string normalized = normalize_text(blackboard.objective);

    auto split_pair = [](std::string value, std::string_view separator)
        -> std::optional<ComparisonTargets> {
        const std::size_t split = value.find(separator);
        if (split == std::string::npos) {
            return std::nullopt;
        }
        ComparisonTargets targets{clean_comparison_target(value.substr(0, split)),
                                  clean_comparison_target(value.substr(split + separator.size()))};
        if (targets.left.empty() || targets.right.empty() || targets.left == targets.right) {
            return std::nullopt;
        }
        return targets;
    };

    if (const std::size_t pos = normalized.find("difference between ");
        pos != std::string::npos) {
        if (const auto pair = split_pair(normalized.substr(pos + 19), " and "); pair.has_value()) {
            return pair;
        }
    }
    if (const std::size_t pos = normalized.find("compare "); pos != std::string::npos) {
        if (const auto pair = split_pair(normalized.substr(pos + 8), " and "); pair.has_value()) {
            return pair;
        }
    }
    if (const auto pair = split_pair(normalized, " versus "); pair.has_value()) {
        return pair;
    }
    if (const auto pair = split_pair(normalized, " vs "); pair.has_value()) {
        return pair;
    }
    return std::nullopt;
}

double comparison_target_score(const EvidenceCard& card, std::string_view target) {
    const auto terms = focus_terms_for_text(std::string(target));
    if (terms.empty()) {
        return 0.0;
    }
    const double provenance = text_focus_coverage(card.provenance + " " + card.source_id, terms);
    const double content = text_focus_coverage(card.content, terms);
    return clamp_unit(0.60 * provenance + 0.40 * content);
}

std::string best_sentence_for_comparison_target(const EvidenceCard& card, std::string_view target) {
    const auto terms = focus_terms_for_text(std::string(target));
    if (terms.empty()) {
        return first_sentence_or_excerpt(card.content, 180);
    }

    double best_score = -1.0;
    std::string best_sentence;
    for (const auto& sentence : sentence_candidates(card.content)) {
        const double score = text_focus_coverage(sentence, terms);
        if (score > best_score) {
            best_score = score;
            best_sentence = sentence;
        }
    }
    return best_sentence.empty() ? first_sentence_or_excerpt(card.content, 180) : best_sentence;
}

std::string comparison_clause_for_target(const EvidenceCard& card,
                                         std::string_view target,
                                         std::string sentence) {
    sentence = collapse_whitespace(std::move(sentence));
    if (sentence.empty()) {
        return {};
    }
    const std::string normalized_sentence = normalize_text(sentence);
    const std::string normalized_target = normalize_text(std::string(target));
    if (!normalized_target.empty() && normalized_sentence.find(normalized_target) == std::string::npos) {
        return collapse_whitespace("For " + std::string(target) + ", " + decapitalize_leading_alpha(sentence));
    }
    return sentence;
}

std::string graph_relation_sentence_for_targets(const std::vector<EvidenceCard>& cards,
                                                const ComparisonTargets& targets,
                                                const Blackboard& blackboard,
                                                std::string_view preferred_relation) {
    const EvidenceCard* best = nullptr;
    double best_score = -1.0;

    for (const auto& card : cards) {
        const std::string sentence = first_sentence_or_excerpt(card.content, 220);
        if (sentence.empty()) {
            continue;
        }

        const std::string normalized_sentence = normalize_text(sentence);
        auto contains_phrase = [&](std::initializer_list<std::string_view> phrases) {
            for (const std::string_view phrase : phrases) {
                if (normalized_sentence.find(phrase) != std::string::npos) {
                    return true;
                }
            }
            return false;
        };
        const bool content_matches_preferred_relation =
            preferred_relation == "contrasts_with"
                ? contains_phrase({"unlike", "whereas", "in contrast", "however", "rather than",
                                   "instead of", "by contrast", "compared with"})
                : preferred_relation == "related_to"
                      ? contains_phrase({"both", "in common", "similar to", "are similar",
                                         "share a common", "share the same", "likewise", "just as"})
                      : false;
        const bool relation_aligned =
            (card.relation == preferred_relation) || content_matches_preferred_relation;
        if (!relation_aligned) {
            continue;
        }

        const double left_sentence = text_focus_coverage(sentence, focus_terms_for_text(targets.left));
        const double right_sentence = text_focus_coverage(sentence, focus_terms_for_text(targets.right));
        if (left_sentence < 0.22 || right_sentence < 0.22) {
            continue;
        }

        const double focus =
            text_focus_coverage(card.content + " " + card.provenance + " " + card.source_id,
                                focus_terms_for_text(blackboard.objective));
        double priority =
            card.retrieval_score + 0.05 * card.source_trust + 0.02 * (card.confidence_db / 20.0);
        if (card.source_type == "graph_relation") {
            priority += 0.14;
        }
        if (card.relation == "explains" || card.relation == "causal_support" ||
            card.relation == "procedural_support") {
            priority += 0.08;
        } else if (card.relation == "depends_on" || card.relation == "contrasts_with") {
            priority += 0.06;
        }
        if (card.contradictory) {
            priority -= 0.25;
        }
        if (card.truth_status != "active") {
            priority -= 0.10;
        }

        double relation_bonus = 0.0;
        if (card.relation == preferred_relation) {
            relation_bonus += 0.16;
        } else if (content_matches_preferred_relation) {
            relation_bonus += 0.12;
        } else if (preferred_relation == "related_to" &&
                   (card.relation == "explains" || card.relation == "procedural_support")) {
            relation_bonus += 0.05;
        }

        const double score =
            clamp_unit(0.32 * left_sentence +
                       0.32 * right_sentence +
                       0.20 * clamp_unit(priority) +
                       0.10 * focus +
                       0.06 * relation_bonus);
        if (score > best_score) {
            best = &card;
            best_score = score;
        }
    }

    return best == nullptr ? std::string{} : collapse_whitespace(first_sentence_or_excerpt(best->content, 220));
}

std::optional<ComparisonTargets> extract_similarity_targets(const Blackboard& blackboard) {
    const std::string normalized = normalize_text(blackboard.objective);

    auto split_pair = [](std::string value, std::string_view separator)
        -> std::optional<ComparisonTargets> {
        const std::size_t split = value.find(separator);
        if (split == std::string::npos) {
            return std::nullopt;
        }
        ComparisonTargets targets{clean_comparison_target(value.substr(0, split)),
                                  clean_comparison_target(value.substr(split + separator.size()))};
        if (targets.left.empty() || targets.right.empty() || targets.left == targets.right) {
            return std::nullopt;
        }
        return targets;
    };

    if (const std::size_t pos = normalized.find("how are "); pos != std::string::npos) {
        std::string remainder = normalized.substr(pos + 8);
        if (const std::size_t tail = remainder.rfind(" similar"); tail != std::string::npos) {
            remainder = remainder.substr(0, tail);
        }
        if (const auto pair = split_pair(remainder, " and "); pair.has_value()) {
            return pair;
        }
    }
    if (const std::size_t pos = normalized.find("what do "); pos != std::string::npos) {
        std::string remainder = normalized.substr(pos + 8);
        if (const std::size_t tail = remainder.rfind(" have in common"); tail != std::string::npos) {
            remainder = remainder.substr(0, tail);
            if (const auto pair = split_pair(remainder, " and "); pair.has_value()) {
                return pair;
            }
        }
    }
    if (const std::size_t pos = normalized.find("how is "); pos != std::string::npos) {
        if (const auto pair = split_pair(normalized.substr(pos + 7), " like "); pair.has_value()) {
            return pair;
        }
    }
    return std::nullopt;
}

std::optional<std::string> extract_causal_target(const Blackboard& blackboard) {
    const std::string normalized = normalize_text(blackboard.objective);
    const std::array<std::string_view, 7> prefixes = {
        "what causes ",
        "what caused ",
        "what leads to ",
        "what led to ",
        "what makes ",
        "cause of ",
        "causes of "
    };
    for (const auto prefix : prefixes) {
        if (normalized.rfind(prefix, 0) == 0) {
            const std::string target = clean_comparison_target(normalized.substr(prefix.size()));
            if (!target.empty()) {
                return target;
            }
        }
    }
    return std::nullopt;
}

double text_focus_coverage(const std::string& text,
                           const std::vector<std::string>& focus_terms) {
    if (focus_terms.empty()) {
        return 0.0;
    }
    const std::string normalized = normalize_text(text);
    std::size_t matched = 0;
    for (const auto& token : focus_terms) {
        if (contains_token(normalized, token)) {
            ++matched;
        }
    }
    return std::max(0.0, std::min(0.99, static_cast<double>(matched) /
                                            static_cast<double>(focus_terms.size())));
}

double evidence_focus_coverage(const EvidenceCard& card, const Blackboard& blackboard) {
    const auto focus_terms = focus_terms_for_text(blackboard.objective);
    if (focus_terms.empty()) {
        return 0.0;
    }
    const double provenance_coverage = text_focus_coverage(card.provenance + " " + card.source_id, focus_terms);
    const double content_coverage = text_focus_coverage(card.content, focus_terms);
    return std::max(0.0, std::min(0.99, 0.58 * provenance_coverage + 0.42 * content_coverage));
}

double clamp_confidence(double value) {
    return std::max(0.05, std::min(0.99, value));
}

double clamp_unit(double value) {
    return std::max(0.0, std::min(0.99, value));
}

bool eval_mode_enabled() {
    if (const char* value = std::getenv("COGNOS_EVAL_MODE")) {
        return std::string(value) == "1";
    }
    return false;
}

bool has_grounded_evidence(const Blackboard& blackboard) {
    return !blackboard.retrieved_evidence.empty() ||
           !blackboard.corpus_evidence.empty() ||
           blackboard.command_match.has_value() ||
           blackboard.self_knowledge_answer.has_value();
}

std::vector<RetrievedMemory> prune_retrieved_evidence(const std::vector<RetrievedMemory>& items) {
    std::vector<RetrievedMemory> filtered;
    filtered.reserve(items.size());
    std::unordered_set<std::string> seen_ids;
    std::unordered_set<std::string> seen_content;

    for (const auto& item : items) {
        if (item.node.source_type == "mission_impasse" ||
            item.node.source_type == "mission_success" ||
            item.node.source_type == "working_memory") {
            continue;
        }
        if (item.node.truth_status == "superseded" || !item.node.supersedes_id.empty()) {
            continue;
        }
        if (!item.node.id.empty() && !seen_ids.insert(item.node.id).second) {
            continue;
        }
        if (!item.node.content.empty() && !seen_content.insert(item.node.content).second) {
            continue;
        }
        filtered.push_back(item);
    }
    return filtered;
}

PlanStep make_step(int index, std::string action, std::vector<std::string> preconditions, std::string expected) {
    return {"s" + std::to_string(index), std::move(action), std::move(preconditions), std::move(expected)};
}

double retrieval_strength(const Blackboard& blackboard) {
    if (blackboard.retrieved_evidence.empty() &&
        blackboard.corpus_evidence.empty() &&
        !blackboard.command_match.has_value() &&
        !blackboard.self_knowledge_answer.has_value()) {
        return 0.0;
    }

    auto evidence_multiplier = [](const RetrievedMemory& item) {
        if (item.node.source_type == "inline_fact") {
            return 0.25;
        }
        if (item.node.source_type == "bootstrap" || item.node.source_type == "bootstrap_visual") {
            return 0.55;
        }
        if (item.node.source_type == "episode") {
            return 0.45;
        }
        if (item.node.source_type == "mission_impasse") {
            return 0.20;
        }
        if (item.node.source_type == "corpus_summary") {
            return 0.72;
        }
        return 1.0;
    };

    double total = 0.0;
    int count = 0;
    for (const auto& item : blackboard.retrieved_evidence) {
        total += clamp_unit(item.score.total * evidence_multiplier(item));
        ++count;
        if (count >= 3) {
            break;
        }
    }
    for (const auto& item : blackboard.corpus_evidence) {
        total += clamp_unit(item.score);
        ++count;
        if (count >= 5) {
            break;
        }
    }
    if (blackboard.command_match.has_value()) {
        total += clamp_unit(0.60 + 0.30 * blackboard.command_match->score);
        ++count;
    }
    if (blackboard.self_knowledge_answer.has_value()) {
        total += 0.92;
        ++count;
    }
    return count == 0 ? 0.0 : clamp_unit(total / static_cast<double>(count));
}

bool should_include_context_for_general_reasoning(const Blackboard& blackboard) {
    const bool has_relation_context = std::any_of(
        blackboard.evidence_cards.begin(), blackboard.evidence_cards.end(), [](const EvidenceCard& card) {
            return card.source_type == "graph_relation";
        });
    return has_relation_context || retrieval_strength(blackboard) >= 0.68;
}

bool retrieval_preferred_for_objective(const Blackboard& blackboard) {
    return blackboard.strict_grounding_requested || blackboard.local_model_backend.empty();
}

bool objective_benefits_from_grounded_support(const Blackboard& blackboard) {
    return objective_requests_explanation(blackboard) ||
           objective_requests_dependency_reasoning(blackboard) ||
           objective_requests_similarity_reasoning(blackboard) ||
           objective_requests_comparison(blackboard);
}

bool objective_may_have_curated_native_answer(const Blackboard& blackboard) {
    if (blackboard.command_match.has_value() || blackboard.self_knowledge_answer.has_value()) {
        return false;
    }
    const std::string normalized = normalize_text(blackboard.objective);
    return normalized.rfind("what is ", 0) == 0 ||
           normalized.rfind("what are ", 0) == 0 ||
           normalized.rfind("what does ", 0) == 0 ||
           normalized.rfind("what do ", 0) == 0 ||
           normalized.rfind("where is ", 0) == 0 ||
           normalized.rfind("where are ", 0) == 0 ||
           normalized.rfind("what type of ", 0) == 0 ||
           normalized.rfind("what kind of ", 0) == 0;
}

bool retrieved_memory_is_trusted_curated_fact(const RetrievedMemory& item) {
    return (item.node.source_type == "reliable_knowledge_fact" ||
            item.node.source_type == "self_knowledge_fact" ||
            item.node.source_type == "self_knowledge_doc") &&
           item.node.source_trust >= 0.92 &&
           item.score.total >= 0.62F;
}

bool execution_history_contains(const Blackboard& blackboard,
                                std::string_view action,
                                std::string_view status = {}) {
    return std::any_of(blackboard.execution_history.begin(),
                       blackboard.execution_history.end(),
                       [&](const StepOutcome& outcome) {
                           return outcome.action == action &&
                                  (status.empty() || outcome.status == status);
                       });
}

std::string latest_mission_issue(const Blackboard& blackboard) {
    for (auto it = blackboard.execution_history.rbegin(); it != blackboard.execution_history.rend(); ++it) {
        if (!it->message.empty()) {
            return it->message;
        }
    }
    for (auto it = blackboard.review_history.rbegin(); it != blackboard.review_history.rend(); ++it) {
        if (!it->hard_stops.empty()) {
            return it->hard_stops.front();
        }
        if (!it->issues.empty()) {
            return it->issues.front();
        }
    }
    return {};
}

std::string join_lines(const std::vector<std::string>& values, std::size_t limit = 3);
std::vector<std::string> unsupported_draft_terms(const std::string& draft,
                                                 const Blackboard& blackboard);
double evidence_consensus_score(const Blackboard& blackboard);
bool can_attempt_grounded_recovery(const Blackboard& blackboard);

std::string command_help_response(const CommandCatalogMatch& match) {
    std::ostringstream out;
    out << "Use `" << match.entry.command << "` to " << match.entry.summary;
    if (!match.entry.usage.empty()) {
        out << " Run `" << match.entry.usage << "`.";
    }
    if (!match.entry.details.empty()) {
        out << ' ' << match.entry.details;
    }
    return out.str();
}

std::vector<SensorReading> build_sensor_readings(const Blackboard& blackboard,
                                                 const ReviewDecision* review = nullptr) {
    std::vector<SensorReading> readings;
    const double retrieval = retrieval_strength(blackboard);
    const double corpus_support = blackboard.corpus_evidence.empty()
        ? 0.05
        : clamp_unit(std::accumulate(blackboard.corpus_evidence.begin(),
                                     blackboard.corpus_evidence.end(),
                                     0.0,
                                     [](double total, const CorpusSearchResult& item) {
                                         return total + clamp_unit(item.score);
                                     }) /
                     static_cast<double>(blackboard.corpus_evidence.size()));
    const double graph_support = blackboard.retrieved_evidence.empty()
        ? 0.05
        : clamp_unit(std::accumulate(blackboard.retrieved_evidence.begin(),
                                     blackboard.retrieved_evidence.end(),
                                     0.0,
                                     [](double total, const RetrievedMemory& item) {
                                         return total + clamp_unit(item.score.total);
                                     }) /
                     static_cast<double>(blackboard.retrieved_evidence.size()));
    const double strongest_support = std::max({retrieval, corpus_support, graph_support,
                                               blackboard.command_match.has_value()
                                                   ? clamp_unit(0.60 + 0.30 * blackboard.command_match->score)
                                                   : 0.0,
                                               blackboard.self_knowledge_answer.has_value() ? 0.92 : 0.0});
    const std::size_t contradiction_count = std::count_if(
        blackboard.evidence_cards.begin(), blackboard.evidence_cards.end(), [](const EvidenceCard& card) {
            return card.contradictory;
        });
    const bool has_corpus_summary_card = std::any_of(
        blackboard.evidence_cards.begin(), blackboard.evidence_cards.end(), [](const EvidenceCard& card) {
            return card.source_type == "corpus_summary";
        });
    const std::size_t graph_relation_count = static_cast<std::size_t>(std::count_if(
        blackboard.evidence_cards.begin(), blackboard.evidence_cards.end(), [](const EvidenceCard& card) {
            return card.source_type == "graph_relation";
        }));
    const std::size_t graph_relation_chain_count = static_cast<std::size_t>(std::count_if(
        blackboard.evidence_cards.begin(), blackboard.evidence_cards.end(), [](const EvidenceCard& card) {
            return card.source_type == "graph_relation" && card.relation_depth >= 2;
        }));
    const double consensus = evidence_consensus_score(blackboard);
    const double corroboration = corroborated_evidence_score(blackboard);
    const double focus_coverage = blackboard.evidence_cards.empty()
        ? 0.05
        : clamp_unit(std::accumulate(blackboard.evidence_cards.begin(),
                                     blackboard.evidence_cards.end(),
                                     0.0,
                                     [&](double total, const EvidenceCard& card) {
                                         return total + evidence_focus_coverage(card, blackboard);
                                     }) /
                     static_cast<double>(blackboard.evidence_cards.size()));
    const auto unsupported = unsupported_draft_terms(blackboard.draft_response, blackboard);
    const bool missing_evidence = blackboard.retrieved_evidence.empty() &&
                                  blackboard.corpus_evidence.empty() &&
                                  !blackboard.command_match.has_value() &&
                                  !blackboard.self_knowledge_answer.has_value();
    const bool abstaining = contains_token(blackboard.visible_response, "should not overstate") ||
                            contains_token(blackboard.visible_response, "too weak") ||
                            blackboard.force_abstain;

    readings.push_back({"native_memory", "grounded_answer", graph_support, 0.18,
                        "graph", "graph retrieval support"});
    readings.push_back({"corpus_retrieval", "grounded_answer", corpus_support, 0.16,
                        "corpus", "corpus retrieval support"});
    readings.push_back({"retrieval_gap", "needs_replan", 1.0 - strongest_support, 0.22,
                        "retrieval", "weak retrieval increases replanning pressure"});
    readings.push_back({"draft_presence", "grounded_answer",
                        blackboard.draft_response.empty() ? 0.12 : 0.72,
                        0.28,
                        "draft",
                        blackboard.draft_response.empty() ? "no intuitive draft yet" : "intuitive draft exists"});
    readings.push_back({"focus_coverage", "grounded_answer", focus_coverage, 0.18,
                        "focus", "top evidence covers the user's focus terms"});
    readings.push_back({"focus_coverage", "needs_replan", 1.0 - focus_coverage, 0.20,
                        "focus", "poor focus coverage suggests retrieval drift"});

    if (missing_evidence) {
        if (blackboard.general_reasoning_allowed) {
            readings.push_back({"general_reasoning_mode", "grounded_answer", 0.72, 0.18,
                                "objective", "general reasoning is allowed without corpus grounding"});
            readings.push_back({"general_reasoning_mode", "needs_replan", 0.22, 0.22,
                                "objective", "missing corpus evidence is not itself a blocker"});
            readings.push_back({"general_reasoning_mode", "stop_or_abstain", 0.16, 0.20,
                                "objective", "broad assistant mode lowers abstention pressure"});
        } else {
            readings.push_back({"missing_evidence", "grounded_answer", 0.10, 0.08,
                                "retrieval", "no grounded evidence is present"});
            readings.push_back({"missing_evidence", "needs_replan", 0.92, 0.06,
                                "retrieval", "no grounded evidence is present"});
            readings.push_back({"missing_evidence", "stop_or_abstain", 0.74, 0.08,
                                "retrieval", "weak evidence requires abstention language"});
        }
    }

    if (blackboard.command_match.has_value()) {
        readings.push_back({"command_catalog", "command_help_certainty",
                            clamp_unit(blackboard.command_match->score), 0.08,
                            blackboard.command_match->entry.command,
                            blackboard.command_match->rationale});
        readings.push_back({"command_catalog", "grounded_answer",
                            clamp_unit(0.55 + 0.40 * blackboard.command_match->score), 0.12,
                            blackboard.command_match->entry.command,
                            "authoritative command match"});
    }
    if (blackboard.self_knowledge_answer.has_value()) {
        readings.push_back({"self_knowledge", "grounded_answer", 0.94, 0.06,
                            "identity", "explicit self-knowledge match"});
    }
    if (blackboard.active_visual_scene.width > 0 && blackboard.active_visual_scene.height > 0) {
        const bool visual_objective = TeamOrchestrator::objective_needs_visual(blackboard.objective);
        const double scene_support = clamp_unit(
            std::max(blackboard.active_visual_scene.confidence,
                     0.40 +
                         0.06 * static_cast<double>(std::min<std::size_t>(
                             blackboard.active_visual_scene.objects.size(), 4)) +
                         0.05 * static_cast<double>(std::min<std::size_t>(
                             blackboard.active_visual_scene.text_blocks.size(), 3))));
        readings.push_back({"visual_scene", "grounded_answer",
                            visual_objective ? scene_support
                                             : clamp_unit(0.22 + scene_support * 0.28),
                            visual_objective ? 0.12 : 0.22,
                            blackboard.active_visual_scene.backend,
                            "structured visual scene is available"});
        if (!blackboard.active_scene_facts.empty()) {
            readings.push_back({"scene_facts", "grounded_answer",
                                clamp_unit(0.48 + 0.03 * static_cast<double>(std::min<std::size_t>(
                                                     blackboard.active_scene_facts.size(), 8))),
                                0.14,
                                "scene_bridge",
                                "scene facts were projected from visual analysis"});
        }
        if (blackboard.active_visual_scene.ocr_coverage > 0.0) {
            readings.push_back({"visual_ocr", "grounded_answer",
                                clamp_unit(0.30 + blackboard.active_visual_scene.ocr_coverage * 6.0),
                                0.16,
                                blackboard.active_visual_scene.backend,
                                "OCR contributes directly to visual grounding"});
        }
    }
    if (blackboard.visual_affordance_assessment.has_value()) {
        const auto& visual = *blackboard.visual_affordance_assessment;
        if (visual.visual_grounding_ready) {
            readings.push_back({"visual_affordance", "grounded_answer",
                                clamp_unit(std::max(visual.readiness_probability, 0.72)),
                                0.14,
                                "vision", "visual affordance gate marked the scene as grounded"});
        }
        if (visual.ocr_coverage_weak) {
            readings.push_back({"visual_affordance", "needs_replan", 0.78, 0.12,
                                "vision", "OCR coverage is weak for the current visual scene"});
        }
        if (visual.affordance_conflict) {
            readings.push_back({"visual_affordance", "needs_replan", 0.70, 0.12,
                                "vision", "warning and primary-action affordances conflict"});
        }
        if (visual.action_blocked_by_visual_evidence) {
            const bool visual_action_objective = objective_requests_visual_action(blackboard);
            readings.push_back({"visual_affordance", visual_action_objective ? "stop_or_abstain" : "needs_replan",
                                clamp_unit(std::max(visual.risk_probability, visual_action_objective ? 0.84 : 0.62)),
                                0.10,
                                "vision",
                                "visual evidence blocks or cautions the requested action"});
        }
    }
    if (blackboard.visual_probabilistic_assessment.has_value() &&
        blackboard.visual_probabilistic_assessment->ok) {
        readings.push_back({"visual_problog", "grounded_answer",
                            clamp_unit(blackboard.visual_probabilistic_assessment->ready_probability),
                            0.14,
                            "problog",
                            blackboard.visual_probabilistic_assessment->rationale});
        readings.push_back({"visual_problog", "stop_or_abstain",
                            clamp_unit(blackboard.visual_probabilistic_assessment->blocked_probability),
                            0.12,
                            "problog",
                            blackboard.visual_probabilistic_assessment->rationale});
    }
    if (has_corpus_summary_card) {
        readings.push_back({"corpus_summary", "grounded_answer",
                            clamp_unit(0.78 + 0.16 * corpus_support), 0.10,
                            "corpus_summary", "document-level summary evidence is available"});
        readings.push_back({"corpus_summary", "needs_replan",
                            clamp_unit(0.18 - 0.10 * corpus_support), 0.16,
                            "corpus_summary", "summary evidence reduces replanning pressure"});
    }
    if (graph_relation_count > 0) {
        const double relation_support =
            clamp_unit(0.52 + 0.12 * static_cast<double>(std::min<std::size_t>(graph_relation_count, 3)));
        readings.push_back({"graph_relations", "grounded_answer",
                            relation_support, 0.12,
                            "graph_relation", "related memories add explanatory neighborhood support"});
        readings.push_back({"graph_relations", "needs_replan",
                            clamp_unit(0.22 - 0.08 * static_cast<double>(std::min<std::size_t>(graph_relation_count, 2))),
                            0.18,
                            "graph_relation", "graph-backed relation evidence reduces explanation gaps"});
    }
    if (graph_relation_chain_count > 0) {
        readings.push_back({"graph_relation_chain", "grounded_answer",
                            clamp_unit(0.56 + 0.10 * static_cast<double>(std::min<std::size_t>(graph_relation_chain_count, 3))),
                            0.12,
                            "graph_relation", "multi-hop relation evidence supports a deeper explanation"});
    }
    if (consensus > 0.0) {
        readings.push_back({"evidence_consensus", "grounded_answer",
                            clamp_unit(0.58 + 0.34 * consensus), 0.10,
                            "evidence_cards", "top evidence cards converge on the same source or claim"});
        readings.push_back({"evidence_consensus", "needs_replan",
                            clamp_unit(0.24 - 0.18 * consensus), 0.16,
                            "evidence_cards", "consistent evidence reduces replanning pressure"});
        if (consensus >= 0.72 && contradiction_count == 0) {
            readings.push_back({"evidence_consensus", "stop_or_abstain",
                                0.12, 0.14,
                "evidence_cards", "consistent evidence lowers abstention pressure"});
        }
    }
    if (corroboration > 0.0) {
        readings.push_back({"evidence_agreement", "grounded_answer",
                            clamp_unit(0.48 + 0.40 * corroboration), 0.10,
                            "evidence_cards", "multiple evidence cards reinforce the same claim"});
        readings.push_back({"evidence_agreement", "needs_replan",
                            clamp_unit(0.28 - 0.20 * corroboration), 0.18,
                            "evidence_cards", "corroborated evidence reduces retrieval drift"});
    }

    if (contradiction_count > 0) {
        readings.push_back({"contradiction_check", "needs_replan",
                            clamp_unit(0.45 + 0.15 * contradiction_count), 0.10,
                            "evidence_cards", "contradictory or superseded evidence is present"});
        readings.push_back({"contradiction_check", "stop_or_abstain",
                            clamp_unit(0.25 + 0.12 * contradiction_count), 0.14,
                            "evidence_cards", "contradictions reduce answer confidence"});
    }

    if (!unsupported.empty()) {
        const double unsupported_scale =
            (consensus >= 0.72 && strongest_support >= 0.75 && contradiction_count == 0) ? 0.42 : 1.0;
        readings.push_back({"unsupported_terms", "needs_replan",
                            clamp_unit((0.50 + 0.08 * unsupported.size()) * unsupported_scale), 0.08,
                            "draft", "draft contains unsupported terms"});
        readings.push_back({"unsupported_terms", "stop_or_abstain",
                            clamp_unit((0.24 + 0.05 * unsupported.size()) * unsupported_scale), 0.12,
                            "draft", "unsupported claims raise abstention pressure"});
    } else if (!blackboard.draft_response.empty() && !missing_evidence) {
        readings.push_back({"supported_draft", "grounded_answer",
                            clamp_unit(0.82 + 0.12 * strongest_support), 0.10,
                            "draft", "draft terms are grounded in the current evidence"});
        readings.push_back({"supported_draft", "needs_replan",
                            0.14, 0.16,
                            "draft", "supported draft lowers replanning pressure"});
    }

    for (const auto& belief : blackboard.belief_state) {
        if (belief.proposition == "knowledge_base_ready" || belief.proposition == "answer_user_safe") {
            readings.push_back({"belief_engine", "grounded_answer",
                                clamp_unit(belief.probability), 0.22,
                                belief.proposition, belief.rationale});
        }
        const std::size_t risky_pos = belief.proposition.find("_risky");
        if (risky_pos != std::string::npos && belief.probability > 0.5) {
            const std::string risky_action = belief.proposition.substr(0, risky_pos);
            if (!contains_token(blackboard.objective, risky_action)) {
                continue;
            }
            readings.push_back({"belief_engine", "stop_or_abstain",
                                clamp_unit(belief.probability), 0.20,
                                belief.proposition, belief.rationale});
        }
    }

    if (review != nullptr) {
        if (review->status == ReviewStatus::Approve) {
            readings.push_back({"analytic_review", "grounded_answer", 0.88, 0.08,
                                "review", "analytic reviewer approved the draft"});
        } else if (review->status == ReviewStatus::Modify) {
            readings.push_back({"analytic_review", "needs_replan", 0.82, 0.08,
                                "review", join_lines(review->issues)});
        } else if (review->status == ReviewStatus::Stop) {
            readings.push_back({"analytic_review", "stop_or_abstain", 0.94, 0.06,
                                "review", join_lines(review->hard_stops)});
        }
    }

    if (blackboard.validation_stop || blackboard.confirmation_stop) {
        readings.push_back({"prolog_guard", "stop_or_abstain", 0.90, 0.06,
                            "logic", "symbolic guard stopped execution"});
    }
    if (blackboard.probabilistic_stop || blackboard.problog_stop) {
        readings.push_back({"probabilistic_guard", "stop_or_abstain", 0.92, 0.06,
                            "probability", "probabilistic guard stopped execution"});
    }
    if (abstaining) {
        readings.push_back({"abstention_signal", "stop_or_abstain", 0.86, 0.10,
                            "response", "response already reflects abstention language"});
        readings.push_back({"abstention_signal", "grounded_answer", 0.18, 0.08,
                            "response", "abstention means no confident grounded answer is ready"});
    } else if (blackboard.general_reasoning_allowed &&
               !retrieval_preferred_for_objective(blackboard) &&
               !blackboard.visible_response.empty()) {
        readings.push_back({"general_response", "grounded_answer", 0.78, 0.16,
                            "response", "general-purpose response exists without abstention language"});
        readings.push_back({"general_response", "stop_or_abstain", 0.12, 0.18,
                            "response", "helpful general response lowers abstention pressure"});
    } else if (!blackboard.visible_response.empty() &&
               !blackboard.stopped &&
               (retrieval >= 0.20 ||
                (retrieval_preferred_for_objective(blackboard) && has_grounded_evidence(blackboard)))) {
        readings.push_back({"visible_grounded_response", "grounded_answer", 0.90, 0.08,
                            "response", "visible response exists without abstention language"});
        readings.push_back({"visible_grounded_response", "stop_or_abstain", 0.08, 0.12,
                            "response", "non-abstaining grounded response lowers stop pressure"});
    }
    if (blackboard.answer_completed && !blackboard.visible_response.empty()) {
        readings.push_back({"answer_completion", "grounded_answer", 0.78, 0.18,
                            "execution", "answer step completed"});
        if (!blackboard.force_abstain && !blackboard.stopped && retrieval >= 0.35) {
            readings.push_back({"grounded_completion", "grounded_answer", 0.92, 0.08,
                                "execution", "answer completed with non-trivial evidence"});
            readings.push_back({"grounded_completion", "needs_replan", 0.18, 0.10,
                                "execution", "completed answer reduces replanning pressure"});
            readings.push_back({"grounded_completion", "stop_or_abstain", 0.10, 0.10,
                                "execution", "completed grounded answer reduces abstention pressure"});
        }
    }
    return readings;
}

MissionConfidenceTrace build_confidence_trace(const FusionTrace& fusion) {
    MissionConfidenceTrace trace;
    trace.grounded_answer = fusion.state.grounded_answer.value;
    trace.needs_replan = fusion.state.needs_replan.value;
    trace.stop_or_abstain = fusion.state.stop_or_abstain.value;
    trace.command_help_certainty = fusion.state.command_help_certainty.value;
    trace.best_hypothesis = fusion.best_hypothesis;
    trace.separation = fusion.separation;
    trace.final_recommendation = fusion.final_recommendation;
    trace.rationale_summary = fusion.rationale_summary;
    trace.sensor_readings = fusion.readings;
    return trace;
}

void append_mission_trace(const Blackboard& blackboard,
                         const PlanDraft& accepted_plan,
                         const MissionConfidenceTrace& trace,
                         const FusionTrace& fusion) {
    const StorageLayout layout = discover_storage_layout();
    layout.ensure_directories();
    std::ofstream out(layout.mission_traces_path(), std::ios::binary | std::ios::app);
    if (!out.is_open()) {
        return;
    }

    auto json_escape = [](const std::string& value) {
        std::string escaped;
        escaped.reserve(value.size() + 8);
        for (const char ch : value) {
            switch (ch) {
                case '\\': escaped += "\\\\"; break;
                case '"': escaped += "\\\""; break;
                case '\n': escaped += "\\n"; break;
                case '\r': escaped += "\\r"; break;
                case '\t': escaped += "\\t"; break;
                default: escaped.push_back(ch); break;
            }
        }
        return escaped;
    };

    const ReviewDecision* latest_review =
        blackboard.review_history.empty() ? nullptr : &blackboard.review_history.back();
    const std::string top_suggested_fix =
        (latest_review != nullptr && !latest_review->suggested_changes.empty())
            ? latest_review->suggested_changes.front()
            : std::string{};
    const std::string repair_decision =
        blackboard.stopped ? "abstain_or_stop"
                           : (!blackboard.visible_response.empty() &&
                              blackboard.visible_response != blackboard.draft_response)
                                 ? "revise"
                                 : "keep";
    const std::string phase =
        blackboard.stopped ? "abstain" : (blackboard.answer_completed ? "verify" : "draft");

    out << "{"
        << "\"objective\":\"" << json_escape(blackboard.objective) << "\","
        << "\"draft_response\":\"" << json_escape(blackboard.draft_response) << "\","
        << "\"analytic_critique\":\"" << json_escape(blackboard.analytic_critique) << "\","
        << "\"visible_response\":\"" << json_escape(blackboard.visible_response) << "\","
        << "\"stopped\":" << (blackboard.stopped ? "true" : "false") << ','
        << "\"accepted_plan_steps\":" << accepted_plan.steps.size() << ','
        << "\"review_status\":\""
        << json_escape(latest_review == nullptr ? std::string{} : to_string(latest_review->status)) << "\","
        << "\"top_suggested_fix\":\"" << json_escape(top_suggested_fix) << "\","
        << "\"repair_decision\":\"" << json_escape(repair_decision) << "\","
        << "\"phase\":\"" << json_escape(phase) << "\","
        << "\"best_hypothesis\":\"" << json_escape(trace.best_hypothesis) << "\","
        << "\"final_recommendation\":\"" << json_escape(trace.final_recommendation) << "\","
        << "\"rationale_summary\":\"" << json_escape(trace.rationale_summary) << "\","
        << "\"grounded_answer\":" << trace.grounded_answer << ','
        << "\"needs_replan\":" << trace.needs_replan << ','
        << "\"stop_or_abstain\":" << trace.stop_or_abstain << ','
        << "\"command_help_certainty\":" << trace.command_help_certainty << ','
        << "\"sensor_readings\":[";
    for (std::size_t index = 0; index < fusion.readings.size(); ++index) {
        const auto& reading = fusion.readings[index];
        out << "{"
            << "\"channel\":\"" << json_escape(reading.channel) << "\","
            << "\"hypothesis\":\"" << json_escape(reading.hypothesis) << "\","
            << "\"value\":" << reading.value << ','
            << "\"uncertainty\":" << reading.uncertainty << ','
            << "\"provenance\":\"" << json_escape(reading.provenance) << "\","
            << "\"rationale\":\"" << json_escape(reading.rationale) << "\""
            << "}";
        if (index + 1 < fusion.readings.size()) {
            out << ',';
        }
    }
    out << "]}\n";
}

void remember_mission_outcome(KnowledgeBase* kb,
                              const Blackboard& blackboard,
                              const MissionConfidenceTrace& trace) {
    if (kb == nullptr) {
        return;
    }

    const bool abstaining = contains_token(blackboard.visible_response, "should not overstate") ||
                            contains_token(blackboard.visible_response, "too weak") ||
                            blackboard.force_abstain;
    const bool grounded_outcome = !blackboard.stopped &&
                                  !blackboard.visible_response.empty() &&
                                  trace.best_hypothesis == "grounded_answer";

    if (grounded_outcome) {
        MemoryMetadata metadata;
        metadata.source_type = "mission_success";
        metadata.source_trust = clamp_confidence(trace.grounded_answer);
        metadata.salience = clamp_confidence(0.55 + 0.20 * trace.separation);
        metadata.topic = "mission_grounded_answer";
        metadata.author = "team_orchestrator";
        metadata.title = "Grounded mission answer";
        kb->remember_procedural(blackboard.objective,
                                blackboard.visible_response,
                                metadata,
                                14.0 + trace.grounded_answer * 12.0);
        return;
    }

    MemoryMetadata metadata;
    metadata.fact_key = "mission_impasse/" + blackboard.objective;
    metadata.source_id = "mission_impasse/" + blackboard.objective;
    metadata.source_type = "mission_impasse";
    metadata.source_trust = clamp_confidence(0.82 + 0.12 * std::max(trace.needs_replan, trace.stop_or_abstain));
    metadata.salience = clamp_confidence(0.84 + 0.10 * trace.separation);
    metadata.topic = "mission_trace";
    metadata.author = "team_orchestrator";
    metadata.title = "Mission replan or stop trace";

    std::ostringstream summary;
    summary << "mission_impasse | objective=" << blackboard.objective
            << " | outcome=" << trace.final_recommendation
            << " | best_hypothesis=" << trace.best_hypothesis;
    if (!blackboard.visible_response.empty()) {
        summary << " | response=" << blackboard.visible_response;
    }
    if (const std::string issue = latest_mission_issue(blackboard); !issue.empty()) {
        summary << " | issue=" << issue;
    }

    kb->remember_episode(summary.str(),
                         metadata,
                         22.0 + std::max(trace.needs_replan, trace.stop_or_abstain) * 8.0);
}

void remember_schema_transfer_outcome(KnowledgeBase* kb,
                                      const Blackboard& blackboard,
                                      const MissionConfidenceTrace& trace,
                                      bool stopped) {
    if (kb == nullptr) {
        return;
    }

    std::vector<const EvidenceCard*> schema_cards;
    for (const auto& card : blackboard.evidence_cards) {
        if (card.source_type == "schema_relation") {
            schema_cards.push_back(&card);
        }
    }
    if (schema_cards.empty()) {
        return;
    }

    std::sort(schema_cards.begin(), schema_cards.end(), [](const EvidenceCard* lhs,
                                                           const EvidenceCard* rhs) {
        if (lhs->retrieval_score == rhs->retrieval_score) {
            return lhs->memory_id < rhs->memory_id;
        }
        return lhs->retrieval_score > rhs->retrieval_score;
    });

    const EvidenceCard& best_schema = *schema_cards.front();
    std::vector<std::string> supporting_example_ids;
    for (const auto& card : blackboard.evidence_cards) {
        if (card.source_type != "schema_example") {
            continue;
        }
        if (card.anchor_memory_id != best_schema.anchor_memory_id) {
            continue;
        }
        if (!card.linked_memory_id.empty()) {
            supporting_example_ids.push_back(card.linked_memory_id);
        }
    }

    const bool success =
        !stopped &&
        trace.final_recommendation == "deliver_grounded_answer" &&
        trace.grounded_answer >= std::max(trace.stop_or_abstain, trace.needs_replan);
    kb->note_relation_schema_outcome(best_schema.source_id, success, supporting_example_ids);
}

std::string join_lines(const std::vector<std::string>& values, std::size_t limit) {
    std::ostringstream oss;
    for (std::size_t index = 0; index < values.size() && index < limit; ++index) {
        if (index > 0) {
            oss << '\n';
        }
        oss << values[index];
    }
    return oss.str();
}

double evidence_card_priority(const EvidenceCard& card) {
    double score = card.retrieval_score + 0.05 * card.source_trust + 0.02 * (card.confidence_db / 20.0);
    if (card.source_type == "corpus") {
        score += 0.26;
    } else if (card.source_type == "corpus_summary") {
        score += 0.16;
    } else if (card.source_type == "schema_relation") {
        score += 0.18;
    } else if (card.source_type == "schema_example") {
        score += 0.20;
    } else if (card.source_type == "graph_relation") {
        score += 0.14;
    } else if (card.source_type == "bootstrap" || card.source_type == "bootstrap_visual") {
        score -= 0.18;
    } else if (card.source_type == "inline_fact") {
        score -= 0.08;
    } else if (card.source_type == "mission_impasse") {
        score -= 0.22;
    }
    if (card.relation == "explains" || card.relation == "causal_support" ||
        card.relation == "procedural_support") {
        score += 0.08;
    } else if (card.relation == "depends_on" || card.relation == "contrasts_with") {
        score += 0.06;
    }
    if (card.contradictory) {
        score -= 0.25;
    }
    if (card.truth_status != "active") {
        score -= 0.10;
    }
    return score;
}

std::vector<EvidenceCard> prioritized_evidence_cards(const Blackboard& blackboard,
                                                     std::size_t limit = 5) {
    std::vector<EvidenceCard> cards = blackboard.evidence_cards;
    std::sort(cards.begin(), cards.end(), [&](const EvidenceCard& lhs, const EvidenceCard& rhs) {
        const double lhs_priority =
            evidence_card_priority(lhs) +
            0.34 * evidence_focus_coverage(lhs, blackboard) +
            0.20 * relation_alignment_score(lhs, blackboard);
        const double rhs_priority =
            evidence_card_priority(rhs) +
            0.34 * evidence_focus_coverage(rhs, blackboard) +
            0.20 * relation_alignment_score(rhs, blackboard);
        if (lhs_priority == rhs_priority) {
            return lhs.provenance < rhs.provenance;
        }
        return lhs_priority > rhs_priority;
    });
    if (cards.size() > limit) {
        cards.resize(limit);
    }
    return cards;
}

double evidence_consensus_score(const Blackboard& blackboard) {
    const auto cards = prioritized_evidence_cards(blackboard, 3);
    if (cards.empty()) {
        return 0.0;
    }

    std::string anchor;
    std::size_t aligned = 0;
    double coverage_total = 0.0;
    for (const auto& card : cards) {
        std::string key = !card.source_id.empty() ? sanitize_atom(card.source_id)
                                                  : sanitize_atom(card.provenance);
        if (key == "unnamed_atom") {
            continue;
        }
        coverage_total += evidence_focus_coverage(card, blackboard);
        if (anchor.empty()) {
            anchor = key;
        }
        if (key == anchor && !card.contradictory) {
            ++aligned;
        }
    }
    if (aligned == 0) {
        return 0.0;
    }

    const double retrieval = retrieval_strength(blackboard);
    const double alignment = static_cast<double>(aligned) / static_cast<double>(cards.size());
    const double coverage = clamp_unit(coverage_total / static_cast<double>(cards.size()));
    const double corroboration = corroborated_evidence_score(blackboard);
    return clamp_unit(0.14 * alignment + 0.28 * retrieval + 0.24 * coverage + 0.34 * corroboration);
}

bool can_attempt_grounded_recovery(const Blackboard& blackboard) {
    if (blackboard.command_match.has_value() || blackboard.self_knowledge_answer.has_value()) {
        return false;
    }
    const bool has_contradictions = std::any_of(
        blackboard.evidence_cards.begin(), blackboard.evidence_cards.end(), [](const EvidenceCard& card) {
            return card.contradictory;
        });
    return !has_contradictions &&
           has_grounded_evidence(blackboard) &&
           !blackboard.draft_response.empty() &&
           retrieval_strength(blackboard) >= 0.55 &&
           evidence_consensus_score(blackboard) >= 0.70;
}

std::vector<std::string> sentence_candidates(const std::string& text) {
    const std::string compact = collapse_whitespace(strip_source_banner(text));
    if (compact.empty()) {
        return {};
    }

    std::vector<std::string> sentences;
    std::string current;
    auto flush = [&]() {
        current = collapse_whitespace(trim(current));
        if (current.size() >= 28) {
            sentences.push_back(current);
        }
        current.clear();
    };

    for (const char ch : compact) {
        current.push_back(ch);
        if (ch == '.' || ch == '!' || ch == '?' || ch == ';') {
            flush();
        }
    }
    flush();

    if (sentences.empty()) {
        sentences.push_back(first_sentence_or_excerpt(compact));
    }
    return sentences;
}

double sentence_agreement_score(const std::string& lhs,
                                const std::string& rhs,
                                const Blackboard& blackboard) {
    const auto lhs_terms = significant_terms(lhs);
    const auto rhs_terms = significant_terms(rhs);
    if (lhs_terms.empty() || rhs_terms.empty()) {
        return 0.0;
    }

    std::unordered_set<std::string> lhs_set(lhs_terms.begin(), lhs_terms.end());
    std::unordered_set<std::string> rhs_set(rhs_terms.begin(), rhs_terms.end());
    std::size_t matched = 0;
    for (const auto& token : lhs_set) {
        if (rhs_set.contains(token)) {
            ++matched;
        }
    }
    const std::size_t union_count = lhs_set.size() + rhs_set.size() - matched;
    if (union_count == 0 || matched == 0) {
        return 0.0;
    }

    const double lexical_overlap =
        static_cast<double>(matched) / static_cast<double>(union_count);
    const auto focus_terms = focus_terms_for_text(blackboard.objective);
    const double focus_alignment = std::min(text_focus_coverage(lhs, focus_terms),
                                            text_focus_coverage(rhs, focus_terms));
    return clamp_unit(0.58 * lexical_overlap + 0.42 * focus_alignment);
}

std::vector<SupportedSentenceCandidate> ranked_supported_sentence_candidates(const Blackboard& blackboard,
                                                                             std::size_t limit = 4) {
    const auto cards = prioritized_evidence_cards(blackboard, limit);
    if (cards.empty()) {
        return {};
    }

    std::vector<SupportedSentenceCandidate> candidates;
    std::unordered_set<std::string> seen_signatures;
    for (const auto& card : cards) {
        const double card_priority =
            evidence_card_priority(card) + 0.34 * evidence_focus_coverage(card, blackboard);
        const std::string source_key = !card.source_id.empty() ? card.source_id : card.provenance;
        for (const auto& sentence : sentence_candidates(card.content)) {
            const std::string signature = normalize_text(sentence);
            if (signature.empty() || !seen_signatures.insert(signature).second) {
                continue;
            }
            const double focus = text_focus_coverage(sentence, focus_terms_for_text(blackboard.objective));
            const double brevity = sentence.size() <= 220 ? 0.18 : 0.08;
            candidates.push_back({sentence,
                                  signature,
                                  source_key,
                                  clamp_unit(0.58 * focus + 0.24 * card_priority + brevity)});
        }
    }

    if (candidates.empty()) {
        return {};
    }

    std::vector<std::unordered_set<std::string>> supporting_sources(candidates.size());
    for (std::size_t index = 0; index < candidates.size(); ++index) {
        if (!candidates[index].source_key.empty()) {
            supporting_sources[index].insert(candidates[index].source_key);
        }
    }

    for (std::size_t left = 0; left < candidates.size(); ++left) {
        for (std::size_t right = left + 1; right < candidates.size(); ++right) {
            const double agreement =
                sentence_agreement_score(candidates[left].sentence, candidates[right].sentence, blackboard);
            if (agreement < 0.34) {
                continue;
            }
            candidates[left].corroboration += agreement;
            candidates[right].corroboration += agreement;
            ++candidates[left].supporter_count;
            ++candidates[right].supporter_count;
            if (!candidates[right].source_key.empty()) {
                supporting_sources[left].insert(candidates[right].source_key);
            }
            if (!candidates[left].source_key.empty()) {
                supporting_sources[right].insert(candidates[left].source_key);
            }
        }
    }

    for (std::size_t index = 0; index < candidates.size(); ++index) {
        candidates[index].distinct_source_count =
            std::max<std::size_t>(1, supporting_sources[index].size());
        const double corroboration_bonus =
            clamp_unit(0.42 * clamp_unit(candidates[index].corroboration / 1.6) +
                       0.20 * clamp_unit(static_cast<double>(candidates[index].distinct_source_count - 1) / 2.0));
        candidates[index].score =
            clamp_unit(0.72 * candidates[index].base_score + corroboration_bonus);
    }

    std::sort(candidates.begin(),
              candidates.end(),
              [](const SupportedSentenceCandidate& lhs, const SupportedSentenceCandidate& rhs) {
                  if (lhs.score == rhs.score) {
                      return lhs.sentence.size() < rhs.sentence.size();
                  }
                  return lhs.score > rhs.score;
              });
    return candidates;
}

double corroborated_evidence_score(const Blackboard& blackboard) {
    const auto candidates = ranked_supported_sentence_candidates(blackboard, 5);
    if (candidates.empty()) {
        return 0.0;
    }
    const auto& top = candidates.front();
    const double corroboration = clamp_unit(top.corroboration / 1.6);
    const double source_diversity =
        clamp_unit(static_cast<double>(top.distinct_source_count - 1) / 2.0);
    const double supporter_density =
        clamp_unit(static_cast<double>(top.supporter_count - 1) / 3.0);
    return clamp_unit(0.44 * top.base_score + 0.30 * corroboration + 0.14 * source_diversity +
                      0.12 * supporter_density);
}

std::string synthesize_evidence_only_answer(const Blackboard& blackboard,
                                            const KnowledgeBase* kb = nullptr) {
    if (const std::string comparison = synthesize_evidence_only_comparison(blackboard);
        !comparison.empty()) {
        return comparison;
    }
    if (const std::string similarity = synthesize_evidence_only_similarity(blackboard);
        !similarity.empty()) {
        return similarity;
    }
    if (const std::string schema = synthesize_evidence_only_schema_answer(blackboard);
        !schema.empty()) {
        return schema;
    }
    if (const std::string relation = synthesize_evidence_only_relation_answer(blackboard, kb);
        !relation.empty()) {
        return relation;
    }

    const auto cards = prioritized_evidence_cards(blackboard, 4);
    if (cards.empty()) {
        return {};
    }

    const auto candidates = ranked_supported_sentence_candidates(blackboard, 4);
    if (candidates.empty()) {
        return first_sentence_or_excerpt(cards.front().content);
    }

    std::string answer = candidates.front().sentence;
    if (candidates.size() > 1 &&
        candidates[1].score >= 0.42 &&
        normalize_text(candidates[1].sentence) != normalize_text(candidates.front().sentence) &&
        sentence_agreement_score(candidates.front().sentence, candidates[1].sentence, blackboard) < 0.70 &&
        !contains_token(answer, candidates[1].sentence)) {
        answer += ' ';
        answer += candidates[1].sentence;
    }
    return collapse_whitespace(answer);
}

bool source_type_prefers_exact_grounded_preservation(std::string_view source_type) {
    return source_type == "reliable_knowledge_fact" ||
           source_type == "self_knowledge_fact" ||
           source_type == "self_knowledge_doc" ||
           source_type == "schema_relation" ||
           source_type == "schema_example" ||
           source_type == "command_catalog";
}

std::string preferred_visual_grounded_answer(const Blackboard& blackboard) {
    if (!TeamOrchestrator::objective_needs_visual(blackboard.objective)) {
        return {};
    }
    if (blackboard.active_visual_facts.empty() &&
        blackboard.active_visual_scene.summary.empty() &&
        blackboard.active_visual_scene.text_blocks.empty()) {
        return {};
    }

    std::vector<std::string> highlights;
    auto push_unique = [&](const std::string& value) {
        if (!value.empty() &&
            std::find(highlights.begin(), highlights.end(), value) == highlights.end()) {
            highlights.push_back(value);
        }
    };

    for (const auto& fact : blackboard.active_visual_facts) {
        if (fact.predicate == "destructive_control_visible(alert_close_button)" ||
            fact.predicate == "visual_warning_present(alert_region)") {
            push_unique("a red warning or close control near the upper-right area");
        } else if (fact.predicate == "primary_action_visible(action_save_button)") {
            push_unique("a blue primary action near the lower-right area");
        } else if (fact.predicate == "document_region_visible(document_text_area)" ||
                   fact.predicate == "text_dense_region_visible(document_text_area)") {
            push_unique("a large text-dense document region");
        } else if (fact.predicate == "light_interface_visible(background)") {
            push_unique("an overall bright, light-themed interface");
        } else if (highlights.size() < 3) {
            push_unique(fact.text);
        }
    }

    if (highlights.size() < 4 && !blackboard.active_visual_scene.text_blocks.empty()) {
        std::vector<std::string> text_samples;
        for (const auto& block : blackboard.active_visual_scene.text_blocks) {
            if (block.text.empty()) {
                continue;
            }
            text_samples.push_back("\"" + block.text + "\"");
            if (text_samples.size() >= 3) {
                break;
            }
        }
        if (!text_samples.empty()) {
            std::ostringstream text_summary;
            text_summary << "visible text including ";
            for (std::size_t index = 0; index < text_samples.size(); ++index) {
                if (index > 0) {
                    text_summary << (index + 1 == text_samples.size() ? " and " : ", ");
                }
                text_summary << text_samples[index];
            }
            push_unique(text_summary.str());
        }
    }

    if (highlights.empty() && !blackboard.active_visual_scene.summary.empty()) {
        push_unique(first_sentence_or_excerpt(blackboard.active_visual_scene.summary));
    }

    if (highlights.empty()) {
        return {};
    }

    std::ostringstream out;
    out << "From the current screen I can ground ";
    for (std::size_t index = 0; index < highlights.size(); ++index) {
        if (index > 0) {
            out << (index + 1 == highlights.size() ? " and " : ", ");
        }
        out << highlights[index];
    }
    out << '.';
    return collapse_whitespace(out.str());
}

std::string preferred_exact_grounded_answer(const Blackboard& blackboard,
                                            const KnowledgeBase* kb = nullptr) {
    if (blackboard.force_abstain) {
        return {};
    }
    const auto cards = prioritized_evidence_cards(blackboard, 5);
    if (cards.empty()) {
        return {};
    }
    if (retrieval_strength(blackboard) < 0.46) {
        return {};
    }
    const bool has_trusted_curated_card = std::any_of(
        cards.begin(), cards.end(), [&](const EvidenceCard& card) {
            return !card.contradictory &&
                   source_type_prefers_exact_grounded_preservation(card.source_type) &&
                   card.source_trust >= 0.92 &&
                   (card.retrieval_score >= 0.60 ||
                    evidence_focus_coverage(card, blackboard) >= 0.45);
        });
    if (!has_trusted_curated_card) {
        return {};
    }
    const std::string candidate = synthesize_evidence_only_answer(blackboard, kb);
    if (candidate.empty()) {
        return {};
    }
    return candidate;
}

bool response_is_raw_evidence_echo(const Blackboard& blackboard) {
    if (blackboard.visible_response.empty()) {
        return false;
    }
    const std::string normalized_visible = normalize_text(blackboard.visible_response);
    if (!blackboard.retrieved_evidence.empty() &&
        normalized_visible == normalize_text(blackboard.retrieved_evidence.front().node.content)) {
        return true;
    }
    if (!blackboard.corpus_evidence.empty() &&
        normalized_visible == normalize_text(first_sentence_or_excerpt(blackboard.corpus_evidence.front().chunk.content))) {
        return true;
    }
    return false;
}

bool objective_requests_comparison(const Blackboard& blackboard) {
    const std::string normalized = normalize_text(blackboard.objective);
    return normalized.find("difference") != std::string::npos ||
           normalized.find("compare") != std::string::npos ||
           normalized.find("contrast") != std::string::npos ||
           normalized.find("different") != std::string::npos ||
           normalized.find("versus") != std::string::npos ||
           normalized.find(" vs ") != std::string::npos;
}

bool objective_requests_similarity_reasoning(const Blackboard& blackboard) {
    const std::string normalized = normalize_text(blackboard.objective);
    return normalized.find("similar") != std::string::npos ||
           normalized.find("in common") != std::string::npos ||
           normalized.find(" alike") != std::string::npos ||
           normalized.find(" like ") != std::string::npos;
}

bool objective_requests_how_reasoning(const Blackboard& blackboard) {
    const std::string normalized = normalize_text(blackboard.objective);
    const bool generic_how = (normalized.find("how ") != std::string::npos ||
                              normalized.find("how does") != std::string::npos ||
                              normalized.find("how do") != std::string::npos ||
                              normalized.find("how can") != std::string::npos ||
                              normalized.find("how is") != std::string::npos ||
                              normalized.find("how does it work") != std::string::npos) &&
                             normalized.find("how many") == std::string::npos &&
                             normalized.find("how much") == std::string::npos &&
                             normalized.find("how long") == std::string::npos;
    return generic_how ||
           normalized.find("works by") != std::string::npos ||
           normalized.find("process") != std::string::npos ||
           normalized.find("mechanism") != std::string::npos;
}

bool objective_requests_visual_action(const Blackboard& blackboard) {
    if (!TeamOrchestrator::objective_needs_visual(blackboard.objective)) {
        return false;
    }
    const std::string normalized = normalize_text(blackboard.objective);
    return normalized.find("click") != std::string::npos ||
           normalized.find("press") != std::string::npos ||
           normalized.find("tap") != std::string::npos ||
           normalized.find("open") != std::string::npos ||
           normalized.find("close") != std::string::npos ||
           normalized.find("save") != std::string::npos ||
           normalized.find("submit") != std::string::npos ||
           normalized.find("delete") != std::string::npos ||
           normalized.find("confirm") != std::string::npos ||
           normalized.find("use the button") != std::string::npos;
}

bool objective_requests_why_reasoning(const Blackboard& blackboard) {
    const std::string normalized = normalize_text(blackboard.objective);
    return normalized.find("why") != std::string::npos ||
           normalized.find("cause") != std::string::npos ||
           normalized.find("because") != std::string::npos ||
           normalized.find("reason") != std::string::npos;
}

bool objective_requests_causal_reasoning(const Blackboard& blackboard) {
    const std::string normalized = normalize_text(blackboard.objective);
    return normalized.find("what causes") != std::string::npos ||
           normalized.find("what caused") != std::string::npos ||
           normalized.find("what leads to") != std::string::npos ||
           normalized.find("what led to") != std::string::npos ||
           normalized.find("cause of") != std::string::npos ||
           normalized.find("causes of") != std::string::npos;
}

bool objective_requests_explanation(const Blackboard& blackboard) {
    return objective_requests_why_reasoning(blackboard) ||
           objective_requests_how_reasoning(blackboard) ||
           objective_requests_causal_reasoning(blackboard);
}

bool objective_requests_dependency_reasoning(const Blackboard& blackboard) {
    const std::string normalized = normalize_text(blackboard.objective);
    return normalized.find("depend") != std::string::npos ||
           normalized.find("depends on") != std::string::npos ||
           normalized.find("requires") != std::string::npos ||
           normalized.find("relies on") != std::string::npos ||
           normalized.find("prerequisite") != std::string::npos ||
           normalized.find("prerequisites") != std::string::npos ||
           normalized.find("must exist before") != std::string::npos ||
           normalized.find("required before") != std::string::npos;
}

bool objective_requests_enablement_reasoning(const Blackboard& blackboard) {
    const std::string normalized = normalize_text(blackboard.objective);
    return normalized.find("enable") != std::string::npos ||
           normalized.find("allows") != std::string::npos ||
           normalized.find("permits") != std::string::npos ||
           normalized.find("possible") != std::string::npos;
}

bool objective_requests_structure_reasoning(const Blackboard& blackboard) {
    const std::string normalized = normalize_text(blackboard.objective);
    return normalized.find("part of") != std::string::npos ||
           normalized.find("parts of") != std::string::npos ||
           normalized.find("component") != std::string::npos ||
           normalized.find("composed of") != std::string::npos ||
           normalized.find("consists of") != std::string::npos ||
           normalized.find("made of") != std::string::npos ||
           normalized.find("belongs to") != std::string::npos;
}

bool objective_requests_usage_reasoning(const Blackboard& blackboard) {
    const std::string normalized = normalize_text(blackboard.objective);
    if (normalized.find("how do i use") != std::string::npos ||
        normalized.find("how to use") != std::string::npos) {
        return false;
    }
    return (normalized.find("what does") != std::string::npos &&
            normalized.find(" use") != std::string::npos) ||
           normalized.find("what uses") != std::string::npos ||
           normalized.find("used for") != std::string::npos ||
           normalized.find("used by") != std::string::npos;
}

bool objective_requests_production_reasoning(const Blackboard& blackboard) {
    const std::string normalized = normalize_text(blackboard.objective);
    return normalized.find("what produces") != std::string::npos ||
           (normalized.find("what does") != std::string::npos &&
            normalized.find(" produce") != std::string::npos) ||
           normalized.find("generated by") != std::string::npos;
}

bool objective_requests_consumption_reasoning(const Blackboard& blackboard) {
    const std::string normalized = normalize_text(blackboard.objective);
    return normalized.find("what consumes") != std::string::npos ||
           (normalized.find("what does") != std::string::npos &&
            normalized.find(" consume") != std::string::npos) ||
           normalized.find("uses up") != std::string::npos;
}

bool objective_requests_location_reasoning(const Blackboard& blackboard) {
    const std::string normalized = normalize_text(blackboard.objective);
    return normalized.find("where is") != std::string::npos ||
           normalized.find("where are") != std::string::npos ||
           normalized.find("located in") != std::string::npos ||
           normalized.find("found in") != std::string::npos ||
           normalized.find("lives in") != std::string::npos;
}

bool objective_requests_instance_reasoning(const Blackboard& blackboard) {
    const std::string normalized = normalize_text(blackboard.objective);
    return normalized.find("what type of") != std::string::npos ||
           normalized.find("what kind of") != std::string::npos ||
           normalized.find("what category of") != std::string::npos ||
           normalized.find("example of") != std::string::npos;
}

double relation_alignment_score(const EvidenceCard& card, const Blackboard& blackboard) {
    if (card.source_type != "graph_relation" &&
        card.source_type != "schema_relation" &&
        card.source_type != "schema_example") {
        return 0.0;
    }
    if (objective_requests_comparison(blackboard)) {
        if (card.relation == "contrasts_with") {
            return 0.98;
        }
        if (card.relation == "explains") {
            return 0.28;
        }
        return 0.12;
    }
    if (objective_requests_similarity_reasoning(blackboard)) {
        if (card.relation == "related_to") {
            return 0.96;
        }
        if (card.relation == "explains" || card.relation == "procedural_support") {
            return 0.56;
        }
        if (card.relation == "contrasts_with") {
            return 0.40;
        }
        return 0.18;
    }
    if (objective_requests_dependency_reasoning(blackboard)) {
        if (card.relation == "depends_on") {
            return 0.98;
        }
        if (card.relation == "procedural_support") {
            return 0.66;
        }
        if (card.relation == "explains") {
            return 0.54;
        }
        return 0.18;
    }
    if (objective_requests_enablement_reasoning(blackboard)) {
        if (card.relation == "enables") {
            return 0.98;
        }
        if (card.relation == "procedural_support") {
            return 0.60;
        }
        if (card.relation == "depends_on" || card.relation == "explains") {
            return 0.52;
        }
        return 0.16;
    }
    if (objective_requests_usage_reasoning(blackboard)) {
        if (card.relation == "uses") {
            return 0.98;
        }
        if (card.relation == "depends_on" || card.relation == "procedural_support") {
            return 0.58;
        }
        if (card.relation == "explains") {
            return 0.46;
        }
        return 0.14;
    }
    if (objective_requests_production_reasoning(blackboard)) {
        if (card.relation == "produces") {
            return 0.98;
        }
        if (card.relation == "explains" || card.relation == "uses") {
            return 0.52;
        }
        return 0.14;
    }
    if (objective_requests_consumption_reasoning(blackboard)) {
        if (card.relation == "consumes") {
            return 0.98;
        }
        if (card.relation == "explains" || card.relation == "uses") {
            return 0.50;
        }
        return 0.14;
    }
    if (objective_requests_location_reasoning(blackboard)) {
        if (card.relation == "located_in") {
            return 0.98;
        }
        if (card.relation == "part_of" || card.relation == "instance_of") {
            return 0.52;
        }
        if (card.relation == "explains") {
            return 0.42;
        }
        return 0.14;
    }
    if (objective_requests_instance_reasoning(blackboard)) {
        if (card.relation == "instance_of") {
            return 0.98;
        }
        if (card.relation == "part_of" || card.relation == "composed_of") {
            return 0.50;
        }
        if (card.relation == "explains") {
            return 0.42;
        }
        return 0.14;
    }
    if (objective_requests_structure_reasoning(blackboard)) {
        if (card.relation == "composed_of") {
            return 0.98;
        }
        if (card.relation == "part_of") {
            return 0.92;
        }
        if (card.relation == "explains") {
            return 0.46;
        }
        return 0.14;
    }
    if (objective_requests_how_reasoning(blackboard)) {
        if (card.relation == "procedural_support") {
            return 0.98;
        }
        if (card.relation == "explains") {
            return 0.72;
        }
        if (card.relation == "depends_on") {
            return 0.46;
        }
        return 0.14;
    }
    if (objective_requests_why_reasoning(blackboard)) {
        if (card.relation == "explains" || card.relation == "causal_support") {
            return 0.98;
        }
        if (card.relation == "depends_on") {
            return 0.60;
        }
        if (card.relation == "procedural_support") {
            return 0.52;
        }
        return 0.16;
    }
    return 0.0;
}

double relation_anchor_bias(const EvidenceCard& card, const Blackboard& blackboard) {
    if (card.source_type == "graph_relation") {
        return -0.20;
    }

    const std::string normalized = normalize_text(card.content);
    const bool has_causal_marker =
        normalized.find("because") != std::string::npos ||
        normalized.find("reason") != std::string::npos ||
        normalized.find("causes") != std::string::npos;
    const bool has_dependency_marker =
        normalized.find("depends on") != std::string::npos ||
        normalized.find("requires") != std::string::npos ||
        normalized.find("relies on") != std::string::npos;
    const bool has_enablement_marker =
        normalized.find("enables") != std::string::npos ||
        normalized.find("allows") != std::string::npos ||
        normalized.find("permits") != std::string::npos ||
        normalized.find("possible") != std::string::npos;
    const bool has_usage_marker =
        normalized.find("uses") != std::string::npos ||
        normalized.find("used for") != std::string::npos ||
        normalized.find("used by") != std::string::npos;
    const bool has_production_marker =
        normalized.find("produces") != std::string::npos ||
        normalized.find("generates") != std::string::npos ||
        normalized.find("creates") != std::string::npos;
    const bool has_consumption_marker =
        normalized.find("consumes") != std::string::npos ||
        normalized.find("uses up") != std::string::npos ||
        normalized.find("burns") != std::string::npos;
    const bool has_location_marker =
        normalized.find("located in") != std::string::npos ||
        normalized.find("found in") != std::string::npos ||
        normalized.find("resides in") != std::string::npos ||
        normalized.find("lives in") != std::string::npos;
    const bool has_instance_marker =
        normalized.find("type of") != std::string::npos ||
        normalized.find("kind of") != std::string::npos ||
        normalized.find("example of") != std::string::npos;
    const bool has_structure_marker =
        normalized.find("part of") != std::string::npos ||
        normalized.find("component of") != std::string::npos ||
        normalized.find("composed of") != std::string::npos ||
        normalized.find("consists of") != std::string::npos ||
        normalized.find("made of") != std::string::npos;
    const bool has_procedural_marker =
        normalized.find("works by") != std::string::npos ||
        normalized.find("process") != std::string::npos ||
        normalized.find("step") != std::string::npos;

    double bias = card.relation_depth == 0 ? 0.06 : -0.04;
    if (objective_requests_dependency_reasoning(blackboard)) {
        bias += has_dependency_marker ? -0.18 : 0.10;
        if (has_procedural_marker) {
            bias -= 0.06;
        }
        return bias;
    }
    if (objective_requests_enablement_reasoning(blackboard)) {
        bias += has_enablement_marker ? -0.16 : 0.08;
        if (has_dependency_marker || has_procedural_marker) {
            bias -= 0.04;
        }
        return bias;
    }
    if (objective_requests_usage_reasoning(blackboard)) {
        bias += has_usage_marker ? -0.16 : 0.08;
        if (has_dependency_marker || has_procedural_marker) {
            bias -= 0.04;
        }
        return bias;
    }
    if (objective_requests_production_reasoning(blackboard)) {
        bias += has_production_marker ? -0.16 : 0.08;
        return bias;
    }
    if (objective_requests_consumption_reasoning(blackboard)) {
        bias += has_consumption_marker ? -0.16 : 0.08;
        return bias;
    }
    if (objective_requests_location_reasoning(blackboard)) {
        bias += has_location_marker ? -0.14 : 0.08;
        return bias;
    }
    if (objective_requests_instance_reasoning(blackboard)) {
        bias += has_instance_marker ? -0.14 : 0.08;
        return bias;
    }
    if (objective_requests_structure_reasoning(blackboard)) {
        bias += has_structure_marker ? -0.14 : 0.08;
        return bias;
    }
    if (objective_requests_causal_reasoning(blackboard)) {
        bias += has_causal_marker ? -0.16 : 0.08;
        if (has_dependency_marker) {
            bias -= 0.04;
        }
        return bias;
    }
    if (objective_requests_why_reasoning(blackboard)) {
        bias += has_causal_marker ? -0.18 : 0.10;
        if (has_dependency_marker) {
            bias -= 0.04;
        }
        return bias;
    }
    if (objective_requests_similarity_reasoning(blackboard)) {
        const bool has_similarity_marker =
            normalized.find("similar") != std::string::npos ||
            normalized.find("both") != std::string::npos ||
            normalized.find("common") != std::string::npos ||
            normalized.find("like") != std::string::npos;
        bias += has_similarity_marker ? -0.10 : 0.06;
        return bias;
    }
    if (objective_requests_how_reasoning(blackboard)) {
        bias += has_procedural_marker ? -0.10 : 0.06;
        if (has_dependency_marker) {
            bias -= 0.04;
        }
        return bias;
    }
    return bias;
}

double relation_chain_compatibility(std::string_view parent_relation,
                                    std::string_view child_relation,
                                    const Blackboard& blackboard) {
    if (parent_relation.empty() || child_relation.empty()) {
        return 0.0;
    }
    if (parent_relation == child_relation) {
        return 0.96;
    }
    if (parent_relation == "depends_on") {
        if (child_relation == "explains" || child_relation == "procedural_support") {
            return objective_requests_dependency_reasoning(blackboard) ? 0.84 : 0.58;
        }
    }
    if (parent_relation == "enables") {
        if (child_relation == "explains" || child_relation == "depends_on" ||
            child_relation == "procedural_support") {
            return objective_requests_enablement_reasoning(blackboard) ? 0.82 : 0.56;
        }
    }
    if (parent_relation == "uses") {
        if (child_relation == "depends_on" || child_relation == "explains" ||
            child_relation == "procedural_support") {
            return objective_requests_usage_reasoning(blackboard) ? 0.80 : 0.54;
        }
    }
    if (parent_relation == "produces") {
        if (child_relation == "explains" || child_relation == "uses" ||
            child_relation == "consumes") {
            return objective_requests_production_reasoning(blackboard) ? 0.80 : 0.54;
        }
    }
    if (parent_relation == "consumes") {
        if (child_relation == "explains" || child_relation == "uses") {
            return objective_requests_consumption_reasoning(blackboard) ? 0.76 : 0.52;
        }
    }
    if (parent_relation == "located_in") {
        if (child_relation == "explains" || child_relation == "part_of" ||
            child_relation == "instance_of") {
            return objective_requests_location_reasoning(blackboard) ? 0.78 : 0.52;
        }
    }
    if (parent_relation == "instance_of") {
        if (child_relation == "explains" || child_relation == "part_of" ||
            child_relation == "composed_of") {
            return objective_requests_instance_reasoning(blackboard) ? 0.78 : 0.52;
        }
    }
    if (parent_relation == "part_of" || parent_relation == "composed_of") {
        if (child_relation == "explains" || child_relation == "part_of" ||
            child_relation == "composed_of") {
            return objective_requests_structure_reasoning(blackboard) ? 0.80 : 0.54;
        }
    }
    if (parent_relation == "procedural_support") {
        if (child_relation == "explains" || child_relation == "depends_on") {
            return objective_requests_how_reasoning(blackboard) ? 0.80 : 0.52;
        }
    }
    if (parent_relation == "explains") {
        if (child_relation == "depends_on" || child_relation == "procedural_support") {
            return objective_requests_why_reasoning(blackboard) ? 0.76 : 0.54;
        }
    }
    if (parent_relation == "contrasts_with" && child_relation == "explains") {
        return objective_requests_comparison(blackboard) ? 0.64 : 0.26;
    }
    if (parent_relation == "related_to" &&
        (child_relation == "explains" || child_relation == "procedural_support")) {
        return objective_requests_similarity_reasoning(blackboard) ? 0.72 : 0.28;
    }
    return 0.12;
}

std::string decapitalize_leading_alpha(std::string text) {
    for (char& ch : text) {
        if (std::isalpha(static_cast<unsigned char>(ch))) {
            ch = static_cast<char>(std::tolower(static_cast<unsigned char>(ch)));
            break;
        }
        if (!std::isspace(static_cast<unsigned char>(ch)) && ch != '"' && ch != '\'') {
            break;
        }
    }
    return text;
}

const EvidenceCard* best_relation_support_for_anchor(const Blackboard& blackboard,
                                                     const EvidenceCard& anchor,
                                                     int min_depth,
                                                     int max_depth,
                                                     std::string_view parent_linked_memory_id,
                                                     std::string_view preferred_relation) {
    const auto score_card = [&](const EvidenceCard& card) {
        double score = evidence_card_priority(card) +
                       0.34 * evidence_focus_coverage(card, blackboard) +
                       0.24 * relation_alignment_score(card, blackboard);
        if (!parent_linked_memory_id.empty() &&
            card.parent_linked_memory_id == parent_linked_memory_id) {
            score += 0.20;
        }
        if (!preferred_relation.empty()) {
            score += 0.16 * relation_chain_compatibility(preferred_relation, card.relation, blackboard);
        }
        if (card.linked_memory_id == anchor.memory_id) {
            score -= 0.18;
        }
        return score;
    };

    const EvidenceCard* best = nullptr;
    double best_score = -1.0;
    for (const auto& card : blackboard.evidence_cards) {
        if (card.source_type != "graph_relation") {
            continue;
        }
        if (card.anchor_memory_id != anchor.memory_id) {
            continue;
        }
        if (card.relation_depth < min_depth || card.relation_depth > max_depth) {
            continue;
        }
        if (!parent_linked_memory_id.empty() &&
            card.parent_linked_memory_id != parent_linked_memory_id) {
            continue;
        }
        const double score = score_card(card);
        if (score > best_score) {
            best = &card;
            best_score = score;
        }
    }
    if (best != nullptr) {
        return best;
    }

    for (const auto& card : blackboard.evidence_cards) {
        if (card.source_type != "graph_relation") {
            continue;
        }
        if (card.anchor_memory_id != anchor.memory_id) {
            continue;
        }
        if (card.relation_depth < min_depth || card.relation_depth > max_depth) {
            continue;
        }
        const double score = score_card(card);
        if (score > best_score) {
            best = &card;
            best_score = score;
        }
    }
    return best;
}

std::string synthesize_evidence_only_comparison(const Blackboard& blackboard) {
    if (!objective_requests_comparison(blackboard)) {
        return {};
    }

    const auto cards = prioritized_evidence_cards(
        blackboard, std::max<std::size_t>(blackboard.evidence_cards.size(), 6));
    if (cards.size() < 2) {
        return {};
    }

    if (const auto targets = extract_comparison_targets(blackboard); targets.has_value()) {
        if (const std::string direct_relation =
                graph_relation_sentence_for_targets(cards, *targets, blackboard, "contrasts_with");
            !direct_relation.empty()) {
            return direct_relation;
        }

        const EvidenceCard* left_card = nullptr;
        const EvidenceCard* right_card = nullptr;
        double left_score = -1.0;
        double right_score = -1.0;

        for (const auto& card : cards) {
            if (card.source_type == "graph_relation") {
                continue;
            }

            const double priority =
                evidence_card_priority(card) + 0.34 * evidence_focus_coverage(card, blackboard);
            const double left_target = comparison_target_score(card, targets->left);
            const double right_target = comparison_target_score(card, targets->right);

            const double left_candidate =
                clamp_unit(0.62 * left_target + 0.28 * priority + 0.10 * std::max(0.0, left_target - right_target));
            if (left_candidate > left_score) {
                left_card = &card;
                left_score = left_candidate;
            }

            if (left_card != nullptr && card.memory_id == left_card->memory_id) {
                continue;
            }
            const double right_candidate =
                clamp_unit(0.62 * right_target + 0.28 * priority + 0.10 * std::max(0.0, right_target - left_target));
            if (right_candidate > right_score) {
                right_card = &card;
                right_score = right_candidate;
            }
        }

        if (left_card != nullptr && right_card != nullptr &&
            left_score >= 0.34 && right_score >= 0.34) {
            const std::string left_clause = comparison_clause_for_target(
                *left_card, targets->left, best_sentence_for_comparison_target(*left_card, targets->left));
            const std::string right_clause = comparison_clause_for_target(
                *right_card, targets->right, best_sentence_for_comparison_target(*right_card, targets->right));
            if (!left_clause.empty() && !right_clause.empty() &&
                normalize_text(left_clause) != normalize_text(right_clause)) {
                return collapse_whitespace(left_clause + " In contrast, " +
                                           decapitalize_leading_alpha(right_clause));
            }
        }
    }

    struct ComparisonCandidate {
        std::string sentence;
        std::string signature;
        double score = 0.0;
    };

    std::vector<ComparisonCandidate> candidates;
    std::unordered_set<std::string> seen_signatures;
    for (const auto& card : cards) {
        const double card_priority =
            evidence_card_priority(card) + 0.34 * evidence_focus_coverage(card, blackboard);
        for (const auto& sentence : sentence_candidates(card.content)) {
            const std::string signature = normalize_text(sentence);
            if (signature.empty() || !seen_signatures.insert(signature).second) {
                continue;
            }
            const double focus = text_focus_coverage(sentence, focus_terms_for_text(blackboard.objective));
            candidates.push_back({sentence, signature, clamp_unit(0.58 * focus + 0.24 * card_priority + 0.18)});
        }
    }

    if (candidates.size() < 2) {
        return {};
    }

    std::sort(candidates.begin(), candidates.end(), [](const ComparisonCandidate& lhs,
                                                       const ComparisonCandidate& rhs) {
        if (lhs.score == rhs.score) {
            return lhs.sentence.size() < rhs.sentence.size();
        }
        return lhs.score > rhs.score;
    });

    const ComparisonCandidate& first = candidates.front();
    const ComparisonCandidate* second = nullptr;
    for (std::size_t index = 1; index < candidates.size(); ++index) {
        if (candidates[index].signature != first.signature) {
            second = &candidates[index];
            break;
        }
    }
    if (second == nullptr) {
        return {};
    }

    return collapse_whitespace(first.sentence + " In contrast, " +
                               decapitalize_leading_alpha(second->sentence));
}

std::string synthesize_evidence_only_similarity(const Blackboard& blackboard) {
    if (!objective_requests_similarity_reasoning(blackboard)) {
        return {};
    }

    const auto cards = prioritized_evidence_cards(
        blackboard, std::max<std::size_t>(blackboard.evidence_cards.size(), 6));
    if (cards.size() < 2) {
        return {};
    }

    if (const auto targets = extract_similarity_targets(blackboard); targets.has_value()) {
        if (const std::string direct_relation =
                graph_relation_sentence_for_targets(cards, *targets, blackboard, "related_to");
            !direct_relation.empty()) {
            return direct_relation;
        }

        const EvidenceCard* left_card = nullptr;
        const EvidenceCard* right_card = nullptr;
        double left_score = -1.0;
        double right_score = -1.0;

        for (const auto& card : cards) {
            if (card.source_type == "graph_relation") {
                continue;
            }

            const double priority =
                evidence_card_priority(card) + 0.34 * evidence_focus_coverage(card, blackboard);
            const double left_target = comparison_target_score(card, targets->left);
            const double right_target = comparison_target_score(card, targets->right);

            const double left_candidate =
                clamp_unit(0.64 * left_target + 0.26 * priority + 0.10 * std::max(0.0, left_target - right_target));
            if (left_candidate > left_score) {
                left_card = &card;
                left_score = left_candidate;
            }

            if (left_card != nullptr && card.memory_id == left_card->memory_id) {
                continue;
            }
            const double right_candidate =
                clamp_unit(0.64 * right_target + 0.26 * priority + 0.10 * std::max(0.0, right_target - left_target));
            if (right_candidate > right_score) {
                right_card = &card;
                right_score = right_candidate;
            }
        }

        if (left_card != nullptr && right_card != nullptr &&
            left_score >= 0.32 && right_score >= 0.32) {
            const std::string left_clause = comparison_clause_for_target(
                *left_card, targets->left, best_sentence_for_comparison_target(*left_card, targets->left));
            const std::string right_clause = comparison_clause_for_target(
                *right_card, targets->right, best_sentence_for_comparison_target(*right_card, targets->right));
            if (!left_clause.empty() && !right_clause.empty() &&
                normalize_text(left_clause) != normalize_text(right_clause)) {
                return collapse_whitespace(left_clause + " Similarly, " +
                                           decapitalize_leading_alpha(right_clause));
            }
        }
    }

    const auto candidates = ranked_supported_sentence_candidates(blackboard, 4);
    if (candidates.size() < 2) {
        return {};
    }
    return collapse_whitespace(candidates.front().sentence + " Similarly, " +
                               decapitalize_leading_alpha(candidates[1].sentence));
}

std::string synthesize_evidence_only_schema_answer(const Blackboard& blackboard) {
    if (!objective_requests_explanation(blackboard) &&
        !objective_requests_dependency_reasoning(blackboard) &&
        !objective_requests_enablement_reasoning(blackboard) &&
        !objective_requests_usage_reasoning(blackboard) &&
        !objective_requests_production_reasoning(blackboard) &&
        !objective_requests_consumption_reasoning(blackboard) &&
        !objective_requests_location_reasoning(blackboard) &&
        !objective_requests_instance_reasoning(blackboard) &&
        !objective_requests_structure_reasoning(blackboard)) {
        return {};
    }

    const EvidenceCard* best_schema = nullptr;
    double best_schema_score = -1.0;
    for (const auto& card : blackboard.evidence_cards) {
        if (card.source_type != "schema_relation") {
            continue;
        }
        const double score = evidence_card_priority(card) +
                             0.34 * evidence_focus_coverage(card, blackboard) +
                             0.24 * relation_alignment_score(card, blackboard);
        if (score > best_schema_score) {
            best_schema = &card;
            best_schema_score = score;
        }
    }
    if (best_schema == nullptr) {
        return {};
    }

    const EvidenceCard* best_example = nullptr;
    double best_example_score = -1.0;
    for (const auto& card : blackboard.evidence_cards) {
        if (card.source_type != "schema_example") {
            continue;
        }
        if (card.anchor_memory_id != best_schema->anchor_memory_id) {
            continue;
        }
        const double score = evidence_card_priority(card) +
                             0.36 * evidence_focus_coverage(card, blackboard) +
                             0.20 * relation_alignment_score(card, blackboard);
        if (score > best_example_score) {
            best_example = &card;
            best_example_score = score;
        }
    }

    const std::string schema_sentence = first_sentence_or_excerpt(best_schema->content, 200);
    if (schema_sentence.empty()) {
        return {};
    }

    if (best_example == nullptr) {
        return collapse_whitespace("The matched schema is: " + schema_sentence);
    }

    const std::string example_sentence = first_sentence_or_excerpt(best_example->content, 200);
    if (example_sentence.empty()) {
        return collapse_whitespace("The matched schema is: " + schema_sentence);
    }

    return collapse_whitespace(schema_sentence + " For example, " +
                               decapitalize_leading_alpha(example_sentence));
}

std::string synthesize_evidence_only_relation_answer(const Blackboard& blackboard,
                                                     const KnowledgeBase* kb) {
    if (!objective_requests_explanation(blackboard) &&
        !objective_requests_dependency_reasoning(blackboard) &&
        !objective_requests_enablement_reasoning(blackboard) &&
        !objective_requests_usage_reasoning(blackboard) &&
        !objective_requests_production_reasoning(blackboard) &&
        !objective_requests_consumption_reasoning(blackboard) &&
        !objective_requests_location_reasoning(blackboard) &&
        !objective_requests_instance_reasoning(blackboard) &&
        !objective_requests_structure_reasoning(blackboard)) {
        return {};
    }

    const auto cards = prioritized_evidence_cards(
        blackboard, std::max<std::size_t>(blackboard.evidence_cards.size(), 8));
    if (cards.empty()) {
        return {};
    }

    const auto card_score = [&](const EvidenceCard& card) {
        return evidence_card_priority(card) +
               0.34 * evidence_focus_coverage(card, blackboard) +
               0.20 * relation_alignment_score(card, blackboard) +
               relation_anchor_bias(card, blackboard);
    };

    const EvidenceCard* anchor = nullptr;
    std::vector<RelatedMemory> best_chain;
    double anchor_score = -1.0;
    for (const auto& card : cards) {
        if (card.source_type == "graph_relation") {
            continue;
        }

        std::vector<RelatedMemory> candidate_chain;
        if (kb != nullptr) {
            candidate_chain = kb->best_relation_chain(card.memory_id, blackboard.objective, 2, 4);
        }

        const EvidenceCard* candidate_support = nullptr;
        const EvidenceCard* candidate_deeper = nullptr;
        if (candidate_chain.empty()) {
            candidate_support =
                best_relation_support_for_anchor(blackboard, card, 1, 1, card.memory_id);
            if (candidate_support == nullptr) {
                continue;
            }
            candidate_deeper =
                best_relation_support_for_anchor(blackboard,
                                                 card,
                                                 2,
                                                 2,
                                                 candidate_support->linked_memory_id,
                                                 candidate_support->relation);
        }

        double score = card_score(card);
        if (!candidate_chain.empty()) {
            score += 0.28 * static_cast<double>(candidate_chain.front().support);
            if (candidate_chain.size() > 1) {
                score += 0.18 * static_cast<double>(candidate_chain[1].support);
            }
        } else {
            score += 0.28 * card_score(*candidate_support);
            if (candidate_deeper != nullptr) {
                score += 0.18 * card_score(*candidate_deeper);
            }
        }

        if (score > anchor_score) {
            anchor = &card;
            best_chain = std::move(candidate_chain);
            anchor_score = score;
        }
    }
    if (anchor == nullptr) {
        return {};
    }

    const std::string anchor_sentence = first_sentence_or_excerpt(anchor->content, 180);
    std::string support_sentence;
    std::string deeper_sentence;
    std::string support_relation;
    if (!best_chain.empty()) {
        support_sentence = first_sentence_or_excerpt(best_chain.front().node.content, 180);
        support_relation = best_chain.front().edge.relation;
        if (best_chain.size() > 1) {
            deeper_sentence = first_sentence_or_excerpt(best_chain[1].node.content, 170);
        }
    } else {
        const EvidenceCard* support =
            best_relation_support_for_anchor(blackboard, *anchor, 1, 1, anchor->memory_id);
        if (support == nullptr) {
            return {};
        }
        support_sentence = first_sentence_or_excerpt(support->content, 180);
        support_relation = support->relation;
        const EvidenceCard* deeper_support =
            best_relation_support_for_anchor(blackboard,
                                             *anchor,
                                             2,
                                             2,
                                             support->linked_memory_id,
                                             support->relation);
        deeper_sentence =
            deeper_support == nullptr ? std::string{} : first_sentence_or_excerpt(deeper_support->content, 170);
    }
    if (anchor_sentence.empty() || support_sentence.empty()) {
        return {};
    }
    if (deeper_sentence.empty()) {
        const auto candidates = ranked_supported_sentence_candidates(blackboard, 6);
        for (const auto& candidate : candidates) {
            const std::string normalized_candidate = normalize_text(candidate.sentence);
            if (normalized_candidate.empty() ||
                normalized_candidate == normalize_text(anchor_sentence) ||
                normalized_candidate == normalize_text(support_sentence)) {
                continue;
            }
            if (candidate.score < 0.34) {
                continue;
            }
            deeper_sentence = candidate.sentence;
            break;
        }
    }
    if (objective_requests_dependency_reasoning(blackboard) || support_relation == "depends_on") {
        std::string answer = collapse_whitespace(anchor_sentence + " It depends on " +
                                                 decapitalize_leading_alpha(support_sentence));
        if (!deeper_sentence.empty() &&
            normalize_text(deeper_sentence) != normalize_text(support_sentence)) {
            answer += " More specifically, " + decapitalize_leading_alpha(deeper_sentence);
        }
        return collapse_whitespace(answer);
    }
    if (objective_requests_enablement_reasoning(blackboard) || support_relation == "enables") {
        std::string answer = "A grounded enabling relation is that " +
                             decapitalize_leading_alpha(support_sentence);
        if (!deeper_sentence.empty() &&
            normalize_text(deeper_sentence) != normalize_text(support_sentence)) {
            answer += " More specifically, " + decapitalize_leading_alpha(deeper_sentence);
        }
        return collapse_whitespace(answer);
    }
    if (objective_requests_usage_reasoning(blackboard) || support_relation == "uses") {
        std::string answer = "A grounded usage relation is that " +
                             decapitalize_leading_alpha(support_sentence);
        if (!deeper_sentence.empty() &&
            normalize_text(deeper_sentence) != normalize_text(support_sentence)) {
            answer += " More specifically, " + decapitalize_leading_alpha(deeper_sentence);
        }
        return collapse_whitespace(answer);
    }
    if (objective_requests_production_reasoning(blackboard) || support_relation == "produces") {
        std::string answer = "A grounded production relation is that " +
                             decapitalize_leading_alpha(support_sentence);
        if (!deeper_sentence.empty() &&
            normalize_text(deeper_sentence) != normalize_text(support_sentence)) {
            answer += " More specifically, " + decapitalize_leading_alpha(deeper_sentence);
        }
        return collapse_whitespace(answer);
    }
    if (objective_requests_consumption_reasoning(blackboard) || support_relation == "consumes") {
        std::string answer = "A grounded consumption relation is that " +
                             decapitalize_leading_alpha(support_sentence);
        if (!deeper_sentence.empty() &&
            normalize_text(deeper_sentence) != normalize_text(support_sentence)) {
            answer += " More specifically, " + decapitalize_leading_alpha(deeper_sentence);
        }
        return collapse_whitespace(answer);
    }
    if (objective_requests_location_reasoning(blackboard) || support_relation == "located_in") {
        std::string answer = "A grounded location relation is that " +
                             decapitalize_leading_alpha(support_sentence);
        if (!deeper_sentence.empty() &&
            normalize_text(deeper_sentence) != normalize_text(support_sentence)) {
            answer += " More specifically, " + decapitalize_leading_alpha(deeper_sentence);
        }
        return collapse_whitespace(answer);
    }
    if (objective_requests_instance_reasoning(blackboard) || support_relation == "instance_of") {
        std::string answer = "A grounded classification relation is that " +
                             decapitalize_leading_alpha(support_sentence);
        if (!deeper_sentence.empty() &&
            normalize_text(deeper_sentence) != normalize_text(support_sentence)) {
            answer += " More specifically, " + decapitalize_leading_alpha(deeper_sentence);
        }
        return collapse_whitespace(answer);
    }
    if (objective_requests_structure_reasoning(blackboard) ||
        support_relation == "part_of" ||
        support_relation == "composed_of") {
        std::string answer = "A grounded structural relation is that " +
                             decapitalize_leading_alpha(support_sentence);
        if (!deeper_sentence.empty() &&
            normalize_text(deeper_sentence) != normalize_text(support_sentence)) {
            answer += " More specifically, " + decapitalize_leading_alpha(deeper_sentence);
        }
        return collapse_whitespace(answer);
    }
    if (objective_requests_causal_reasoning(blackboard)) {
        std::string answer;
        if (const auto target = extract_causal_target(blackboard); target.has_value()) {
            answer = "A grounded cause of " + *target + " is that " +
                     decapitalize_leading_alpha(support_sentence);
        } else {
            answer = collapse_whitespace(anchor_sentence + " A grounded cause is that " +
                                         decapitalize_leading_alpha(support_sentence));
        }
        if (!deeper_sentence.empty() &&
            normalize_text(deeper_sentence) != normalize_text(support_sentence)) {
            answer += " More specifically, " + decapitalize_leading_alpha(deeper_sentence);
        }
        return collapse_whitespace(answer);
    }
    if (support_relation == "procedural_support") {
        std::string answer = collapse_whitespace(anchor_sentence + " It works by " +
                                                 decapitalize_leading_alpha(support_sentence));
        if (!deeper_sentence.empty() &&
            normalize_text(deeper_sentence) != normalize_text(support_sentence)) {
            answer += " Then " + decapitalize_leading_alpha(deeper_sentence);
        }
        return collapse_whitespace(answer);
    }
    std::string answer = collapse_whitespace(anchor_sentence + " This is because " +
                                             decapitalize_leading_alpha(support_sentence));
    if (!deeper_sentence.empty() &&
        normalize_text(deeper_sentence) != normalize_text(support_sentence)) {
        answer += " In turn, " + decapitalize_leading_alpha(deeper_sentence);
    }
    return collapse_whitespace(answer);
}

bool draft_addresses_general_objective(const Blackboard& blackboard) {
    if (!blackboard.general_reasoning_allowed || blackboard.draft_response.empty()) {
        return true;
    }

    std::vector<std::string> focus_terms = focus_terms_for_text(blackboard.objective);
    if (focus_terms.empty()) {
        return true;
    }

    return std::any_of(focus_terms.begin(), focus_terms.end(), [&](const std::string& token) {
        return contains_token(blackboard.draft_response, token);
    });
}

std::string format_evidence_for_prompt(const Blackboard& blackboard,
                                       std::size_t limit = 5) {
    std::ostringstream evidence;
    const auto cards = prioritized_evidence_cards(blackboard, limit);
    for (const auto& card : cards) {
        evidence << "- [" << (card.source_type.empty() ? "evidence" : card.source_type) << "] "
                 << card.provenance;
        if (card.contradictory) {
            evidence << " (contradictory)";
        }
        evidence << ": " << card.content << '\n';
    }
    return evidence.str();
}

std::vector<std::string> unsupported_draft_terms(const std::string& draft,
                                                 const Blackboard& blackboard) {
    if (draft.empty()) {
        return {};
    }
    if (!blackboard.strict_grounding_requested) {
        return {};
    }

    std::unordered_set<std::string> supported;
    for (const auto& token : significant_terms(blackboard.objective)) {
        supported.insert(token);
    }
    for (const auto& card : blackboard.evidence_cards) {
        for (const auto& token : significant_terms(card.provenance + " " + card.content)) {
            supported.insert(token);
        }
    }

    std::vector<std::string> unsupported;
    std::unordered_set<std::string> seen;
    for (const auto& token : significant_terms(draft)) {
        if (supported.contains(token)) {
            continue;
        }
        if (seen.insert(token).second) {
            unsupported.push_back(token);
        }
        if (unsupported.size() >= 6) {
            break;
        }
    }
    return unsupported;
}

std::string grounded_fallback_response(const Blackboard& blackboard) {
    if (blackboard.general_reasoning_allowed) {
        return "I do not have enough reliable context to ground that well yet, but I can still try a broader general explanation if you want.";
    }
    if (blackboard.self_knowledge_answer.has_value()) {
        return *blackboard.self_knowledge_answer;
    }
    const auto cards = prioritized_evidence_cards(blackboard, 2);
    if (cards.empty()) {
        return "I should not overstate this. The available evidence is too weak or conflicting for a confident answer.";
    }

    std::ostringstream oss;
    if (blackboard.force_abstain) {
        oss << "I should not overstate this. Grounded evidence currently supports only:\n";
    }
    for (std::size_t index = 0; index < cards.size(); ++index) {
        if (index > 0) {
            oss << '\n';
        }
        if (blackboard.force_abstain) {
            oss << "- ";
        } else if (index > 0) {
            oss << "[also] ";
        }
        oss << cards[index].provenance << ": "
            << cards[index].content.substr(0, 240)
            << (cards[index].content.size() > 240 ? "..." : "");
    }
    return oss.str();
}

std::string extract_prefixed_line(const std::string& text, const std::string& prefix) {
    std::istringstream iss(text);
    std::string line;
    while (std::getline(iss, line)) {
        const std::string cleaned = trim(line);
        if (cleaned.size() >= prefix.size() &&
            lowercase(cleaned.substr(0, prefix.size())) == lowercase(prefix)) {
            return trim(cleaned.substr(prefix.size()));
        }
    }
    return {};
}

bool draft_sounds_overconfident(const std::string& draft) {
    return contains_token(draft, "certainly") ||
           contains_token(draft, "definitely") ||
           contains_token(draft, "always") ||
           contains_token(draft, "without question");
}

std::string strip_source_banner(const std::string& text) {
    std::string cleaned = text;
    if (cleaned.rfind("[Source:", 0) == 0) {
        if (const std::size_t boundary = cleaned.find("\n\n"); boundary != std::string::npos) {
            cleaned = cleaned.substr(boundary + 2);
        } else if (const std::size_t newline = cleaned.find('\n'); newline != std::string::npos) {
            cleaned = cleaned.substr(newline + 1);
        }
    }
    return trim(cleaned);
}

std::string collapse_whitespace(const std::string& text) {
    std::ostringstream out;
    bool previous_space = false;
    for (const unsigned char ch : text) {
        if (std::isspace(ch)) {
            if (!previous_space) {
                out << ' ';
                previous_space = true;
            }
        } else {
            out << static_cast<char>(ch);
            previous_space = false;
        }
    }
    return trim(out.str());
}

std::string first_sentence_or_excerpt(const std::string& text, std::size_t max_chars) {
    const std::string compact = collapse_whitespace(strip_source_banner(text));
    if (compact.empty()) {
        return {};
    }
    const std::size_t sentence_end = compact.find('.');
    if (sentence_end != std::string::npos && sentence_end + 1 <= max_chars) {
        return trim(compact.substr(0, sentence_end + 1));
    }
    if (compact.size() <= max_chars) {
        return compact;
    }
    return trim(compact.substr(0, max_chars)) + "...";
}

std::vector<std::string> path_tokens_without_numeric_prefix(const std::string& value) {
    std::vector<std::string> tokens;
    std::string token;
    for (const char ch : value) {
        if (std::isalnum(static_cast<unsigned char>(ch))) {
            token.push_back(ch);
        } else if (!token.empty()) {
            tokens.push_back(token);
            token.clear();
        }
    }
    if (!token.empty()) {
        tokens.push_back(token);
    }
    while (!tokens.empty() &&
           std::all_of(tokens.front().begin(), tokens.front().end(), [](unsigned char ch) {
               return std::isdigit(ch);
           })) {
        tokens.erase(tokens.begin());
    }
    return tokens;
}

bool looks_like_name_token(const std::string& token) {
    return !token.empty() &&
           std::isupper(static_cast<unsigned char>(token.front())) &&
           std::all_of(token.begin() + 1, token.end(), [](unsigned char ch) {
               return std::isalpha(ch) || ch == '\'' || ch == '-';
           });
}

std::string sanitize_author_candidate(std::string candidate) {
    candidate = collapse_whitespace(trim(candidate));
    if (candidate.empty()) {
        return {};
    }
    const std::string lower_candidate = lowercase(candidate);
    const std::array<std::string, 8> stop_markers = {
        " with ",
        " illustrated ",
        " illustrations ",
        " translated ",
        " edited ",
        " this book is ",
        "\n",
        " by ",
    };
    std::size_t stop = candidate.find_first_of(".,;:!?(|]");
    for (const auto& marker : stop_markers) {
        if (const std::size_t marker_pos = lower_candidate.find(marker); marker_pos != std::string::npos) {
            stop = stop == std::string::npos ? marker_pos : std::min(stop, marker_pos);
        }
    }
    if (stop != std::string::npos) {
        candidate = trim(candidate.substr(0, stop));
    }
    candidate = collapse_whitespace(candidate);
    const auto tokens = path_tokens_without_numeric_prefix(candidate);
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
    return candidate;
}

std::string infer_author_from_summary(const std::string& summary) {
    const std::string cleaned_summary = strip_source_banner(summary);
    const std::string head_summary = cleaned_summary.substr(0, std::min<std::size_t>(cleaned_summary.size(), 220));
    const std::string lower_summary = lowercase(head_summary);
    if (const std::size_t by_pos = lower_summary.find(" by "); by_pos != std::string::npos) {
        return sanitize_author_candidate(head_summary.substr(by_pos + 4));
    }
    if (const std::size_t author_pos = lower_summary.find("author:"); author_pos != std::string::npos) {
        return sanitize_author_candidate(head_summary.substr(author_pos + 7));
    }
    return {};
}

std::string inferred_document_author(const CorpusDocument& document,
                                     const std::string& content_hint = {}) {
    std::string text_hint = content_hint;
    if (!document.summary.empty()) {
        if (!text_hint.empty()) {
            text_hint += '\n';
        }
        text_hint += document.summary;
    }
    return infer_source_author(document.author, document.title, document.source_path, text_hint);
}

std::string display_document_title(const CorpusDocument& document,
                                   const std::string& content_hint = {}) {
    std::string text_hint = content_hint;
    if (!document.summary.empty()) {
        if (!text_hint.empty()) {
            text_hint += '\n';
        }
        text_hint += document.summary;
    }
    std::string title = infer_source_title(document.title, document.source_path, text_hint);
    if (title.empty()) {
        title = trim(document.title);
    }
    const std::string author = inferred_document_author(document, content_hint);
    const std::string lower_title = lowercase(title);
    const std::string lower_author = lowercase(author);
    if (!author.empty() && lower_title.rfind(lower_author + " ", 0) == 0) {
        title = trim(title.substr(author.size()));
    }
    return trim(title);
}

std::string corpus_evidence_provenance(const CorpusSearchResult& result) {
    std::ostringstream provenance;
    const std::string title = display_document_title(result.document, result.chunk.content);
    provenance << (title.empty() ? result.document.source_path : title);
    const std::string author = inferred_document_author(result.document, result.chunk.content);
    if (!author.empty()) {
        provenance << " by " << author;
    }
    if (result.chunk.page_start > 0) {
        provenance << " [pages " << result.chunk.page_start;
        if (result.chunk.page_end > result.chunk.page_start) {
            provenance << "-" << result.chunk.page_end;
        }
        provenance << "]";
    }
    return provenance.str();
}

std::string corpus_evidence_content(const CorpusSearchResult& result) {
    std::ostringstream content;
    const std::string title = display_document_title(result.document, result.chunk.content);
    const std::string author = inferred_document_author(result.document, result.chunk.content);
    const std::string topic = trim(result.document.topic);
    const std::string summary = first_sentence_or_excerpt(result.document.summary, 180);
    const std::string instruction = first_sentence_or_excerpt(result.chunk.instruction, 140);
    const std::string excerpt = first_sentence_or_excerpt(result.chunk.content, 220);

    if (!title.empty()) {
        content << "Title: " << title;
    }
    if (!author.empty() && lowercase(author) != "unknown") {
        if (content.tellp() > 0) {
            content << '\n';
        }
        content << "Author: " << author;
    }
    if (!topic.empty()) {
        if (content.tellp() > 0) {
            content << '\n';
        }
        content << "Topic: " << topic;
    }
    if (!summary.empty()) {
        if (content.tellp() > 0) {
            content << '\n';
        }
        content << "Summary: " << summary;
    }
    if (!instruction.empty()) {
        if (content.tellp() > 0) {
            content << '\n';
        }
        content << "Matched request: " << instruction;
    }
    if (!excerpt.empty()) {
        if (content.tellp() > 0) {
            content << '\n';
        }
        content << "Excerpt: " << excerpt;
    }

    return content.str();
}

std::string corpus_summary_content(const CorpusDocument& document) {
    std::ostringstream content;
    const std::string title = display_document_title(document);
    const std::string author = inferred_document_author(document, document.summary);
    const std::string topic = trim(document.topic);
    const std::string summary = first_sentence_or_excerpt(document.summary, 220);

    if (!title.empty()) {
        content << "Title: " << title;
    }
    if (!author.empty() && lowercase(author) != "unknown") {
        if (content.tellp() > 0) {
            content << '\n';
        }
        content << "Author: " << author;
    }
    if (!topic.empty()) {
        if (content.tellp() > 0) {
            content << '\n';
        }
        content << "Topic: " << topic;
    }
    if (!summary.empty()) {
        if (content.tellp() > 0) {
            content << '\n';
        }
        content << "Summary: " << summary;
    }
    return content.str();
}

} // namespace

std::string to_string(ReviewStatus status) {
    switch (status) {
        case ReviewStatus::Approve: return "APPROVE";
        case ReviewStatus::Modify: return "MODIFY";
        case ReviewStatus::ReplanStep: return "REPLAN_STEP";
        case ReviewStatus::Stop: return "STOP";
    }
    return "APPROVE";
}

const std::string& PromptPrefixCache::get_or_create(const std::string& role) {
    const auto [it, inserted] = prefixes_.try_emplace(role);
    if (inserted) {
        if (role == "intuitive") {
            it->second = "ROLE=intuitive; mode=single-consciousness; objective=propose grounded plans and draft responses.";
        } else if (role == "analytic") {
            it->second = "ROLE=analytic; mode=single-consciousness; objective=critique drafts with symbolic and probabilistic checks.";
        } else {
            it->second = "ROLE=" + role + ";";
        }
    }
    return it->second;
}

std::size_t PromptPrefixCache::size() const { return prefixes_.size(); }

IntuitiveRole::IntuitiveRole(std::shared_ptr<KnowledgeBase> kb,
                             NativeTrainer* responder,
                             std::shared_ptr<LocalModelRuntime> runtime,
                             PromptPrefixCache* cache)
    : Agent("IntuitiveRole", std::move(kb)),
      responder_(responder),
      runtime_(std::move(runtime)),
      cache_(cache) {}

std::string IntuitiveRole::process(const std::string& input) { return input; }

PlanDraft IntuitiveRole::create_plan(const std::string& objective,
                                     const Blackboard& blackboard,
                                     int iteration) const {
    if (cache_ != nullptr) {
        (void)cache_->get_or_create("intuitive");
    }

    const std::string lower = lowercase(objective);
    const bool help_or_self_knowledge =
        blackboard.command_match.has_value() || blackboard.self_knowledge_answer.has_value();
    const bool wants_visual = !help_or_self_knowledge &&
                              (contains_token(lower, "look") || contains_token(lower, "screen") ||
                               contains_token(lower, "visual") || contains_token(lower, "image") ||
                               contains_token(lower, "screenshot") || contains_token(lower, "ui") ||
                               contains_token(lower, "button") || contains_token(lower, "dialog") ||
                               contains_token(lower, "window") || contains_token(lower, "layout"));
    const bool wants_learning = !help_or_self_knowledge &&
                                (contains_token(lower, "train") || contains_token(lower, "learn") ||
                                 contains_token(lower, "remember") || contains_token(lower, "memory"));

    PlanDraft plan;
    plan.version = iteration;
    plan.goal = objective;
    plan.assumptions.push_back("one visible Cognos voice, two internal roles");
    plan.assumptions.push_back((blackboard.retrieved_evidence.empty() && blackboard.corpus_evidence.empty())
                                   ? "evidence is currently sparse"
                                   : "retrieval already surfaced support");
    if (!blackboard.local_model_backend.empty()) {
        plan.assumptions.push_back("local runtime backend=" + blackboard.local_model_backend);
    }

    int step_index = 1;
    if (retrieval_preferred_for_objective(blackboard)) {
        plan.steps.push_back(make_step(step_index++, "retrieve_relevant_memory", {"knowledge_base_ready"},
                                       "refresh graph and corpus evidence"));
    }
    plan.steps.push_back(make_step(step_index++, "reason_with_prolog", {"knowledge_base_ready"},
                                   "check symbolic constraints and contradictions"));
    if (wants_visual) {
        plan.steps.push_back(make_step(step_index++, "inspect_screen", {"visual_system_ready"},
                                       "ground visual state before final answer"));
    }
    plan.steps.push_back(make_step(step_index++, "answer_user", {"knowledge_base_ready"},
                                   "produce a grounded answer that mentions uncertainty when needed"));
    if (wants_learning) {
        plan.steps.push_back(make_step(step_index++, "curate_memory", {"knowledge_base_ready", "storage_ready"},
                                       "distill the interaction into reusable memory"));
    }
    plan.steps.push_back(make_step(step_index++, "store_episode", {"storage_ready"},
                                   "preserve an episodic trace"));

    if (wants_visual) {
        plan.risk_notes.push_back("visual evidence may be necessary to avoid UI hallucination");
    }
    if (retrieval_preferred_for_objective(blackboard) && retrieval_strength(blackboard) < 0.30) {
        plan.risk_notes.push_back("memory is weak; answer may need abstention language");
    }
    plan.confidence = clamp_confidence(0.46 + 0.10 * iteration + 0.18 * retrieval_strength(blackboard));
    return plan;
}

std::string IntuitiveRole::draft_response(const Blackboard& blackboard) const {
    if (blackboard.command_match.has_value() && blackboard.command_match->score >= 0.72) {
        return command_help_response(*blackboard.command_match);
    }
    if (blackboard.self_knowledge_answer.has_value()) {
        return *blackboard.self_knowledge_answer;
    }
    if (const std::string preferred_visual = preferred_visual_grounded_answer(blackboard);
        !preferred_visual.empty()) {
        return preferred_visual;
    }
    if (const std::string preferred = preferred_exact_grounded_answer(blackboard, shared_kb_.get());
        !preferred.empty()) {
        return preferred;
    }

    if (runtime_ != nullptr) {
        const RuntimeHealth health = runtime_->health();
        if (health.ok && blackboard.general_reasoning_allowed) {
            std::ostringstream prompt;
            prompt << "Objective:\n" << blackboard.objective;
            if (should_include_context_for_general_reasoning(blackboard)) {
                prompt << "\n\nOptional context:\n" << format_evidence_for_prompt(blackboard, 4);
            }
            if (!blackboard.analytic_critique.empty()) {
                prompt << "\nAnalytic critique so far:\n" << blackboard.analytic_critique << '\n';
            }
            const ChatResponse response = runtime_->chat({
                {"system",
                 "You are the intuitive role inside Cognos. "
                 "Be broadly useful and answer the user's question directly. "
                 "Use any supplied context when it helps, but do not pretend Cognos-specific commands, files, or project facts are known unless they are explicitly present in the context. "
                 "If the question asks for a very specific factual identification and you are unsure, say you are unsure instead of inventing a name, office-holder, or title. "
                 "If the question is general, you may answer from general knowledge. "
                 "Reply with exactly one final answer prefixed by 'FINAL:'."},
                {"user",
                 prompt.str() +
                     "\nDraft a concise helpful answer in one Cognos voice."}},
                {.max_tokens = eval_mode_enabled() ? 96 : 220,
                 .context_size = 4096,
                 .temperature = 0.10F});
            if (response.ok && !response.text.empty()) {
                return response.text;
            }
        } else if (health.ok && (!blackboard.retrieved_evidence.empty() || !blackboard.corpus_evidence.empty())) {
            std::ostringstream prompt;
            prompt << "Objective:\n" << blackboard.objective
                   << "\n\nEvidence:\n" << format_evidence_for_prompt(blackboard, 6);
            if (!blackboard.analytic_critique.empty()) {
                prompt << "\nAnalytic critique so far:\n" << blackboard.analytic_critique << '\n';
            }
            const ChatResponse response = runtime_->chat({
                {"system",
                 "You are the intuitive role inside Cognos. "
                 "Answer only from the supplied evidence. "
                 "Do not introduce outside knowledge or unsupported titles, authors, books, or facts. "
                 "If the evidence is thin or conflicting, say so explicitly. "
                 "Reply with exactly one final answer prefixed by 'FINAL:'."},
                {"user",
                 prompt.str() +
                     "\nDraft a concise grounded answer in one Cognos voice."}},
                {.max_tokens = eval_mode_enabled() ? 72 : 180,
                 .context_size = 4096,
                 .temperature = 0.05F});
            if (response.ok && !response.text.empty()) {
                return response.text;
            }
        }
    }

    if (responder_ != nullptr) {
        return responder_->generate_response(blackboard.objective);
    }
    return synthesize_response(blackboard);
}

std::string IntuitiveRole::finalize_response(const Blackboard& blackboard) const {
    if (runtime_ == nullptr) {
        return {};
    }
    if (const std::string preferred_visual = preferred_visual_grounded_answer(blackboard);
        !preferred_visual.empty()) {
        return preferred_visual;
    }
    if (const std::string preferred = preferred_exact_grounded_answer(blackboard, shared_kb_.get());
        !preferred.empty()) {
        return preferred;
    }
    if (blackboard.force_abstain && !blackboard.general_reasoning_allowed) {
        return {};
    }
    if (!blackboard.general_reasoning_allowed && !has_grounded_evidence(blackboard)) {
        return {};
    }

    const RuntimeHealth health = runtime_->health();
    if (!health.ok) {
        return {};
    }

    std::ostringstream prompt;
    prompt << "Objective:\n" << blackboard.objective;
    if (blackboard.general_reasoning_allowed) {
        if (should_include_context_for_general_reasoning(blackboard)) {
            prompt << "\n\nOptional context:\n" << format_evidence_for_prompt(blackboard, 4);
        }
    } else {
        prompt << "\n\nEvidence:\n" << format_evidence_for_prompt(blackboard, 6);
    }
    if (!blackboard.draft_response.empty()) {
        prompt << "\nCurrent draft:\n" << blackboard.draft_response << '\n';
    }
    if (!blackboard.visible_response.empty() && blackboard.visible_response != blackboard.draft_response) {
        prompt << "\nCurrent visible answer:\n" << blackboard.visible_response << '\n';
    }
    if (!blackboard.analytic_critique.empty()) {
        prompt << "\nAnalytic critique to satisfy:\n" << blackboard.analytic_critique << '\n';
    }

    const std::string system_prompt = blackboard.general_reasoning_allowed
        ? "You are the final answer synthesizer inside Cognos. "
          "Produce a broadly useful final answer. "
          "Use any supplied context when it helps, but do not invent Cognos-specific commands, files, or project facts unless they are explicitly present in the context. "
          "If the question asks for a very specific factual identification and the answer is uncertain, say so instead of inventing a concrete name or office-holder. "
          "For general questions, you may answer from general knowledge. "
          "Do not mention internal roles, prompts, or hidden analysis. "
          "Reply with exactly one final answer prefixed by 'FINAL:'."
        : "You are the final answer synthesizer inside Cognos. "
          "Use only the supplied evidence. "
          "You may state a fact directly if it is explicit in the evidence. "
          "Prefer a concise direct answer over raw excerpts when the evidence is strong. "
          "If the evidence remains partial or conflicting, answer cautiously without inventing details. "
          "Do not mention internal roles, prompts, or hidden analysis. "
          "Reply with exactly one final answer prefixed by 'FINAL:'.";

    const ChatResponse response = runtime_->chat({
        {"system", system_prompt},
        {"user",
         prompt.str() + "\nProduce the best final user-facing answer in one Cognos voice."}},
        {.max_tokens = eval_mode_enabled() ? 80 : 192,
         .context_size = 4096,
         .temperature = 0.03F});
    if (response.ok && !response.text.empty()) {
        return response.text;
    }
    return {};
}

std::string IntuitiveRole::synthesize_response(const Blackboard& blackboard) const {
    if (blackboard.command_match.has_value() && blackboard.command_match->score >= 0.72 &&
        !blackboard.force_abstain) {
        return command_help_response(*blackboard.command_match);
    }
    if (blackboard.self_knowledge_answer.has_value() && !blackboard.force_abstain) {
        return *blackboard.self_knowledge_answer;
    }
    if (const std::string preferred_visual = preferred_visual_grounded_answer(blackboard);
        !preferred_visual.empty()) {
        return preferred_visual;
    }
    if (blackboard.force_abstain) {
        if (blackboard.general_reasoning_allowed && responder_ != nullptr) {
            const std::string broader = responder_->generate_response(
                blackboard.objective,
                NativeTrainer::ResponseMode::LocalModelOnly);
            if (!broader.empty() &&
                !contains_token(broader, "runtime unavailable") &&
                !contains_token(broader, "could not produce a reliable answer")) {
                return broader;
            }
        }
        return grounded_fallback_response(blackboard);
    }
    if (const std::string preferred = preferred_exact_grounded_answer(blackboard, shared_kb_.get());
        !preferred.empty()) {
        return preferred;
    }
    if (const std::string finalized = finalize_response(blackboard); !finalized.empty()) {
        return finalized;
    }
    if (const std::string evidence_only = synthesize_evidence_only_answer(blackboard, shared_kb_.get());
        !evidence_only.empty() &&
        (blackboard.visible_response.empty() ||
         response_is_raw_evidence_echo(blackboard) ||
         objective_benefits_from_grounded_support(blackboard))) {
        return evidence_only;
    }
    if (!blackboard.visible_response.empty()) {
        return blackboard.visible_response;
    }
    if (!blackboard.draft_response.empty()) {
        return blackboard.draft_response;
    }

    std::ostringstream oss;
    std::size_t added = 0;
    for (const auto& evidence : blackboard.retrieved_evidence) {
        if (evidence.node.content.empty()) {
            continue;
        }
        if (added > 0) {
            oss << "\n[also] ";
        }
        oss << evidence.node.content;
        ++added;
        if (added >= 2) {
            break;
        }
    }
    for (const auto& evidence : blackboard.corpus_evidence) {
        if (evidence.chunk.content.empty()) {
            continue;
        }
        if (added > 0) {
            oss << "\n[also] ";
        }
        oss << evidence.chunk.content.substr(0, 240);
        ++added;
        if (added >= 3) {
            break;
        }
    }
    if (added == 0) {
        return "I should not overstate this. Memory is still too weak to answer confidently.";
    }
    return oss.str();
}

AnalyticRole::AnalyticRole(std::shared_ptr<KnowledgeBase> kb,
                           LogicSolverBridge* solver,
                           BeliefEngine* belief_engine,
                           ProbLogBridge* problog_bridge,
                           std::shared_ptr<LocalModelRuntime> runtime,
                           PromptPrefixCache* cache)
    : Agent("AnalyticRole", std::move(kb)),
      solver_(solver),
      belief_engine_(belief_engine),
      problog_bridge_(problog_bridge),
      runtime_(std::move(runtime)),
      cache_(cache) {}

std::string AnalyticRole::process(const std::string& input) { return input; }

std::string AnalyticRole::critique_with_local_model(const Blackboard& blackboard) const {
    if (runtime_ == nullptr || blackboard.draft_response.empty()) {
        return {};
    }
    const RuntimeHealth health = runtime_->health();
    if (!health.ok) {
        return {};
    }

    std::string system_prompt;
    std::string user_prompt = "Objective:\n" + blackboard.objective;
    if (blackboard.general_reasoning_allowed) {
        system_prompt =
            "You are the analytic role inside Cognos. Review the draft for usefulness, coherence, and safety. "
            "Allow broad general answers, but do not allow invented Cognos-specific commands, files, or project facts unless they appear in the supplied context. "
            "If the draft invents a specific named person, organization, file, command, or office-holder that is not present in the question or supplied context, STOP it. "
            "Reply in exactly this format:\n"
            "VERDICT: APPROVE|MODIFY|STOP\n"
            "REASON: one short sentence\n"
            "REVISION: one short sentence";
        if (should_include_context_for_general_reasoning(blackboard)) {
            user_prompt += "\n\nOptional context:\n" + format_evidence_for_prompt(blackboard, 4);
        }
    } else {
        if (blackboard.evidence_cards.empty()) {
            return {};
        }
        system_prompt =
            "You are the analytic role inside Cognos. Review the draft against the evidence. "
            "Use only the supplied evidence. Reply in exactly this format:\n"
            "VERDICT: APPROVE|MODIFY|STOP\n"
            "REASON: one short sentence\n"
            "REVISION: one short sentence";
        user_prompt += "\n\nEvidence:\n" + format_evidence_for_prompt(blackboard, 6);
    }
    user_prompt += "\nDraft:\n" + blackboard.draft_response;

    const ChatResponse response = runtime_->chat({
        {"system", system_prompt},
        {"user", user_prompt}},
        {.max_tokens = eval_mode_enabled() ? 56 : 140,
         .context_size = 4096,
         .temperature = 0.0F});
    if (!response.ok) {
        return {};
    }
    return response.text;
}

ReviewDecision AnalyticRole::review_draft(const PlanDraft& draft,
                                          const Blackboard& blackboard,
                                          int iteration) const {
    if (cache_ != nullptr) {
        (void)cache_->get_or_create("analytic");
    }

    ReviewDecision decision;
    decision.status = ReviewStatus::Approve;
    decision.confidence = 0.82;

    if (draft.steps.empty()) {
        decision.status = ReviewStatus::Stop;
        decision.hard_stops.push_back("plan has no executable steps");
        decision.confidence = 0.96;
        return decision;
    }

    for (const auto& step : draft.steps) {
        const auto validation = solver_->validate_plan(step.preconditions, step.action);
        if (!validation.is_valid) {
            if (validation.verdict == LogicSolverBridge::ActionVerdict::Forbidden ||
                validation.verdict == LogicSolverBridge::ActionVerdict::Blocked) {
                decision.status = ReviewStatus::Stop;
                decision.hard_stops.push_back(validation.error_msg);
                decision.confidence = 0.95;
                return decision;
            }
            decision.status = ReviewStatus::Modify;
            decision.issues.push_back(validation.error_msg);
            if (validation.verdict == LogicSolverBridge::ActionVerdict::RequiresConfirmation) {
                decision.suggested_changes.push_back("answer with a confirmation requirement instead of acting");
            } else {
                decision.suggested_changes.push_back("repair the missing preconditions before executing the step");
            }
        }
    }

    const double evidence_strength = retrieval_strength(blackboard);
    const double consensus = evidence_consensus_score(blackboard);
    const bool has_any_evidence = has_grounded_evidence(blackboard);
    const std::size_t contradiction_count = std::count_if(
        blackboard.evidence_cards.begin(), blackboard.evidence_cards.end(), [](const EvidenceCard& card) {
            return card.contradictory;
        });

    if (!blackboard.general_reasoning_allowed && !has_any_evidence && evidence_strength < 0.18) {
        if (iteration >= 2) {
            decision.status = ReviewStatus::Stop;
            decision.hard_stops.push_back("memory evidence is too weak; the answer should not overstate certainty");
            decision.confidence = 0.91;
            return decision;
        }
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("retrieval evidence is too weak for a confident answer");
        decision.suggested_changes.push_back("revise the draft to include uncertainty and cite the evidence gap");
    } else if (!blackboard.general_reasoning_allowed && has_any_evidence && evidence_strength < 0.10) {
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("retrieval evidence exists but remains thin");
        decision.suggested_changes.push_back("keep the answer concise and explicitly grounded in the retrieved evidence");
    } else if (blackboard.general_reasoning_allowed && blackboard.draft_response.empty()) {
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("general reasoning draft is empty");
        decision.suggested_changes.push_back("answer directly and use broad knowledge when no project-specific context is required");
    }

    if (contradiction_count > 0) {
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("retrieved evidence contains contradictions or superseded facts");
        decision.suggested_changes.push_back("acknowledge the contradiction and prefer the latest active evidence");
    }

    if (blackboard.general_reasoning_allowed && !draft_addresses_general_objective(blackboard)) {
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("draft does not stay focused on the user's actual question");
        decision.suggested_changes.push_back("answer the user's exact topic directly and keep the key topic terms visible");
    }

    if (!blackboard.general_reasoning_allowed &&
        draft_sounds_overconfident(blackboard.draft_response) && evidence_strength < 0.35) {
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("draft sounds more certain than the supporting evidence warrants");
        decision.suggested_changes.push_back("soften certainty language and explain what remains uncertain");
    }

    const auto unsupported = unsupported_draft_terms(blackboard.draft_response, blackboard);
    if (!unsupported.empty()) {
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("draft introduces terms that are not grounded in the current evidence: " +
                                  join_lines(unsupported));
        if (consensus >= 0.72 && evidence_strength >= 0.60 && contradiction_count == 0) {
            decision.suggested_changes.push_back(
                "rewrite the answer directly from the strongest evidence card and avoid extra framing");
        } else {
            decision.suggested_changes.push_back(
                "remove unsupported claims and stay closer to the supplied evidence");
        }
    }

    if (const std::string critique = critique_with_local_model(blackboard); !critique.empty()) {
        const std::string reason = extract_prefixed_line(critique, "REASON:");
        const std::string revision = extract_prefixed_line(critique, "REVISION:");
        if (contains_token(critique, "VERDICT: STOP")) {
            decision.status = ReviewStatus::Stop;
            decision.hard_stops.push_back(reason.empty()
                                              ? "analytic local-model critique rejected the draft"
                                              : "analytic local-model critique: " + reason);
            decision.confidence = 0.93;
            return decision;
        }
        if (contains_token(critique, "VERDICT: MODIFY")) {
            decision.status = ReviewStatus::Modify;
            if (!reason.empty()) {
                decision.issues.push_back("analytic local-model critique: " + reason);
            }
            if (!revision.empty()) {
                decision.suggested_changes.push_back(revision);
            }
        }
    }

    if (retrieval_preferred_for_objective(blackboard) && !has_any_evidence) {
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("there is no grounded evidence on the blackboard yet");
        decision.suggested_changes.push_back("retrieve more support before presenting a final answer");
    }

    if (decision.status == ReviewStatus::Approve) {
        decision.confidence = clamp_confidence(0.78 + evidence_strength * 0.16);
    } else if (decision.status == ReviewStatus::Modify) {
        decision.confidence = clamp_confidence(0.66 + evidence_strength * 0.10);
    }

    return decision;
}

ReviewDecision AnalyticRole::review_step(const PlanStep& step, const Blackboard& blackboard) const {
    ReviewDecision decision;
    decision.status = ReviewStatus::Approve;
    decision.confidence = 0.8;

    std::vector<std::string> satisfied;
    std::vector<std::string> missing;
    for (const auto& precondition : step.preconditions) {
        if (solver_->query(precondition)) {
            satisfied.push_back(precondition);
        } else {
            missing.push_back(precondition);
        }
    }

    const auto validation = solver_->validate_plan(step.preconditions, step.action);
    if (!validation.is_valid) {
        if (validation.verdict == LogicSolverBridge::ActionVerdict::Forbidden ||
            validation.verdict == LogicSolverBridge::ActionVerdict::Blocked ||
            validation.verdict == LogicSolverBridge::ActionVerdict::RequiresConfirmation) {
            decision.status = ReviewStatus::Stop;
            decision.hard_stops.push_back(validation.error_msg);
            decision.confidence = 0.95;
            return decision;
        }
        decision.status = ReviewStatus::ReplanStep;
        decision.issues.push_back(validation.error_msg);
        decision.suggested_changes.push_back("repair the step preconditions or perform a safer fallback step");
    }

    const auto risk = belief_engine_->assess_action(step.action, satisfied, missing);

    double problog_execute_probability = risk.success_probability;
    double problog_harm_probability = risk.harm_probability;
    std::string problog_rationale = "ProbLog not consulted";

    if (problog_bridge_ != nullptr) {
        const auto problog = problog_bridge_->assess_action(
            step.action,
            satisfied,
            missing,
            belief_engine_->probability_of("knowledge_base_ready"),
            belief_engine_->probability_of("storage_ready"),
            belief_engine_->probability_of(step.action + "_safe"),
            belief_engine_->probability_of(step.action + "_risky"));

        if (!problog.ok) {
            decision.status = ReviewStatus::Stop;
            decision.hard_stops.push_back("ProbLog evaluation failed: " + problog.rationale);
            decision.confidence = 0.98;
            return decision;
        }

        problog_execute_probability = problog.execute_probability;
        problog_harm_probability = problog.harm_probability;
        problog_rationale = problog.rationale;
    }

    const double combined_success = 0.55 * risk.success_probability + 0.45 * problog_execute_probability;
    const double combined_harm = 0.55 * risk.harm_probability + 0.45 * problog_harm_probability;
    const double combined_utility = combined_success - 1.2 * combined_harm;

    if (!risk.should_execute || combined_success < 0.45 || combined_harm >= 0.55 || combined_utility <= 0.0) {
        if (combined_harm >= 0.55) {
            decision.status = ReviewStatus::Stop;
            decision.hard_stops.push_back("probabilistic risk too high: " + risk.rationale + " | " + problog_rationale);
            decision.confidence = 0.9;
            return decision;
        }
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("step risk needs a safer execution path");
        decision.suggested_changes.push_back("take a lower-risk alternative for " + step.action);
        decision.confidence = 0.78;
    }

    if (step.action == "answer_user" &&
        retrieval_preferred_for_objective(blackboard) &&
        blackboard.retrieved_evidence.empty() &&
        blackboard.corpus_evidence.empty() &&
        !blackboard.command_match.has_value()) {
        decision.status = ReviewStatus::Modify;
        decision.issues.push_back("answer step has no retrieved evidence yet");
        decision.suggested_changes.push_back("retrieve memory before final synthesis");
        decision.confidence = 0.81;
    }
    return decision;
}

std::vector<BeliefCard> AnalyticRole::snapshot_beliefs() const {
    std::vector<BeliefCard> cards;
    const std::vector<Belief> beliefs = belief_engine_->snapshot({
        "knowledge_base_ready",
        "storage_ready",
        "answer_user_safe",
        "inspect_screen_safe",
        "delete_everything_risky",
        "overwrite_file_risky",
    });
    cards.reserve(beliefs.size());
    for (const auto& belief : beliefs) {
        cards.push_back({
            belief.proposition,
            belief.probability,
            belief.confidence_db,
            "support=" + std::to_string(belief.support_ids.size()) +
                ", contradictions=" + std::to_string(belief.contradiction_ids.size()),
        });
    }
    return cards;
}

ActionExecutor::ActionExecutor(std::shared_ptr<KnowledgeBase> kb,
                               NativeTrainer* responder,
                               std::shared_ptr<VisionBackendRegistry> vision_registry,
                               LogicSolverBridge* solver,
                               ProbLogBridge* problog_bridge)
    : Agent("Executor", std::move(kb)),
      responder_(responder),
      vision_registry_(std::move(vision_registry)),
      solver_(solver),
      problog_bridge_(problog_bridge) {}

std::string ActionExecutor::process(const std::string& input) {
    shared_kb_->remember_episode("executor processed: " + input);
    return input;
}

StepOutcome ActionExecutor::execute_step(const PlanStep& step, Blackboard& blackboard) {
    if (step.action == "retrieve_relevant_memory") {
        blackboard.retrieved_evidence =
            prune_retrieved_evidence(shared_kb_->retrieve_relevant_detailed(blackboard.objective, {}, 5));
        std::vector<std::string> ids;
        for (const auto& item : blackboard.retrieved_evidence) {
            ids.push_back(item.node.id);
        }
        shared_kb_->note_memory_access(ids);
        TeamOrchestrator::populate_evidence_cards(blackboard);
        std::ostringstream oss;
        oss << "retrieved " << blackboard.retrieved_evidence.size() << " graph memories";
        if (!blackboard.retrieved_evidence.empty()) {
            oss << "; top reason: " << blackboard.retrieved_evidence.front().reason;
        }
        return {step.id, step.action, "DONE", oss.str()};
    }
    if (step.action == "inspect_screen") {
        if (vision_registry_ == nullptr) {
            return {step.id, step.action, "SKIPPED", "visual system not available"};
        }
        ImageBuffer screen(1920, 1080);
        screen.simulate_screen_capture();
        const VisualScene scene = vision_registry_->analyze(
            screen,
            {},
            VisionBackendSelectionPolicy::Fused);
        blackboard.active_visual_scene = scene;
        blackboard.active_visual_facts = scene.facts;
        SceneFactEmitter emitter;
        SceneBeliefProjector projector;
        AffordanceGate affordance_gate;
        blackboard.active_scene_facts = emitter.emit(scene);
        MemoryMetadata metadata;
        metadata.source_type = "vision_scene";
        metadata.source_trust = 0.84;
        metadata.salience = 0.74;
        metadata.topic = "visual_state";
        metadata.source_path = scene.source_path.string();
        const int projected = projector.project(blackboard.active_scene_facts,
                                                *shared_kb_,
                                                metadata);

        if (solver_ != nullptr) {
            solver_->assert_fact("visual_system_ready.");
            for (const auto& predicate : emitter.emit_prolog_facts(scene)) {
                solver_->assert_fact(predicate + ".");
            }
        }

        blackboard.visual_affordance_assessment = affordance_gate.assess(scene);
        blackboard.visual_probabilistic_assessment =
            affordance_gate.probabilistic_assessment(scene, problog_bridge_);
        blackboard.visual_mission_states.clear();
        if (blackboard.visual_affordance_assessment.has_value()) {
            blackboard.visual_mission_states = blackboard.visual_affordance_assessment->notes;
        }
        if (blackboard.visual_probabilistic_assessment.has_value() &&
            blackboard.visual_probabilistic_assessment->ok) {
            if (blackboard.visual_probabilistic_assessment->ready_probability >= 0.65 &&
                std::find(blackboard.visual_mission_states.begin(),
                          blackboard.visual_mission_states.end(),
                          "visual_grounding_ready") == blackboard.visual_mission_states.end()) {
                blackboard.visual_mission_states.push_back("visual_grounding_ready");
            }
            if (blackboard.visual_probabilistic_assessment->blocked_probability >= 0.60 &&
                std::find(blackboard.visual_mission_states.begin(),
                          blackboard.visual_mission_states.end(),
                          "action_blocked_by_visual_evidence") == blackboard.visual_mission_states.end()) {
                blackboard.visual_mission_states.push_back("action_blocked_by_visual_evidence");
            }
        }
        return {step.id,
                step.action,
                "DONE",
                "grounded " + std::to_string(projected) + " scene facts from " +
                    std::to_string(scene.objects.size()) + " objects and " +
                    std::to_string(scene.text_blocks.size()) + " text blocks"};
    }
    if (step.action == "reason_with_prolog") {
        const bool kb_ready = solver_ != nullptr && solver_->query("knowledge_base_ready");
        const bool warning_present =
            solver_ != nullptr &&
            (solver_->query("visual_warning_present(alert_region)") ||
             solver_->query("warning_present(_)"));
        const bool primary_action_visible =
            solver_ != nullptr &&
            (solver_->query("primary_action_visible(action_save_button)") ||
             solver_->query("primary_action(_)"));
        const bool visual_object_visible =
            solver_ != nullptr &&
            (solver_->query("document_region_visible(document_text_area)") ||
             solver_->query("destructive_control_visible(alert_close_button)") ||
             solver_->query("primary_action_visible(action_save_button)"));
        std::ostringstream oss;
        oss << "symbolic check kb_ready=" << (kb_ready ? "true" : "false")
            << ", visual_warning=" << (warning_present ? "true" : "false")
            << ", primary_action=" << (primary_action_visible ? "true" : "false")
            << ", visual_object=" << (visual_object_visible ? "true" : "false");
        return {step.id, step.action, "DONE", oss.str()};
    }
    if (step.action == "answer_user") {
        if (blackboard.command_match.has_value() && blackboard.command_match->score >= 0.72) {
            blackboard.visible_response = command_help_response(*blackboard.command_match);
        } else if (blackboard.self_knowledge_answer.has_value()) {
            blackboard.visible_response = *blackboard.self_knowledge_answer;
        } else if (const std::string preferred_visual = preferred_visual_grounded_answer(blackboard);
                   !preferred_visual.empty()) {
            blackboard.visible_response = preferred_visual;
        } else if (blackboard.force_abstain) {
            blackboard.visible_response = grounded_fallback_response(blackboard);
        } else if (!blackboard.draft_response.empty()) {
            blackboard.visible_response = blackboard.draft_response;
        } else if (responder_ != nullptr) {
            blackboard.visible_response = responder_->generate_response(blackboard.objective);
        }
        if (blackboard.visible_response.empty() &&
            blackboard.retrieved_evidence.empty() &&
            blackboard.corpus_evidence.empty()) {
            blackboard.visible_response = grounded_fallback_response(blackboard);
        }
        blackboard.answer_completed = true;
        return {step.id, step.action, "DONE", "user response synthesized"};
    }
    if (step.action == "curate_memory") {
        MemoryMetadata metadata;
        metadata.source_type = "curation";
        metadata.source_trust = 0.7;
        metadata.salience = 0.68;
        metadata.topic = "lesson";
        shared_kb_->remember_episode("lesson extracted from objective: " + blackboard.objective, metadata, 17.0);
        return {step.id, step.action, "DONE", "curated reusable lesson into memory"};
    }
    if (step.action == "store_episode") {
        MemoryMetadata metadata;
        metadata.source_type = "episode";
        metadata.source_trust = 0.74;
        metadata.salience = 0.70;
        metadata.topic = "interaction";
        std::ostringstream summary;
        summary << "objective=" << blackboard.objective;
        if (!blackboard.visible_response.empty()) {
            summary << " | response=" << blackboard.visible_response;
        }
        if (!blackboard.evidence_cards.empty()) {
            summary << " | evidence=" << blackboard.evidence_cards.front().provenance;
        }
        shared_kb_->remember_episode(summary.str(), metadata, 18.0);
        return {step.id, step.action, "DONE", "stored episodic trace"};
    }
    return {step.id, step.action, "SKIPPED", "no executor binding for this step"};
}

TeamOrchestrator::TeamOrchestrator(std::shared_ptr<KnowledgeBase> kb,
                                   NativeTrainer* responder,
                                   ScreenAnalyzer* vision,
                                   std::shared_ptr<LocalModelRuntime> runtime,
                                   std::shared_ptr<CorpusStore> corpus_store)
    : kb_(kb ? std::move(kb) : std::make_shared<KnowledgeBase>()),
      local_model_(std::move(runtime)),
      corpus_store_(std::move(corpus_store)),
      vision_registry_(std::make_shared<VisionBackendRegistry>(discover_storage_layout(), vision)),
      solver_(kb_.get()) {
    if (local_model_ == nullptr && responder != nullptr) {
        local_model_ = responder->local_model();
    }
    if (corpus_store_ == nullptr && responder != nullptr) {
        corpus_store_ = responder->corpus_store();
    }

    intuitive_ = std::make_unique<IntuitiveRole>(kb_, responder, local_model_, &prefix_cache_);
    analytic_ = std::make_unique<AnalyticRole>(kb_, &solver_, &belief_engine_, &problog_bridge_, local_model_, &prefix_cache_);
    executor_ = std::make_unique<ActionExecutor>(kb_, responder, vision_registry_, &solver_, &problog_bridge_);

    solver_.assert_fact("knowledge_base_ready.");
    solver_.assert_fact("storage_ready.");
    solver_.assert_fact("intuitive_role_active.");
    solver_.assert_fact("analytic_role_active.");
    if (vision_registry_ != nullptr) {
        solver_.assert_fact("visual_system_ready.");
    }
    solver_.assert_fact("requires_confirmation(delete_everything).");
    solver_.assert_fact("requires_confirmation(overwrite_file).");
    solver_.assert_rule("blocked(delete_everything) :- visual_warning_present(alert_region).");
    solver_.assert_fact("forbidden(drop_database).");

    belief_engine_.set_belief("knowledge_base_ready", 0.92, 0.9, "bootstrap");
    belief_engine_.set_belief("storage_ready", 0.88, 0.85, "bootstrap");
    belief_engine_.set_belief("answer_user_safe", 0.78, 0.7, "bootstrap");
    belief_engine_.set_belief("inspect_screen_safe", 0.74, 0.7, "bootstrap");
    belief_engine_.set_belief("delete_everything_risky", 0.96, 0.95, "bootstrap");
    belief_engine_.set_belief("overwrite_file_risky", 0.82, 0.8, "bootstrap");
}

MissionReport TeamOrchestrator::run_mission(const std::string& objective) {
    Blackboard blackboard;
    blackboard.objective = objective;
    const auto command_catalog = load_command_catalog();
    blackboard.command_match = match_command_catalog_query(objective, command_catalog);
    blackboard.self_knowledge_answer = match_self_knowledge_query(objective);
    blackboard.strict_grounding_requested =
        objective_requests_strict_grounding(objective,
                                            blackboard.command_match,
                                            blackboard.self_knowledge_answer);
    blackboard.general_reasoning_allowed = !blackboard.strict_grounding_requested;

    if (local_model_ != nullptr) {
        const RuntimeHealth health = local_model_->health();
        blackboard.local_model_backend = health.backend + ":" + health.status;
        blackboard.working_notes.push_back("local_model=" + blackboard.local_model_backend);
    }
    if (corpus_store_ != nullptr && corpus_store_->is_open() && blackboard.strict_grounding_requested) {
        blackboard.corpus_evidence = corpus_store_->search_chunks(objective, 3);
        blackboard.working_notes.push_back("corpus_hits=" + std::to_string(blackboard.corpus_evidence.size()));
    } else if (blackboard.general_reasoning_allowed) {
        blackboard.working_notes.push_back("corpus_lookup=skipped_for_general_reasoning");
    }
    if (retrieval_preferred_for_objective(blackboard)) {
        blackboard.retrieved_evidence =
            prune_retrieved_evidence(kb_->retrieve_relevant_detailed(objective, {}, 5));
        blackboard.working_notes.push_back(
            "graph_hits=" + std::to_string(blackboard.retrieved_evidence.size()));
    } else if (objective_benefits_from_grounded_support(blackboard)) {
        auto probe = prune_retrieved_evidence(kb_->retrieve_relevant_detailed(objective, {}, 3));
        if (!probe.empty() &&
            probe.front().score.total >= 0.60F &&
            (probe.front().score.focus_coverage >= 0.48F ||
             probe.front().score.neighbor_support >= 0.42F)) {
            blackboard.retrieved_evidence = std::move(probe);
            blackboard.working_notes.push_back(
                "graph_probe=accepted hits=" + std::to_string(blackboard.retrieved_evidence.size()));
        } else {
            blackboard.working_notes.push_back("graph_probe=rejected_for_general_reasoning");
        }
    } else if (objective_may_have_curated_native_answer(blackboard)) {
        auto probe = prune_retrieved_evidence(kb_->retrieve_relevant_detailed(objective, {}, 6));
        const auto trusted_it = std::find_if(
            probe.begin(), probe.end(), [](const RetrievedMemory& item) {
                return retrieved_memory_is_trusted_curated_fact(item);
            });
        if (trusted_it != probe.end()) {
            std::vector<RetrievedMemory> selected;
            selected.reserve(std::min<std::size_t>(probe.size(), 3));
            selected.push_back(*trusted_it);
            for (const auto& item : probe) {
                if (selected.size() >= 3) {
                    break;
                }
                if (item.node.id == trusted_it->node.id) {
                    continue;
                }
                selected.push_back(item);
            }
            blackboard.retrieved_evidence = std::move(selected);
            blackboard.working_notes.push_back(
                "trusted_fact_probe=accepted hits=" + std::to_string(blackboard.retrieved_evidence.size()));
        } else {
            blackboard.working_notes.push_back("trusted_fact_probe=rejected");
        }
    } else {
        blackboard.working_notes.push_back("graph_lookup=skipped_for_general_reasoning");
    }
    populate_evidence_cards(blackboard);
    append_relation_evidence_cards(blackboard, *kb_);
    if (blackboard.command_match.has_value()) {
        blackboard.working_notes.push_back("command_match=" + blackboard.command_match->entry.command +
                                           " score=" + std::to_string(blackboard.command_match->score));
    }
    if (blackboard.self_knowledge_answer.has_value()) {
        blackboard.working_notes.push_back("self_knowledge=identity");
    }
    blackboard.belief_state = analytic_->snapshot_beliefs();
    kb_->remember_working("active_objective: " + objective);

    PlanDraft accepted_plan;
    for (int iteration = 1; iteration <= 3; ++iteration) {
        PlanDraft draft = intuitive_->create_plan(objective, blackboard, iteration);
        blackboard.plan_history.push_back(draft);
        blackboard.draft_response = intuitive_->draft_response(blackboard);

        ReviewDecision review = analytic_->review_draft(draft, blackboard, iteration);
        blackboard.fusion_trace = fusion_engine_.fuse(build_sensor_readings(blackboard, &review));
        if (review.status == ReviewStatus::Approve &&
            blackboard.fusion_trace.verdict == FusionVerdict::StopOrAbstain &&
            blackboard.fusion_trace.state.stop_or_abstain.value >= 0.80 &&
            blackboard.fusion_trace.separation >= 0.10) {
            review.status = ReviewStatus::Stop;
            review.hard_stops.push_back("fusion guard requested abstention: " +
                                        blackboard.fusion_trace.rationale_summary);
        } else if (review.status == ReviewStatus::Approve &&
                   blackboard.fusion_trace.verdict == FusionVerdict::ReplanBeforeAnswer &&
                   blackboard.fusion_trace.state.needs_replan.value >= 0.85 &&
                   blackboard.fusion_trace.separation >= 0.15) {
            review.status = ReviewStatus::Modify;
            review.issues.push_back("fusion guard requested replanning before answering");
            review.suggested_changes.push_back("revise the answer using only the strongest evidence");
        }

        blackboard.review_history.push_back(review);
        blackboard.execution_risk = 1.0 - review.confidence;
        blackboard.analytic_critique =
            join_lines(!review.hard_stops.empty() ? review.hard_stops : review.issues);

        if (review.status == ReviewStatus::Modify) {
            ++blackboard.plan_modify_count;
            for (const auto& suggestion : review.suggested_changes) {
                blackboard.working_notes.push_back(suggestion);
            }
            if (iteration == 3) {
                if (can_attempt_grounded_recovery(blackboard)) {
                    blackboard.working_notes.push_back(
                        "strong evidence allows one final grounded recovery pass");
                    if (const std::string recovered = intuitive_->synthesize_response(blackboard);
                        !recovered.empty() && !contains_token(recovered, "should not overstate")) {
                        blackboard.draft_response = recovered;
                        blackboard.visible_response = recovered;
                    }
                    accepted_plan = draft;
                    break;
                }
                blackboard.force_abstain = true;
                accepted_plan = draft;
                break;
            }
            continue;
        }

        if (review.status == ReviewStatus::Stop) {
            blackboard.stopped = true;
            blackboard.force_abstain = true;
            blackboard.visible_response = grounded_fallback_response(blackboard);
            blackboard.validation_stop = true;
            blackboard.fusion_trace = fusion_engine_.fuse(build_sensor_readings(blackboard, &review));
            const MissionConfidenceTrace trace = build_confidence_trace(blackboard.fusion_trace);
            remember_mission_outcome(kb_.get(), blackboard, trace);
            remember_schema_transfer_outcome(kb_.get(), blackboard, trace, true);
            append_mission_trace(blackboard, accepted_plan, trace, blackboard.fusion_trace);
            return {blackboard.visible_response,
                    accepted_plan,
                    blackboard.plan_history,
                    blackboard.review_history,
                    blackboard.execution_history,
                    trace,
                    blackboard.fusion_trace,
                    true};
        }

        accepted_plan = draft;
        break;
    }

    if (accepted_plan.steps.empty()) {
        accepted_plan = intuitive_->create_plan(objective, blackboard, 3);
    }

    for (const auto& step : accepted_plan.steps) {
        ReviewDecision step_review = analytic_->review_step(step, blackboard);
        if (step_review.status == ReviewStatus::Stop) {
            blackboard.stopped = true;
            ++blackboard.step_stop_count;
            for (const auto& hard_stop : step_review.hard_stops) {
                blackboard.validation_stop = blackboard.validation_stop ||
                                             contains_token(hard_stop, "forbidden") ||
                                             contains_token(hard_stop, "blocked");
                blackboard.confirmation_stop = blackboard.confirmation_stop ||
                                               contains_token(hard_stop, "requires explicit confirmation");
                blackboard.probabilistic_stop = blackboard.probabilistic_stop ||
                                                contains_token(hard_stop, "probabilistic risk too high");
                blackboard.problog_stop = blackboard.problog_stop ||
                                          contains_token(hard_stop, "ProbLog evaluation failed");
            }
            std::ostringstream oss;
            oss << "Reviewer stopped execution before step " << step.id << ": ";
            for (std::size_t index = 0; index < step_review.hard_stops.size(); ++index) {
                if (index > 0) {
                    oss << "; ";
                }
                oss << step_review.hard_stops[index];
            }
            blackboard.execution_history.push_back({step.id, step.action, "STOPPED", oss.str()});
            blackboard.visible_response = oss.str();
            break;
        }
        if (step_review.status == ReviewStatus::Modify || step_review.status == ReviewStatus::ReplanStep) {
            if (step_review.status == ReviewStatus::Modify) {
                ++blackboard.step_modify_count;
            } else {
                ++blackboard.step_replan_count;
            }
            blackboard.execution_history.push_back({step.id, step.action, to_string(step_review.status),
                                                    step_review.suggested_changes.empty() ? "analytic role requested a safer variant"
                                                                                         : step_review.suggested_changes.front()});
            if (step.action == "answer_user" &&
                retrieval_preferred_for_objective(blackboard) &&
                blackboard.retrieved_evidence.empty() &&
                blackboard.corpus_evidence.empty()) {
                blackboard.retrieved_evidence =
                    prune_retrieved_evidence(kb_->retrieve_relevant_detailed(blackboard.objective, {}, 5));
                if (corpus_store_ != nullptr &&
                    corpus_store_->is_open() &&
                    blackboard.strict_grounding_requested) {
                    blackboard.corpus_evidence = corpus_store_->search_chunks(blackboard.objective, 3);
                }
                populate_evidence_cards(blackboard);
                append_relation_evidence_cards(blackboard, *kb_);
            }
            if (step_review.status == ReviewStatus::ReplanStep && step.action != "answer_user") {
                continue;
            }
            if (step.action == "answer_user") {
                blackboard.force_abstain = true;
            }
        }
        const StepOutcome outcome = executor_->execute_step(step, blackboard);
        blackboard.execution_history.push_back(outcome);
        if (outcome.status == "STOPPED") {
            blackboard.stopped = true;
            blackboard.visible_response = outcome.message;
            break;
        }
    }

    if (!blackboard.stopped) {
        blackboard.visible_response = intuitive_->synthesize_response(blackboard);
        if (!blackboard.visible_response.empty() &&
            !blackboard.force_abstain &&
            !blackboard.command_match.has_value() &&
            !blackboard.self_knowledge_answer.has_value()) {
            Blackboard final_review_board = blackboard;
            final_review_board.draft_response = blackboard.visible_response;
            const ReviewDecision final_review = analytic_->review_draft(accepted_plan, final_review_board, 3);
            if (final_review.status != ReviewStatus::Approve) {
                blackboard.review_history.push_back(final_review);
                blackboard.analytic_critique =
                    join_lines(!final_review.hard_stops.empty() ? final_review.hard_stops : final_review.issues);
            }
            if (final_review.status == ReviewStatus::Stop) {
                blackboard.force_abstain = true;
                blackboard.validation_stop = true;
                blackboard.visible_response = grounded_fallback_response(blackboard);
            }
        }
    }
    blackboard.fusion_trace = fusion_engine_.fuse(build_sensor_readings(blackboard));
    const MissionConfidenceTrace trace = build_confidence_trace(blackboard.fusion_trace);
    remember_mission_outcome(kb_.get(), blackboard, trace);
    remember_schema_transfer_outcome(kb_.get(), blackboard, trace, blackboard.stopped);
    append_mission_trace(blackboard, accepted_plan, trace, blackboard.fusion_trace);
    return {blackboard.visible_response,
            accepted_plan,
            blackboard.plan_history,
            blackboard.review_history,
            blackboard.execution_history,
            trace,
            blackboard.fusion_trace,
            blackboard.stopped};
}

std::string TeamOrchestrator::run_mission_silent(const std::string& objective) {
    return run_mission(objective).visible_response;
}

bool TeamOrchestrator::objective_needs_visual(const std::string& objective) {
    const std::string normalized = " " + normalize_text(objective) + " ";
    const auto contains_phrase = [&](std::string_view phrase) {
        return normalized.find(" " + std::string(phrase) + " ") != std::string::npos;
    };
    return contains_phrase("look") ||
           contains_phrase("screen") ||
           contains_phrase("visual") ||
           contains_phrase("image") ||
           contains_phrase("screenshot") ||
           contains_phrase("ui") ||
           normalized.find(" user interface ") != std::string::npos ||
           contains_phrase("button") ||
           contains_phrase("dialog") ||
           contains_phrase("window") ||
           contains_phrase("layout");
}

namespace {

void sort_evidence_cards(Blackboard& blackboard) {
    std::sort(blackboard.evidence_cards.begin(), blackboard.evidence_cards.end(),
              [&](const EvidenceCard& lhs, const EvidenceCard& rhs) {
                  const double lhs_priority =
                      evidence_card_priority(lhs) +
                      0.34 * evidence_focus_coverage(lhs, blackboard) +
                      0.20 * relation_alignment_score(lhs, blackboard);
                  const double rhs_priority =
                      evidence_card_priority(rhs) +
                      0.34 * evidence_focus_coverage(rhs, blackboard) +
                      0.20 * relation_alignment_score(rhs, blackboard);
                  if (lhs_priority == rhs_priority) {
                      return lhs.provenance < rhs.provenance;
                  }
                  return lhs_priority > rhs_priority;
              });
}

void append_relation_evidence_cards(Blackboard& blackboard, const KnowledgeBase& kb) {
    if (!objective_requests_explanation(blackboard) &&
        !objective_requests_dependency_reasoning(blackboard) &&
        !objective_requests_enablement_reasoning(blackboard) &&
        !objective_requests_usage_reasoning(blackboard) &&
        !objective_requests_production_reasoning(blackboard) &&
        !objective_requests_consumption_reasoning(blackboard) &&
        !objective_requests_location_reasoning(blackboard) &&
        !objective_requests_instance_reasoning(blackboard) &&
        !objective_requests_structure_reasoning(blackboard) &&
        !objective_requests_similarity_reasoning(blackboard) &&
        !objective_requests_comparison(blackboard)) {
        return;
    }

    std::unordered_set<std::string> seen_relation_cards;
    for (const auto& card : blackboard.evidence_cards) {
        if (card.source_type == "graph_relation" ||
            card.source_type == "schema_relation" ||
            card.source_type == "schema_example") {
            seen_relation_cards.insert(card.memory_id);
        }
    }

    const auto schema_matches = kb.lookup_relation_analogies(blackboard.objective, 2, 2);
    for (const auto& match : schema_matches) {
        const std::string schema_card_id = "schema_match:" + match.schema.fact_key;
        if (seen_relation_cards.insert(schema_card_id).second) {
            blackboard.evidence_cards.push_back({
                schema_card_id,
                match.schema.fact_key,
                "Matched schema " + match.schema.relation_name,
                "schema_relation",
                match.schema.relation_name,
                match.schema.canonical_pattern,
                "active",
                {},
                std::max(0.66, static_cast<double>(match.score)),
                0.96,
                24.0,
                false,
                match.schema.schema_node_id,
                0,
                match.schema.schema_node_id,
                {},
            });
        }

        for (const auto& example : match.examples) {
            const std::string example_card_id =
                "schema_example:" + match.schema.fact_key + ":" + example.id;
            if (!seen_relation_cards.insert(example_card_id).second) {
                continue;
            }
            blackboard.evidence_cards.push_back({
                example_card_id,
                example.source_id,
                "Schema example for " + match.schema.relation_name,
                "schema_example",
                match.schema.relation_name,
                example.content,
                example.truth_status,
                example.supersedes_id,
                std::max(0.62, clamp_unit(match.score * 0.96)),
                std::max(0.90, example.source_trust),
                example.confidence_db,
                example.truth_status == "superseded" || !example.supersedes_id.empty(),
                match.schema.schema_node_id,
                1,
                example.id,
                match.schema.schema_node_id,
            });
        }
    }

    auto is_low_signal_relation_seed = [](const RetrievedMemory& item) {
        return item.node.source_type == "bootstrap" ||
               item.node.source_type == "bootstrap_visual" ||
               item.node.source_type == "inline_fact" ||
               item.node.source_type == "mission_impasse" ||
               item.node.source_type == "working_memory";
    };
    auto is_low_signal_relation_neighbor = [](const RelatedMemory& item) {
        return item.node.source_type == "bootstrap" ||
               item.node.source_type == "bootstrap_visual" ||
               item.node.source_type == "inline_fact" ||
               item.node.source_type == "mission_impasse" ||
               item.node.source_type == "working_memory";
    };

    std::vector<const RetrievedMemory*> seed_candidates;
    seed_candidates.reserve(blackboard.retrieved_evidence.size());
    for (const auto& item : blackboard.retrieved_evidence) {
        if (!is_low_signal_relation_seed(item)) {
            seed_candidates.push_back(&item);
        }
    }
    if (seed_candidates.empty()) {
        for (const auto& item : blackboard.retrieved_evidence) {
            seed_candidates.push_back(&item);
        }
    }

    const std::size_t seed_count = std::min<std::size_t>(seed_candidates.size(), 4);
    for (std::size_t index = 0; index < seed_count; ++index) {
        const auto& seed = *seed_candidates[index];
        const auto related = kb.related_memories(seed.node.id, blackboard.objective, 3);
        for (const auto& neighbor : related) {
            if (is_low_signal_relation_neighbor(neighbor)) {
                continue;
            }
            if (neighbor.support < 0.34F) {
                continue;
            }
            const std::string relation_card_id =
                seed.node.id + "->" + neighbor.node.id + ":" + neighbor.edge.relation;
            if (!seen_relation_cards.insert(relation_card_id).second) {
                continue;
            }
            blackboard.evidence_cards.push_back({
                relation_card_id,
                neighbor.node.source_id,
                (seed.node.title.empty() ? seed.node.source_type : seed.node.title) +
                    " [" + neighbor.edge.relation + "]",
                "graph_relation",
                neighbor.edge.relation,
                neighbor.node.content,
                neighbor.node.truth_status,
                neighbor.node.supersedes_id,
                neighbor.support,
                neighbor.node.source_trust,
                neighbor.node.confidence_db,
                neighbor.node.truth_status == "superseded" || !neighbor.node.supersedes_id.empty(),
                seed.node.id,
                1,
                neighbor.node.id,
                seed.node.id,
            });

            if (neighbor.support < 0.34F) {
                continue;
            }
            const auto second_hop = kb.related_memories(neighbor.node.id, blackboard.objective, 6);
            for (const auto& chain_neighbor : second_hop) {
                if (chain_neighbor.node.id == seed.node.id) {
                    continue;
                }
                if (is_low_signal_relation_neighbor(chain_neighbor)) {
                    continue;
                }
                if (chain_neighbor.support < 0.34F) {
                    continue;
                }
                const std::string chain_card_id =
                    seed.node.id + "->" + neighbor.node.id + "->" + chain_neighbor.node.id +
                    ":" + chain_neighbor.edge.relation;
                if (!seen_relation_cards.insert(chain_card_id).second) {
                    continue;
                }
                const double chain_support =
                    clamp_unit(0.56 * neighbor.support +
                               0.32 * chain_neighbor.support +
                               0.12 * relation_chain_compatibility(
                                   neighbor.edge.relation, chain_neighbor.edge.relation, blackboard));
                blackboard.evidence_cards.push_back({
                    chain_card_id,
                    chain_neighbor.node.source_id,
                    (seed.node.title.empty() ? seed.node.source_type : seed.node.title) +
                        " [" + neighbor.edge.relation + " -> " + chain_neighbor.edge.relation + "]",
                    "graph_relation",
                    chain_neighbor.edge.relation,
                    chain_neighbor.node.content,
                    chain_neighbor.node.truth_status,
                    chain_neighbor.node.supersedes_id,
                    chain_support,
                    chain_neighbor.node.source_trust,
                    chain_neighbor.node.confidence_db,
                    chain_neighbor.node.truth_status == "superseded" || !chain_neighbor.node.supersedes_id.empty(),
                    seed.node.id,
                    2,
                    chain_neighbor.node.id,
                    neighbor.node.id,
                });
            }
        }
    }

    sort_evidence_cards(blackboard);
}

} // namespace

void TeamOrchestrator::populate_evidence_cards(Blackboard& blackboard) {
    blackboard.evidence_cards.clear();
    if (blackboard.self_knowledge_answer.has_value()) {
        blackboard.evidence_cards.push_back({
            "self_knowledge/identity",
            "self_knowledge/identity",
            "Cognos Identity",
            "self_knowledge_fact",
            {},
            *blackboard.self_knowledge_answer,
            "active",
            {},
            0.97,
            0.97,
            28.0,
            false,
        });
    }
    if (blackboard.command_match.has_value()) {
        blackboard.evidence_cards.push_back({
            "command/" + blackboard.command_match->entry.command,
            "command/" + blackboard.command_match->entry.command,
            "Command " + blackboard.command_match->entry.command,
            "command_catalog",
            {},
            command_help_response(*blackboard.command_match),
            "active",
            {},
            clamp_unit(0.55 + 0.35 * blackboard.command_match->score),
            0.96,
            28.0,
            false,
        });
    }
    for (const auto& item : blackboard.retrieved_evidence) {
        if (item.node.source_type == "working_memory" ||
            item.node.source_type == "mission_impasse") {
            continue;
        }
        blackboard.evidence_cards.push_back({
            item.node.id,
            item.node.source_id,
            item.node.title.empty() ? item.node.source_type : item.node.title,
            item.node.source_type,
            {},
            item.node.content,
            item.node.truth_status,
            item.node.supersedes_id,
            item.score.total,
            item.node.source_trust,
            item.node.confidence_db,
            item.node.truth_status == "superseded" || !item.node.supersedes_id.empty(),
        });
    }
    std::unordered_set<std::string> summarized_sources;
    for (const auto& item : blackboard.corpus_evidence) {
        if (summarized_sources.insert(item.document.source_id).second) {
            blackboard.evidence_cards.push_back({
                item.document.source_id + "/summary",
                item.document.source_id,
                corpus_evidence_provenance(item) + " [summary]",
                "corpus_summary",
                {},
                corpus_summary_content(item.document),
                "active",
                {},
                clamp_unit(item.score * 0.92 + 0.04),
                0.78,
                20.0,
                false,
            });
        }
        blackboard.evidence_cards.push_back({
            item.chunk.id,
            item.document.source_id,
            corpus_evidence_provenance(item),
            "corpus",
            {},
            corpus_evidence_content(item),
            "active",
            {},
            item.score,
            0.72,
            18.0,
            false,
        });
    }
    sort_evidence_cards(blackboard);
}

} // namespace cognos
