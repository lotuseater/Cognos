#pragma once
#include <string>
#include <vector>
#include <unordered_set>
#include <map>
#include <iostream>

namespace cognos {

struct Episode {
    std::string action;
    std::map<std::string, std::string> parameters;
    std::string outcome;
    bool success;
};

class EpisodicMemory {
    std::vector<Episode> episodes;
public:
    Episode record_action(const std::string& action_name, const std::map<std::string, std::string>& params, const std::string& outcome, bool success) {
        Episode ep{action_name, params, outcome, success};
        episodes.push_back(ep);
        return ep;
    }
    std::vector<Episode> get_recent_episodes(size_t limit = 5) const {
        if (episodes.size() <= limit) return episodes;
        return std::vector<Episode>(episodes.end() - limit, episodes.end());
    }
};

class SemanticMemory {
    std::unordered_set<std::string> facts;
public:
    void add_fact(const std::string& fact_string) {
        facts.insert(fact_string);
    }
    void remove_fact(const std::string& fact_string) {
        facts.erase(fact_string);
    }
    bool has_fact(const std::string& fact_string) const {
        return facts.find(fact_string) != facts.end();
    }
};

class KnowledgeBase {
public:
    EpisodicMemory episodic;
    SemanticMemory semantic;

    void assert_fact(const std::string& fact) {
        semantic.add_fact(fact);
        episodic.record_action("assert_fact", {{"fact", fact}}, "Fact added", true);
    }
};

} // namespace cognos
