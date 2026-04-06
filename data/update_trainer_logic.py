import os

trainer_path = r'C:\Users\Oleh\Documents\GitHub\Cognos\src\training\trainer.cpp'

with open(trainer_path, 'r', encoding='utf-8') as f:
    content = f.read()

# Update batch clearing to every 10 batches (500k examples)
old_batch_logic = '''        // Periodic checkpoint and memory clearing to stay under 8GB
        if (batch_count % 1 == 0) {
            std::cout << "[System] Checkpointing and clearing memory for next batch..." << std::endl;
            kb->save_model("C:/Users/Oleh/Documents/GitHub/Cognos_Storage/models/cognos_v1.bin");
            kb->clear();
            dataset.clear();
        }'''

new_batch_logic = '''        // Periodic checkpoint and memory clearing to stay under 8GB
        // Every 10 batches = 500,000 examples (approx 400MB-1GB in RAM)
        if (batch_count % 10 == 0) {
            std::cout << "[System] Checkpointing and clearing memory to stay under 8GB..." << std::endl;
            kb->save_model("C:/Users/Oleh/Documents/GitHub/Cognos_Storage/models/cognos_v1.bin");
            // We keep the memory for now to allow some accumulation, 
            // but we could clear() if we hit 8GB. 
            // For 5.3M entries, we might need to clear more often or use a better KB.
            if (batch_count % 20 == 0) kb->clear(); 
            dataset.clear();
        }'''

content = content.replace(old_batch_logic, new_batch_logic)

with open(trainer_path, 'w', encoding='utf-8') as f:
    f.write(content)
print("Updated trainer.cpp batch logic.")
