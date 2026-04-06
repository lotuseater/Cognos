import os

kb_path = r'C:\Users\Oleh\Documents\GitHub\Cognos\src\memory\knowledge_base.h'

with open(kb_path, 'r', encoding='utf-8') as f:
    content = f.read()

# Add logging to save/load
content = content.replace('if (!f.is_open()) return;', 'if (!f.is_open()) { std::cerr << "[Error] Could not open " << filepath << std::endl; return; }')
content = content.replace('f.close();', 'f.close(); std::cout << "[System] KnowledgeBase saved/loaded successfully." << std::endl;')

with open(kb_path, 'w', encoding='utf-8') as f:
    f.write(content)

trainer_path = r'C:\Users\Oleh\Documents\GitHub\Cognos\src\training\trainer.cpp'

with open(trainer_path, 'r', encoding='utf-8') as f:
    t_content = f.read()

# Make saving less frequent (every 50 batches = 2.5M facts)
t_content = t_content.replace('if (batch_count % 10 == 0)', 'if (batch_count % 50 == 0)')
# Clear kb more often to be extremely safe with 8GB? 
# Actually let's try every 100 batches for clearing, or just keep it 20.
# If 10 batches = 500k facts, and each fact is ~1KB + embedding, 500k is 500MB+.
# 50 batches is 2.5M facts -> ~2.5GB-4GB. That should fit in 8GB.
t_content = t_content.replace('if (batch_count % 20 == 0) kb->clear();', 'if (batch_count % 50 == 0) kb->clear();')

with open(trainer_path, 'w', encoding='utf-8') as f:
    f.write(t_content)

print("Updated KB logging and trainer frequency.")
