with open(r'..\src\main.cpp', 'r') as f:
    content = f.read()

# Add trainer include and init
content = content.replace('#include \"memory/knowledge_base.h\"', '#include \"memory/knowledge_base.h\"\\n#include \"training/trainer.h\"')

# Update main to use NativeTrainer
old_init = '''    auto kb = std::make_shared<KnowledgeBase>();
    ScreenAnalyzer vision;'''

new_init = '''    auto kb = std::make_shared<KnowledgeBase>();
    kb->train_from_dataset(\"../data/training_data.jsonl\");
    
    NativeTrainer engine(kb);
    engine.init_model();
    
    ScreenAnalyzer vision;'''

content = content.replace(old_init, new_init)

# Remove the redundant train_from_dataset call
content = content.replace('kb->train_from_dataset(\"../data/training_data.jsonl\");', '')

# Update response synthesis to use engine.generate_response
old_synthesis = '''        std::string response;
        if (user_input.find(\"who are you\") != std::string::npos) response = \"I am Cognos, a high-speed C++23 neuro-symbolic AI.\";
        else if (!context.empty()) response = \"Based on my memory:\\n\" + context;
        else response = \"I don't have enough context. Try asking me to 'look' at the screen.\";'''

new_synthesis = '''        std::string response;
        if (user_input.find(\"who are you\") != std::string::npos) response = \"I am Cognos, a high-speed C++23 neuro-symbolic AI.\";
        else {
            response = engine.generate_response(user_input);
            if (response.find(\"Contemplating\") != std::string::npos && !context.empty()) {
                response = \"Based on my memory:\\n\" + context;
            }
        }'''

content = content.replace(old_synthesis, new_synthesis)

with open(r'..\src\main.cpp', 'w') as f:
    f.write(content)
