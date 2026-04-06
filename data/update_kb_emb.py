with open(r'..\src\memory\knowledge_base.h', 'r') as f:
    content = f.read()

# Increase dimension and use a slightly better hashing (sum of char positions)
old_emb_func = '''    std::vector<float> compute_simple_embedding(const std::string& text) const {
        std::vector<float> emb(1024, 0.0f);
        for(char c : text) emb[std::abs((int)c) % 1024] += 1.0f;
        float norm = 0; for(float f : emb) norm += f*f; norm = std::sqrt(norm);
        if(norm > 0) for(float& f : emb) f /= norm;
        return emb;
    }'''

new_emb_func = '''    std::vector<float> compute_simple_embedding(const std::string& text) const {
        std::vector<float> emb(4096, 0.0f);
        for(size_t i=0; i<text.length(); ++i) {
            unsigned char c = (unsigned char)text[i];
            emb[(c * 13 + i * 7) % 4096] += 1.0f;
        }
        float norm = 0; for(float f : emb) norm += f*f; norm = std::sqrt(norm);
        if(norm > 0) for(float& f : emb) f /= norm;
        return emb;
    }'''

content = content.replace(old_emb_func, new_emb_func)

with open(r'..\src\memory\knowledge_base.h', 'w') as f:
    f.write(content)
