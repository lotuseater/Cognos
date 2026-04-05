#pragma once
#include <string>
#include <vector>
#include <unordered_map>
#include <map>
#include <iostream>
#include <fstream>
#include <sstream>
#include <regex>
#include <algorithm>
#include <set>

namespace cognos {

struct MemoryNode {
    std::string id;
    std::string type; // "episodic", "semantic", "procedural"
    std::string content;
    double confidence_db;
    int use_count;
    bool is_known;
    double decay_rate;
};

struct MemoryEdge {
    std::string source_id;
    std::string target_id;
    std::string relation;
    double weight;
};

class KnowledgeBase {
    std::unordered_map<std::string, MemoryNode> nodes;
    std::vector<MemoryEdge> edges;

public:
    void add_node(const MemoryNode& node) {
        nodes[node.id] = node;
    }
    
    void add_edge(const MemoryEdge& edge) {
        edges.push_back(edge);
    }
    
    std::vector<MemoryNode> retrieve_relevant(const std::string& query, int limit = 2) const {
        std::vector<std::pair<int, MemoryNode>> scored_nodes;
        
        // Use a set of unique words for the query
        std::set<std::string> query_words;
        std::stringstream ss(query);
        std::string word;
        while (ss >> word) {
            std::transform(word.begin(), word.end(), word.begin(), ::tolower);
            if (word.length() > 3) query_words.insert(word);
        }

        for (const auto& [id, node] : nodes) {
            int score = 0;
            std::string content_lower = node.content;
            std::transform(content_lower.begin(), content_lower.end(), content_lower.begin(), ::tolower);
            
            for (const auto& q_word : query_words) {
                if (content_lower.find(q_word) != std::string::npos) {
                    score += 20; // High reward for word match
                }
            }
            
            // Add bias for highly used or verified knowledge
            if (score > 0) {
                score += node.use_count * 2;
                if (node.is_known) score += 50;
                scored_nodes.push_back({score, node});
            }
        }
        
        std::sort(scored_nodes.begin(), scored_nodes.end(), [](const auto& a, const auto& b) {
            return a.first > b.first;
        });
        
        std::vector<MemoryNode> result;
        for (int i = 0; i < std::min((int)scored_nodes.size(), limit); ++i) {
            result.push_back(scored_nodes[i].second);
        }
        return result;
    }

    void verify_knowledge(const std::string& id, bool success) {
        if (nodes.count(id)) {
            auto& node = nodes[id];
            if (success) {
                node.confidence_db += 10.0;
                node.use_count++;
                if (node.confidence_db > 30.0) node.is_known = true;
            } else {
                node.confidence_db -= 20.0;
                node.is_known = false;
            }
        }
    }

    void assert_fact(const std::string& fact) {
        MemoryNode node;
        node.id = "fact_" + std::to_string(nodes.size());
        node.content = fact;
        node.type = "semantic";
        node.confidence_db = 20.0;
        node.use_count = 1;
        node.is_known = false;
        node.decay_rate = 0.01;
        add_node(node);
    }

    void train_from_dataset(const std::string& filepath) {
        std::ifstream file(filepath);
        if (!file.is_open()) return;
        std::string line;
        while (std::getline(file, line)) {
            size_t out_pos = line.find("\"output\": \"");
            if (out_pos != std::string::npos) {
                std::string content = line.substr(out_pos + 11);
                content = content.substr(0, content.find("\"}"));
                assert_fact(content);
            }
        }
    }
    
    bool has_fact(const std::string& fact) const {
        for(const auto& [id, node] : nodes) {
            if (node.content.find(fact) != std::string::npos) return true;
        }
        return false;
    }
};

} // namespace cognos
