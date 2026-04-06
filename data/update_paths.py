storage_base = 'C:/Users/Oleh/Documents/GitHub/Cognos_Storage'

# Update main.cpp
with open(r'../src/main.cpp', 'r') as f:
    main_content = f.read()
main_content = main_content.replace('\"../data/training_data.jsonl\"', f'\"{storage_base}/data/training_data.jsonl\"')
with open(r'../src/main.cpp', 'w') as f:
    f.write(main_content)

# Update trainer.cpp
with open(r'../src/training/trainer.cpp', 'r') as f:
    trainer_content = f.read()
trainer_content = trainer_content.replace('\"../models/system1_weights.bin\"', f'\"{storage_base}/models/system1_weights.bin\"')
with open(r'../src/training/trainer.cpp', 'w') as f:
    f.write(trainer_content)
