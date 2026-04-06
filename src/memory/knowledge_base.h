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
#include <cmath>

namespace cognos {

struct MemoryNode {
    std::string id;
    std::string type;
    std::string content;
    std::vector<float> embedding;
    std::vector<float> visual_features; // Added raw visual support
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

    float vector_similarity(const std::vector<float>& a, const std::vector<float>& b) const {
        if (a.size() != b.size() || a.empty()) return 0.0f;
        float dot = 0;
        for(size_t i=0; i<a.size(); ++i) dot += a[i]*b[i];
        return dot;
    }

public:
    void clear() { nodes.clear(); edges.clear(); }
    void add_node(const MemoryNode& node) { nodes[node.id] = node; }
    void add_edge(const MemoryEdge& edge) { edges.push_back(edge); }

    std::vector<MemoryNode> retrieve_relevant(const std::string& query, const std::vector<float>& query_visual = {}, int limit = 2) const {
        std::vector<std::pair<float, MemoryNode>> scored_nodes;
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

        std::vector<float> query_emb = compute_simple_embedding(query);
        for (const auto& [id, node] : nodes) {
            float semantic_score = vector_similarity(query_emb, node.embedding) * 50.0f;
            
            float visual_score = 0.0f;
            if (!query_visual.empty() && !node.visual_features.empty()) {
                visual_score = vector_similarity(query_visual, node.visual_features) * 100.0f;
            }

            int keyword_score = 0;
            std::string content_lower = node.content;
            std::transform(content_lower.begin(), content_lower.end(), content_lower.begin(), ::tolower);       
            for (const auto& q_word : query_words) { if (content_lower.find(q_word) != std::string::npos) keyword_score += 20; }
            
            float total_score = semantic_score + visual_score + (float)keyword_score;
            if (total_score > 15.0f) scored_nodes.push_back({total_score, node});
        }
        std::sort(scored_nodes.begin(), scored_nodes.end(), [](const auto& a, const auto& b) { return a.first > b.first; });
        std::vector<MemoryNode> result;
        for (int i = 0; i < std::min((int)scored_nodes.size(), limit); ++i) result.push_back(scored_nodes[i].second);
        return result;
    }

    void assert_fact(const std::string& fact, const std::vector<float>& visual = {}) {
        MemoryNode node;
        node.id = "fact_" + std::to_string(nodes.size());
        node.content = fact;
        node.embedding = compute_simple_embedding(fact);
        node.visual_features = visual;
        node.type = visual.empty() ? "semantic" : "multi-modal";
        node.confidence_db = 25.0;
        node.use_count = 1;
        node.is_known = false;
        node.decay_rate = 0.01;
        add_node(node);
    }

    void save_model(const std::string& filepath) const {
        std::ofstream f(filepath, std::ios::binary);
        if (!f.is_open()) return;
        size_t node_count = nodes.size();
        f.write((char*)&node_count, sizeof(node_count));
        for (const auto& [id, node] : nodes) {
            auto write_string = [&](const std::string& s) {
                size_t len = s.length();
                f.write((char*)&len, sizeof(len));
                f.write(s.data(), len);
            };
            write_string(node.id);
            write_string(node.type);
            write_string(node.content);
            
            size_t emb_size = node.embedding.size();
            f.write((char*)&emb_size, sizeof(emb_size));
            f.write((char*)node.embedding.data(), emb_size * sizeof(float));
            
            size_t vis_size = node.visual_features.size();
            f.write((char*)&vis_size, sizeof(vis_size));
            if (vis_size > 0) f.write((char*)node.visual_features.data(), vis_size * sizeof(float));

            f.write((char*)&node.confidence_db, sizeof(node.confidence_db));
            f.write((char*)&node.use_count, sizeof(node.use_count));
            f.write((char*)&node.is_known, sizeof(node.is_known));
            f.write((char*)&node.decay_rate, sizeof(node.decay_rate));
        }
        size_t edge_count = edges.size();
        f.write((char*)&edge_count, sizeof(edge_count));
        for (const auto& edge : edges) {
            auto write_string = [&](const std::string& s) {
                size_t len = s.length();
                f.write((char*)&len, sizeof(len));
                f.write(s.data(), len);
            };
            write_string(edge.source_id);
            write_string(edge.target_id);
            write_string(edge.relation);
            f.write((char*)&edge.weight, sizeof(edge.weight));
        }
    }

    void load_model(const std::string& filepath) {
        std::ifstream f(filepath, std::ios::binary);
        if (!f.is_open()) return;
        nodes.clear(); edges.clear();
        size_t node_count;
        if (!f.read((char*)&node_count, sizeof(node_count))) return;
        for (size_t i = 0; i < node_count; ++i) {
            auto read_string = [&]() {
                size_t len;
                f.read((char*)&len, sizeof(len));
                std::string s(len, ' ');
                f.read(&s[0], len);
                return s;
            };
            MemoryNode node;
            node.id = read_string();
            node.type = read_string();
            node.content = read_string();
            
            size_t emb_size;
            f.read((char*)&emb_size, sizeof(emb_size));
            node.embedding.resize(emb_size);
            f.read((char*)node.embedding.data(), emb_size * sizeof(float));
            
            size_t vis_size;
            f.read((char*)&vis_size, sizeof(vis_size));
            if (vis_size > 0) {
                node.visual_features.resize(vis_size);
                f.read((char*)node.visual_features.data(), vis_size * sizeof(float));
            }

            f.read((char*)&node.confidence_db, sizeof(node.confidence_db));
            f.read((char*)&node.use_count, sizeof(node.use_count));
            f.read((char*)&node.is_known, sizeof(node.is_known));
            f.read((char*)&node.decay_rate, sizeof(node.decay_rate));
            nodes[node.id] = node;
        }
    }
};

} // namespace cognos
