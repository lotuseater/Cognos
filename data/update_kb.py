with open(r'..\src\memory\knowledge_base.h', 'r') as f:
    content = f.read()

# Add get_embedding declaration or just implement it inline
# Actually, I'll add a helper function for cosine similarity

node_struct_old = '''struct MemoryNode {
    std::string id;
    std::string type;
    std::string content;
    double confidence_db;
    int use_count;
    bool is_known;
    double decay_rate;
};'''

node_struct_new = '''struct MemoryNode {
    std::string id;
    std::string type;
    std::string content;
    std::vector<float> embedding;
    double confidence_db;
    int use_count;
    bool is_known;
    double decay_rate;
};'''

content = content.replace(node_struct_old, node_struct_new)

# Add helper for embedding calculation (simple bag-of-chars for now, like trainer.cpp)
helper_functions = '''
    std::vector<float> compute_simple_embedding(const std::string& text) const {
        std::vector<float> emb(1024, 0.0f);
        for(char c : text) emb[std::abs((int)c) % 1024] += 1.0f;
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
'''

content = content.replace('public:', 'private:' + helper_functions + '\npublic:')

# Update assert_fact to compute embedding
assert_fact_old = '''    void assert_fact(const std::string& fact) {
        MemoryNode node;
        node.id = "fact_" + std::to_string(nodes.size());
        node.content = fact;
        node.type = "semantic";
        node.confidence_db = 20.0;
        node.use_count = 1;
        node.is_known = false;
        node.decay_rate = 0.01;
        add_node(node);
    }'''

assert_fact_new = '''    void assert_fact(const std::string& fact) {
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
    }'''

content = content.replace(assert_fact_old, assert_fact_new)

# Update retrieve_relevant to use cosine similarity
retrieve_relevant_old = '''        for (const auto& [id, node] : nodes) {
            int score = 0;
            std::string content_lower = node.content;
            std::transform(content_lower.begin(), content_lower.end(), content_lower.begin(), ::tolower);       

            for (const auto& q_word : query_words) {
                if (content_lower.find(q_word) != std::string::npos) {
                    score += 50;
                }
            }

            if (score > 40) {
                scored_nodes.push_back({score, node});
            }
        }'''

retrieve_relevant_new = '''        std::vector<float> query_emb = compute_simple_embedding(query);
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
        }'''

content = content.replace(retrieve_relevant_old, retrieve_relevant_new)

with open(r'..\src\memory\knowledge_base.h', 'w') as f:
    f.write(content)
