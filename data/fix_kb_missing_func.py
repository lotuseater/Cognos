import os

kb_path = r'C:\Users\Oleh\Documents\GitHub\Cognos\src\memory\knowledge_base.h'

with open(kb_path, 'r', encoding='utf-8') as f:
    content = f.read()

if 'train_from_dataset' not in content:
    # Add it before save_model
    train_func = '''    void train_from_dataset(const std::string& filepath) {
        std::ifstream file(filepath);
        if (!file.is_open()) return;
        std::string line;
        while (std::getline(file, line)) {
            size_t out_pos = line.find("\\\"output\\\": \\\"");
            if (out_pos != std::string::npos) {
                std::string c = line.substr(out_pos + 11);
                size_t end = c.find("\\\"}");
                if (end != std::string::npos) assert_fact(c.substr(0, end));
            }
        }
    }

'''
    content = content.replace('    void save_model', train_func + '    void save_model')

with open(kb_path, 'w', encoding='utf-8') as f:
    f.write(content)
print("Added train_from_dataset to knowledge_base.h")
