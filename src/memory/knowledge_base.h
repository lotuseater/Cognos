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

namespace cognos {

struct MemoryNode {
    std::string id;
    std::string type; // "episodic", "semantic", "procedural"
    std::string content;
    double confidence_db;
    int use_count;
    bool is_known; // Epistemic status (Known vs Believed)
    double decay_rate;
};

struct MemoryEdge {
    std::string source_id;
    std::string target_id;
    std::string relation;
    double weight; // Hebbian weight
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
    
    std::vector<MemoryNode> retrieve_semantic() const {
        std::vector<MemoryNode> result;
        for (const auto& [id, node] : nodes) {
            if (node.type == "semantic") result.push_back(node);
        }
        return result;
    }

    std::vector<MemoryNode> retrieve_relevant(const std::string& query, int limit = 2) const {
        std::vector<std::pair<int, MemoryNode>> scored_nodes;
        for (const auto& [id, node] : nodes) {
            int score = 0;
            std::stringstream ss(query);
            std::string word;
            while (ss >> word) {
                if (word.length() > 3 && node.content.find(word) != std::string::npos) {
                    score += 10;
                }
            }
            if (score > 0) {
                scored_nodes.push_back({score + node.use_count, node});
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
    
    
    void assert_fact(const std::string& fact) {
        MemoryNode node;
        node.id = "assert_" + std::to_string(nodes.size());
        node.content = fact;
        node.type = "semantic";
        node.confidence_db = 10.0;
        node.use_count = 1;
        node.decay_rate = 0.01;
        add_node(node);
    }

    void consolidate_memories() {
        std::cout << "[KnowledgeBase] Consolidating memories (Episodic -> Semantic)...\n";
        int promoted = 0;
        for (auto& [id, node] : nodes) {
            if (node.type == "episodic" && node.use_count > 2 && node.confidence_db > 5.0) {
                node.type = "semantic";
                promoted++;
            }
        }
        std::cout << "[KnowledgeBase] Promoted " << promoted << " memories to Semantic.\n";
    }

    void train_from_dataset(const std::string& filepath) {
        std::cout << "[KnowledgeBase] Extracting memories from " << filepath << "...\n";
        std::ifstream file(filepath);
        if (!file.is_open()) {
            std::cerr << "Failed to open " << filepath << "\n";
            return;
        }

        std::string line;
        int id_counter = 0;
        
        std::regex plan_regex("Plan: (.*)");
        std::regex logic_regex("Deductive reasoning|All .* are");

        while (std::getline(file, line)) {
            size_t out_pos = line.find("\"output\": \"");
            if (out_pos != std::string::npos) {
                std::string content = line.substr(out_pos + 11);
                content = content.substr(0, content.find("\"}"));

                MemoryNode node;
                node.id = "mem_" + std::to_string(id_counter++);
                node.content = content;
                node.confidence_db = 10.0;
                node.use_count = 1;
                node.decay_rate = 0.01;

                if (std::regex_search(content, plan_regex)) {
                    node.type = "procedural";
                } else if (std::regex_search(content, logic_regex)) {
                    node.type = "semantic";
                } else {
                    node.type = "episodic";
                }
                
                add_node(node);
            }
        }
        std::cout << "[KnowledgeBase] Loaded " << nodes.size() << " structured memory nodes.\n";
    }
};

} // namespace cognos
