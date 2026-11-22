#include "common/json_utils.h"
#include "common/storage_paths.h"
#include "memory/knowledge_base.h"
#include "orchestration/team_orchestrator.h"
#include "runtime/local_model_runtime.h"

#include <chrono>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <iterator>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

// One process handles one task/arm. The Python driver supplies a fresh storage
// root. This uses the real runtime and orchestration; no mock answer path exists.
namespace {
using Clock = std::chrono::steady_clock;
using namespace cognos;

std::string quote(const std::string& text) { return "\"" + json::escape(text) + "\""; }
std::string boolean(bool value) { return value ? "true" : "false"; }
double seconds(Clock::time_point since) {
    return std::chrono::duration<double>(Clock::now() - since).count();
}
std::string options_json(const ChatOptions& options) {
    return "{\"max_tokens\":" + std::to_string(options.max_tokens) +
           ",\"context_size\":" + std::to_string(options.context_size) +
           ",\"temperature\":" + json::number(options.temperature) + "}";
}
std::string strings_json(const std::vector<std::string>& strings) {
    std::string out = "[";
    for (std::size_t i = 0; i < strings.size(); ++i) {
        if (i != 0) out += ',';
        out += quote(strings[i]);
    }
    return out + "]";
}

class RecordingRuntime final : public LocalModelRuntime {
public:
    RecordingRuntime(std::shared_ptr<LocalModelRuntime> runtime, std::string journal)
        : runtime_(std::move(runtime)), journal_(std::move(journal)) {}

    ChatResponse chat(const std::vector<ChatMessage>& messages,
                      const ChatOptions& requested) const override {
        ChatOptions effective = requested;
        effective.temperature = 0.0F;
        std::ostringstream request;
        request << "\"call_index\":" << calls_.size()
                << ",\"requested_options\":" << options_json(requested)
                << ",\"effective_options\":" << options_json(effective)
                << ",\"api_messages\":[";
        for (std::size_t i = 0; i < messages.size(); ++i) {
            if (i != 0) request << ',';
            request << "{\"role\":" << quote(messages[i].role)
                    << ",\"content\":" << quote(messages[i].content) << '}';
        }
        request << ']';
        append_event("{\"event\":\"start\"," + request.str() + "}");
        const auto started = Clock::now();
        ChatResponse response;
        try {
            response = runtime_->chat(messages, effective);
        } catch (const std::exception& error) {
            response.error_message = error.what();
        }
        const double elapsed = seconds(started);
        const std::string record = "{" + request.str() +
            ",\"elapsed_seconds\":" + json::number(elapsed) +
            ",\"response\":{\"ok\":" + boolean(response.ok) +
            ",\"backend\":" + quote(response.backend) +
            ",\"text\":" + quote(response.text) +
            ",\"error_message\":" + quote(response.error_message) + "}}";
        calls_.push_back(record);
        declared_tokens_ += effective.max_tokens;
        successful_calls_ += response.ok ? 1 : 0;
        append_event("{\"event\":\"finish\",\"call\":" + record + "}");
        return response;
    }

    EmbeddingResponse embed(const std::vector<std::string>& texts) const override {
        ++embedding_calls_;
        return runtime_->embed(texts);
    }
    RuntimeHealth health() const override { return runtime_->health(); }
    std::string calls_json() const {
        std::string out = "[";
        for (std::size_t i = 0; i < calls_.size(); ++i) {
            if (i != 0) out += ',';
            out += calls_[i];
        }
        return out + "]";
    }
    std::size_t call_count() const { return calls_.size(); }
    int successful_calls() const { return successful_calls_; }
    int declared_tokens() const { return declared_tokens_; }
    int embedding_calls() const { return embedding_calls_; }

private:
    void append_event(const std::string& event) const {
        std::ofstream out(journal_, std::ios::binary | std::ios::app);
        if (!out) throw std::runtime_error("cannot write call journal: " + journal_);
        out << event << '\n';
        if (!out) throw std::runtime_error("failed writing call journal");
    }
    std::shared_ptr<LocalModelRuntime> runtime_;
    std::string journal_;
    mutable std::vector<std::string> calls_;
    mutable int successful_calls_ = 0;
    mutable int declared_tokens_ = 0;
    mutable int embedding_calls_ = 0;
};

std::string mission_json(const MissionReport& report) {
    std::ostringstream out;
    out << "{\"stopped\":" << boolean(report.stopped)
        << ",\"plan_iterations\":" << report.plan_history.size()
        << ",\"reviews\":[";
    for (std::size_t i = 0; i < report.review_history.size(); ++i) {
        if (i != 0) out << ',';
        const auto& review = report.review_history[i];
        out << "{\"status\":" << quote(to_string(review.status))
            << ",\"issues\":" << strings_json(review.issues)
            << ",\"suggested_changes\":" << strings_json(review.suggested_changes)
            << ",\"hard_stops\":" << strings_json(review.hard_stops) << '}';
    }
    out << "],\"execution\":[";
    for (std::size_t i = 0; i < report.execution_history.size(); ++i) {
        if (i != 0) out << ',';
        const auto& step = report.execution_history[i];
        out << "{\"step_id\":" << quote(step.step_id)
            << ",\"action\":" << quote(step.action)
            << ",\"status\":" << quote(step.status)
            << ",\"message\":" << quote(step.message) << '}';
    }
    out << "],\"fusion_recommendation\":" << quote(report.fusion_trace.final_recommendation)
        << ",\"fusion_rationale\":" << quote(report.fusion_trace.rationale_summary) << '}';
    return out.str();
}
} // namespace

int main(int argc, char** argv) {
    std::string arm, prompt_path, output_path;
    int max_tokens = 0;
    try {
        for (int i = 1; i < argc; ++i) {
            const std::string option = argv[i];
            if (i + 1 >= argc) throw std::runtime_error("option requires a value: " + option);
            const std::string value = argv[++i];
            if (option == "--arm") arm = value;
            else if (option == "--prompt-file") prompt_path = value;
            else if (option == "--output") output_path = value;
            else if (option == "--max-tokens") max_tokens = std::stoi(value);
            else throw std::runtime_error("unknown option: " + option);
        }
        if ((arm != "direct" && arm != "native" && arm != "direct-budget") ||
            prompt_path.empty() || output_path.empty()) {
            throw std::runtime_error("usage: --arm direct|native|direct-budget --prompt-file PATH "
                                     "--output PATH [--max-tokens N]");
        }
        if (arm == "native" && max_tokens != 0) {
            throw std::runtime_error("native preserves its per-role token ceilings");
        }
        if (max_tokens == 0) max_tokens = arm == "direct-budget" ? 692 : 192;
        if (max_tokens < 32) throw std::runtime_error("max-tokens must be at least 32");
        const char* storage = std::getenv("COGNOS_STORAGE_ROOT");
        if (storage == nullptr || std::string(storage).empty()) {
            throw std::runtime_error("set COGNOS_STORAGE_ROOT to fresh per-task storage");
        }
        if (const char* eval = std::getenv("COGNOS_EVAL_MODE");
            eval != nullptr && std::string(eval) == "1") {
            throw std::runtime_error("unset COGNOS_EVAL_MODE for native token ceilings");
        }
        std::ifstream prompt_in(prompt_path, std::ios::binary);
        if (!prompt_in) throw std::runtime_error("cannot read prompt");
        const std::string prompt((std::istreambuf_iterator<char>(prompt_in)), {});
        if (prompt.empty()) throw std::runtime_error("prompt is empty");
        const StorageLayout layout = discover_storage_layout();
        layout.ensure_directories();
        const auto delegate = make_default_local_model_runtime(layout);
        const RuntimeHealth health = delegate->health();
        if (!health.ok) throw std::runtime_error("runtime unavailable: " + health.detail);
        if (!health.adapter_path.empty()) throw std::runtime_error("benchmark requires an unadapted model");
        const std::string journal = output_path + ".calls.jsonl";
        std::ofstream(journal, std::ios::binary | std::ios::trunc).close();
        const auto runtime = std::make_shared<RecordingRuntime>(delegate, journal);
        const auto started = Clock::now();
        std::string answer, mission = "null";
        if (arm == "native") {
            const auto kb = std::make_shared<KnowledgeBase>();
            TeamOrchestrator orchestrator(kb, nullptr, nullptr, runtime, nullptr);
            const MissionReport report = orchestrator.run_mission(prompt);
            answer = report.visible_response;
            mission = mission_json(report);
        } else {
            answer = runtime->chat({{"user", prompt}},
                                   {.max_tokens = max_tokens, .context_size = 4096,
                                    .temperature = 0.0F}).text;
        }
        const double elapsed = seconds(started);
        std::ofstream out(output_path, std::ios::binary | std::ios::trunc);
        if (!out) throw std::runtime_error("cannot write result: " + output_path);
        out << "{\"schema_version\":1,\"arm\":" << quote(arm)
            << ",\"prompt\":" << quote(prompt)
            << ",\"answer\":" << quote(answer)
            << ",\"elapsed_seconds\":" << json::number(elapsed)
            << ",\"model\":{\"path\":" << quote(health.model_path.string())
            << ",\"id\":" << quote(health.model_id)
            << ",\"quantization\":" << quote(health.quantization)
            << ",\"backend\":" << quote(health.backend) << '}'
            << ",\"storage_root\":" << quote(layout.storage_root.string())
            << ",\"runtime_call_count\":" << runtime->call_count()
            << ",\"successful_runtime_calls\":" << runtime->successful_calls()
            << ",\"embedding_calls\":" << runtime->embedding_calls()
            << ",\"sum_declared_max_tokens\":" << runtime->declared_tokens()
            << ",\"actual_token_count\":null"
            << ",\"generation_ok\":" << boolean(runtime->call_count() > 0 &&
                   runtime->successful_calls() == static_cast<int>(runtime->call_count()))
            << ",\"prompt_capture_note\":" << quote(
                   "API messages are preserved in calls; LlamaCppRuntime additionally prepends its built-in system prompt.")
            << ",\"calls\":" << runtime->calls_json()
            << ",\"mission\":" << mission << "}\n";
        if (!out) throw std::runtime_error("failed writing result");
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "coding benchmark: " << error.what() << '\n';
        return 2;
    }
}
