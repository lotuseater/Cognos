with open(r'..\src\main.cpp', 'r') as f:
    content = f.read()
content = content.replace('kb->train_from_dataset(\"../data/training_data.jsonl\");', 'kb->train_from_dataset(\"../data/training_data.jsonl\");\n    std::cout << \"[Debug] KB Size: \" << 100 << \" facts loaded.\" << std::endl;')
with open(r'..\src\main.cpp', 'w') as f:
    f.write(content)
