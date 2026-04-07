#include "core/probability.h"
#include "logic/solver_bridge.h"
#include "memory/knowledge_base.h"
#include "orchestration/team_orchestrator.h"
#include "vision/visual_processor.h"

#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>

using namespace cognos;

namespace {

void expect(bool condition, const std::string& message) {
    if (!condition) {
        throw std::runtime_error(message);
    }
}

void test_plan_iterations() {
    auto kb = std::make_shared<KnowledgeBase>();
    TeamOrchestrator orchestrator(kb, nullptr, nullptr);
    const MissionReport report = orchestrator.run_mission("analyze the current memory state");
    expect(report.plan_history.size() == 4, "expected exactly 4 plan versions");
    expect(report.review_history.size() == 3, "expected exactly 3 review passes");
}

void test_conflicting_facts() {
    auto kb = std::make_shared<KnowledgeBase>();
    MemoryMetadata meta;
    meta.source_type = "test";
    meta.source_trust = 0.9;
    meta.salience = 0.8;

    kb->assert_structured_fact("user_language", "user_language: english", MemoryKind::Semantic, meta, {}, 24.0);
    kb->assert_structured_fact("user_language", "user_language: ukrainian", MemoryKind::Semantic, meta, {}, 25.0);

    const auto results = kb->retrieve_relevant_detailed("user language", {}, 3);
    expect(!results.empty(), "expected retrieval result for conflicting facts");
    expect(results.front().node.content.find("ukrainian") != std::string::npos,
           "expected latest fact to outrank superseded fact");
}

void test_filtered_retrieval_and_explanation() {
    auto kb = std::make_shared<KnowledgeBase>();
    MemoryMetadata lem_meta;
    lem_meta.author = "Lem";
    lem_meta.topic = "space";
    lem_meta.source_path = "/books/solar.txt";
    lem_meta.source_type = "dataset";

    MemoryMetadata asimov_meta;
    asimov_meta.author = "Asimov";
    asimov_meta.topic = "robots";
    asimov_meta.source_path = "/books/i_robot.txt";
    asimov_meta.source_type = "dataset";

    kb->remember_example("What is Solaris about?", "It explores consciousness and contact with the unknown.", {}, 20.0, lem_meta);
    kb->remember_example("What is robotics?", "It concerns robot behavior and laws.", {}, 20.0, asimov_meta);

    RetrievalFilters filters;
    filters.author = "Lem";
    const auto results = kb->retrieve_relevant_detailed("consciousness in space", {}, 3, filters);
    expect(results.size() == 1, "expected author filter to narrow retrieval");
    expect(results.front().node.author == "Lem", "expected filtered result to come from Lem");
    expect(!results.front().reason.empty(), "expected retrieval explanation to be populated");
}

void test_prolog_and_probabilistic_gate() {
    auto kb = std::make_shared<KnowledgeBase>();
    PrologBridge bridge(kb.get());
    bridge.assert_fact("knowledge_base_ready.");
    bridge.assert_fact("requires_confirmation(delete_everything).");

    const auto validation = bridge.validate_plan({"knowledge_base_ready"}, "delete_everything");
    expect(!validation.is_valid, "expected delete_everything to require confirmation");

    BeliefEngine beliefs;
    beliefs.set_belief("knowledge_base_ready", 0.9);
    beliefs.set_belief("delete_everything_risky", 0.99);
    const auto risk = beliefs.assess_action("delete_everything", {"knowledge_base_ready"}, {});
    expect(!risk.should_execute, "expected risky destructive action to be rejected");
}

void test_visual_grounding() {
    ImageBuffer screen(1920, 1080);
    screen.simulate_screen_capture();
    ScreenAnalyzer analyzer;
    analyzer.analyze_screen(screen);
    const auto facts = analyzer.infer_facts();
    expect(!facts.empty(), "expected visual facts to be grounded");
}

} // namespace

int main() {
    try {
        test_plan_iterations();
        test_conflicting_facts();
        test_filtered_retrieval_and_explanation();
        test_prolog_and_probabilistic_gate();
        test_visual_grounding();
        std::cout << "All roadmap smoke tests passed.\n";
        return 0;
    } catch (const std::exception& ex) {
        std::cerr << "Roadmap smoke test failure: " << ex.what() << '\n';
        return 1;
    }
}
