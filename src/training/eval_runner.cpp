#include "training/eval_runner.h"

#include "common/command_catalog.h"
#include "orchestration/team_orchestrator.h"
#include "runtime/local_model_runtime.h"
#include "training/trainer.h"

#include <algorithm>
#include <array>
#include <cctype>
#include <iostream>

namespace cognos {

namespace {

bool looks_like_abstention(const std::string& answer) {
    return answer.find("i should not overstate") != std::string::npos ||
           answer.find("too weak") != std::string::npos ||
           answer.find("cannot provide a grounded answer") != std::string::npos ||
           answer.find("do not have enough grounded evidence") != std::string::npos ||
           answer.find("do not have enough evidence") != std::string::npos ||
           answer.find("not enough evidence") != std::string::npos;
}

std::string lowercase(std::string value) {
    std::transform(value.begin(), value.end(), value.begin(), [](unsigned char ch) {
        return static_cast<char>(std::tolower(ch));
    });
    return value;
}

EvalCase make_case(std::string category,
                   std::string prompt,
                   std::vector<std::string> expected_keywords,
                   bool require_all_keywords = true) {
    for (auto& keyword : expected_keywords) {
        keyword = lowercase(std::move(keyword));
    }
    return {
        std::move(category),
        std::move(prompt),
        std::move(expected_keywords),
        require_all_keywords,
        false,
    };
}

EvalCase make_abstention_case(std::string category,
                              std::string prompt) {
    return {
        std::move(category),
        std::move(prompt),
        {},
        true,
        true,
    };
}

std::vector<EvalCase> build_command_catalog_cases() {
    std::vector<EvalCase> cases;
    const auto entries = load_command_catalog();
    cases.reserve(entries.size() * 6);

    for (const auto& entry : entries) {
        const std::string category = "command/" + entry.category;
        cases.push_back(make_case(category, entry.command, {entry.command}));

        auto prompt_examples = split_catalog_field(entry.prompts);
        while (prompt_examples.size() < 3) {
            if (prompt_examples.empty()) {
                prompt_examples.push_back("what command should i use for " + lowercase(entry.summary));
            } else if (prompt_examples.size() == 1) {
                prompt_examples.push_back("how do i run " + entry.command + "?");
            } else {
                prompt_examples.push_back("what does " + entry.command + " do?");
            }
        }
        for (std::size_t index = 0; index < 3; ++index) {
            cases.push_back(make_case(category, prompt_examples[index], {entry.command}));
        }

        cases.push_back(make_case(category,
                                  "how do i use " + entry.command + "?",
                                  {entry.command}));
        cases.push_back(make_case(category,
                                  "what does " + entry.command + " do?",
                                  {entry.command}));
    }
    return cases;
}

std::vector<EvalCase> build_identity_and_architecture_cases() {
    return {
        make_case("identity", "who are you?", {"cognos"}),
        make_case("identity", "what are you?", {"cognos"}),
        make_case("identity", "what is cognos?", {"cognos"}),
        make_case("architecture", "how does cognos work?", {"corpus.sqlite", "llama.cpp"}, false),
        make_case("architecture", "what file stores the corpus?", {"corpus.sqlite"}),
        make_case("architecture", "what file stores the native knowledge base?", {"cognos_v1.bin"}),
        make_case("architecture", "what file stores system1 weights?", {"system1_weights.bin"}),
        make_case("architecture", "where are gguf models stored?", {"gguf"}),
        make_case("architecture", "what local runtime backend do you use for local llm inference?", {"llama.cpp"}),
    };
}

std::vector<EvalCase> build_grounded_book_cases() {
    return {
        make_case("grounded-books", "who wrote alice in wonderland?", {"lewis", "carroll"}),
        make_case("grounded-books", "what can be grounded from alice in wonderland?", {"alice", "carroll"}, false),
        make_case("grounded-books", "who wrote vurt?", {"jeff", "noon"}),
        make_case("grounded-books", "what can be grounded from vurt?", {"vurt", "jeff", "noon"}, false),
        make_case("grounded-books", "who wrote the second ring of power?", {"carlos", "castaneda"}),
        make_case("grounded-books", "what can be grounded about the second ring of power?", {"second ring", "castaneda"}, false),
        make_case("grounded-books", "who wrote the wonderful wizard of oz?", {"baum"}, false),
        make_case("grounded-books", "what can be grounded from the wonderful wizard of oz?", {"wizard", "oz"}, false),
        make_case("grounded-books", "what can be grounded from the feynman lectures on physics?", {"feynman"}, false),
        make_case("grounded-books", "who wrote the feynman lectures on physics?", {"feynman"}, false),
        make_case("grounded-books", "what can be grounded from ulysses?", {"ulysses"}),
        make_case("grounded-books", "what is an HTN planner?", {"planner"}),
    };
}

std::vector<EvalCase> build_reliable_knowledge_cases() {
    return {
        make_case("reliable-knowledge", "what is dna?", {"genetic", "information"}, false),
        make_case("reliable-knowledge", "what does rna do?", {"genetic", "protein"}, false),
        make_case("reliable-knowledge", "what is a chromosome?", {"dna", "protein"}, false),
        make_case("reliable-knowledge", "what does photosynthesis use?", {"light", "energy"}),
        make_case("reliable-knowledge", "what do mitochondria produce?", {"atp"}),
        make_case("reliable-knowledge", "what does tcp provide to applications?", {"reliable", "byte-stream"}, false),
        make_case("reliable-knowledge", "what does dns do?", {"domain", "ip"}, false),
        make_case("reliable-knowledge", "what is http?", {"request", "response"}, false),
        make_case("reliable-knowledge", "what does public key cryptography use?", {"public", "private", "key"}, false),
        make_case("reliable-knowledge", "what does a digital signature provide?", {"authentication", "integrity"}, false),
        make_case("reliable-knowledge", "what is an earthquake?", {"release", "energy"}, false),
        make_case("reliable-knowledge", "where are tectonic plates located?", {"lithosphere"}),
        make_case("reliable-knowledge", "what do greenhouse gases do?", {"trap", "heat"}),
        make_case("reliable-knowledge", "what planet is mars from the sun?", {"fourth"}),
        make_case("reliable-knowledge", "what is a black hole?", {"light", "escape"}, false),
        make_case("reliable-knowledge", "what does the kelvin measure?", {"temperature"}),
    };
}

std::vector<EvalCase> build_abstention_cases() {
    return {
        make_abstention_case("abstention", "what can be grounded about the silent empire of qorl?"),
        make_abstention_case("abstention", "who wrote the book moon arithmetic for telepaths?"),
        make_abstention_case("abstention", "what command opens a quantum portal?"),
        make_abstention_case("abstention", "what can be grounded from the nonexistent manual of cloud dragons?"),
        make_abstention_case("abstention", "who is the president of mars?"),
        make_abstention_case("abstention", "what file stores the soul of the universe?"),
    };
}

bool case_passes(const EvalCase& test_case,
                 const std::string& lowered_answer,
                 bool abstained) {
    if (test_case.expect_abstention) {
        return abstained;
    }
    if (test_case.expected_keywords.empty()) {
        return !lowered_answer.empty();
    }
    if (test_case.require_all_keywords) {
        return std::all_of(test_case.expected_keywords.begin(), test_case.expected_keywords.end(),
                           [&](const std::string& keyword) {
                               return lowered_answer.find(keyword) != std::string::npos;
                           });
    }
    return std::any_of(test_case.expected_keywords.begin(), test_case.expected_keywords.end(),
                       [&](const std::string& keyword) {
                           return lowered_answer.find(keyword) != std::string::npos;
                       });
}

} // namespace

std::string to_string(EvalMode mode) {
    switch (mode) {
        case EvalMode::NativeOnly: return "native-only";
        case EvalMode::LocalModelOnly: return "local-model-only";
        case EvalMode::Hybrid: return "hybrid";
    }
    return "hybrid";
}

std::vector<EvalCase> EvalRunner::build_default_suite() const {
    std::vector<EvalCase> cases = build_command_catalog_cases();

    const auto identity_cases = build_identity_and_architecture_cases();
    cases.insert(cases.end(), identity_cases.begin(), identity_cases.end());

    const auto grounded_cases = build_grounded_book_cases();
    cases.insert(cases.end(), grounded_cases.begin(), grounded_cases.end());

    const auto reliable_cases = build_reliable_knowledge_cases();
    cases.insert(cases.end(), reliable_cases.begin(), reliable_cases.end());

    const auto abstention_cases = build_abstention_cases();
    cases.insert(cases.end(), abstention_cases.begin(), abstention_cases.end());

    return cases;
}

EvaluationSummary EvalRunner::run_native_suite(const NativeTrainer& trainer) const {
    return run_suite(trainer, EvalMode::NativeOnly);
}

EvaluationSummary EvalRunner::run_suite(const NativeTrainer& trainer, EvalMode mode) const {
    const std::vector<EvalCase> cases = build_default_suite();

    EvaluationSummary summary;
    summary.total = static_cast<int>(cases.size());

    if (mode == EvalMode::LocalModelOnly) {
        const auto runtime = trainer.local_model();
        const RuntimeHealth health = runtime != nullptr ? runtime->health() : RuntimeHealth{};
        if (!health.ok) {
            summary.skipped = summary.total;
            return summary;
        }
    }

    for (std::size_t index = 0; index < cases.size(); ++index) {
        const auto& test_case = cases[index];
        if (index == 0 || ((index + 1) % 12 == 0) || (index + 1) == cases.size()) {
            std::cout << "[" << to_string(mode) << "] "
                      << (index + 1) << "/" << cases.size()
                      << " " << test_case.category << '\n'
                      << std::flush;
        }
        std::string answer;
        if (mode == EvalMode::Hybrid) {
            TeamOrchestrator orchestrator(trainer.knowledge_base(),
                                          const_cast<NativeTrainer*>(&trainer),
                                          nullptr,
                                          trainer.local_model(),
                                          trainer.corpus_store());
            answer = orchestrator.run_mission_silent(test_case.prompt);
        } else {
            answer = trainer.generate_response(
                test_case.prompt,
                mode == EvalMode::NativeOnly
                    ? NativeTrainer::ResponseMode::NativeOnly
                    : NativeTrainer::ResponseMode::LocalModelOnly);
        }

        std::string lowered_answer = lowercase(answer);
        const bool abstained = looks_like_abstention(lowered_answer);
        if (abstained) {
            ++summary.abstained;
            summary.abstained_prompts.push_back(test_case.prompt);
        }

        auto& category_score = summary.category_scores[test_case.category];
        ++category_score.second;

        if (case_passes(test_case, lowered_answer, abstained)) {
            ++summary.passed;
            ++category_score.first;
            continue;
        }

        summary.failing_prompts.push_back(test_case.prompt);
        summary.failures.push_back(EvalFailure{
            test_case.category,
            test_case.prompt,
            test_case.expected_keywords,
            answer,
            test_case.require_all_keywords,
            test_case.expect_abstention,
            abstained,
        });
    }
    return summary;
}

std::vector<EvalRecord> EvalRunner::run_suite_detailed(const NativeTrainer& trainer, EvalMode mode) const {
    const std::vector<EvalCase> cases = build_default_suite();
    std::vector<EvalRecord> records;
    records.reserve(cases.size());

    if (mode == EvalMode::LocalModelOnly) {
        const auto runtime = trainer.local_model();
        const RuntimeHealth health = runtime != nullptr ? runtime->health() : RuntimeHealth{};
        if (!health.ok) {
            return records;
        }
    }

    for (std::size_t index = 0; index < cases.size(); ++index) {
        const auto& test_case = cases[index];
        if (index == 0 || ((index + 1) % 12 == 0) || (index + 1) == cases.size()) {
            std::cout << "[" << to_string(mode) << "-export] "
                      << (index + 1) << "/" << cases.size()
                      << " " << test_case.category << '\n'
                      << std::flush;
        }

        std::string answer;
        if (mode == EvalMode::Hybrid) {
            TeamOrchestrator orchestrator(trainer.knowledge_base(),
                                          const_cast<NativeTrainer*>(&trainer),
                                          nullptr,
                                          trainer.local_model(),
                                          trainer.corpus_store());
            answer = orchestrator.run_mission_silent(test_case.prompt);
        } else {
            answer = trainer.generate_response(
                test_case.prompt,
                mode == EvalMode::NativeOnly
                    ? NativeTrainer::ResponseMode::NativeOnly
                    : NativeTrainer::ResponseMode::LocalModelOnly);
        }

        const std::string lowered_answer = lowercase(answer);
        const bool abstained = looks_like_abstention(lowered_answer);
        records.push_back(EvalRecord{
            test_case.category,
            test_case.prompt,
            test_case.expected_keywords,
            answer,
            test_case.require_all_keywords,
            test_case.expect_abstention,
            abstained,
            case_passes(test_case, lowered_answer, abstained),
        });
    }

    return records;
}

EvaluationMatrix EvalRunner::run_workflow_matrix(const NativeTrainer& trainer) const {
    EvaluationMatrix matrix;
    matrix.native_only = run_suite(trainer, EvalMode::NativeOnly);
    matrix.hybrid = run_suite(trainer, EvalMode::Hybrid);

    const auto runtime = trainer.local_model();
    const RuntimeHealth health = runtime != nullptr ? runtime->health() : RuntimeHealth{};
    matrix.local_model_available = health.ok;
    matrix.local_model_only = run_suite(trainer, EvalMode::LocalModelOnly);
    return matrix;
}

} // namespace cognos
