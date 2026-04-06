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
    std::string type;
    std::string content;
    std::vector<float> embedding;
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
    std::set<std::string> stop_words = {"the", "a", "an", "is", "at", "to", "of", "and", "in", "it", "who", "are", "you", "what", "was"};

private:
    std::vector<float> compute_simple_embedding(const std::string& text) const {
        std::vector<float> emb(4096, 0.0f);
        for(size_t i=0; i<text.length(); ++i) {
            unsigned char c = (unsigned char)text[i];
            emb[(c * 13 + i * 7) % 4096] += 1.0f;
        }
        float norm = 0; for(float f : emb) norm += f*f; norm = std::sqrt(norm);
        if(norm > 0) for(float& f : emb) f /= norm;
        return emb;
    }

    float cosine_similarity(const std::vector<float>& a, const std::vector<float>& b) const {
        if (a.size() != b.size() || a.empty()) return 0.0f;
        float dot = 0;
        for(size_t i=0; i<a.size(); ++i) dot += a[i]*b[i];
        return dot;
    }

public:
    void add_node(const MemoryNode& node) { nodes[node.id] = node; }
    void add_edge(const MemoryEdge& edge) { edges.push_back(edge); }

    std::vector<MemoryNode> retrieve_relevant(const std::string& query, int limit = 2) const {
        std::vector<std::pair<int, MemoryNode>> scored_nodes;
        std::vector<std::string> query_words;
        std::stringstream ss(query);
        std::string word;
        while (ss >> word) {
            std::transform(word.begin(), word.end(), word.begin(), ::tolower);
            word.erase(std::remove_if(word.begin(), word.end(), ::ispunct), word.end());
            if (word.length() > 1 && stop_words.find(word) == stop_words.end()) {
                query_words.push_back(word);
            }
        }

        if (query_words.empty()) {
            // If only stop words, try a broader search or return nothing
            for (const auto& w : {"cognos", "ai", "high-speed"}) query_words.push_back(w);
        }

        std::vector<float> query_emb = compute_simple_embedding(query);
        for (const auto& [id, node] : nodes) {
            float semantic_score = cosine_similarity(query_emb, node.embedding) * 100.0f;
            
            int keyword_score = 0;
            std::string content_lower = node.content;
            std::transform(content_lower.begin(), content_lower.end(), content_lower.begin(), ::tolower);       
            for (const auto& q_word : query_words) {
                if (content_lower.find(q_word) != std::string::npos) {
                    keyword_score += 30;
                }
            }

            int total_score = (int)semantic_score + keyword_score;
            if (total_score > 30) {
                scored_nodes.push_back({total_score, node});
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
        node.id = "fact_" + std::to_string(nodes.size());
        node.content = fact;
        node.embedding = compute_simple_embedding(fact);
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
