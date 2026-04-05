import json
import urllib.request
import os

def fetch_gutenberg_fairy_tales():
    print("Fetching Grimm's Fairy Tales from Project Gutenberg...")
    url = "https://www.gutenberg.org/files/2591/2591-0.txt"
    try:
        response = urllib.request.urlopen(url)
        text = response.read().decode('utf-8')
        
        stories = text.split('\r\n\r\n\r\n')
        valid_stories = [s.strip() for s in stories if len(s.strip()) > 500]
        
        dataset = []
        for i, story in enumerate(valid_stories[10:110]):
            dataset.append({
                "instruction": f"Tell a fairy tale (Variant {i+1}).",
                "output": story[:2000].replace('\r\n', ' ')
            })
        return dataset
    except Exception as e:
        print(f"Failed to fetch from Gutenberg: {e}")
        return [
            {"instruction": "Tell a fairy tale.", "output": "Once upon a time, in a kingdom far away..."}
        ] * 100

def get_logic_texts():
    print("Generating Logic & Reasoning training pairs...")
    return [
        {
            "instruction": "Solve the logic puzzle: All A are B. C is A. Therefore?",
            "output": "C is B. (Deductive reasoning)"
        },
        {
            "instruction": "Propose a logical plan to get the treasure from the locked chest if you have a key.",
            "output": "Plan: 1. Move to chest. 2. Use key to unlock chest. 3. Loot treasure.\nPreconditions: at(robot, chest), has(robot, key)."
        },
        {
            "instruction": "What is the Jaynesian probability logic for accumulating evidence?",
            "output": "Confidence is measured in decibels (dB), allowing additive accumulation of evidence weights from multiple observations."
        },
        {
            "instruction": "What is an HTN planner?",
            "output": "A Hierarchical Task Network (HTN) planner decomposes complex, high-level tasks into smaller primitive actions that the system can execute natively."
        },
        {
            "instruction": "Write a System 1 proposal for opening a door.",
            "output": "Action: Open Door. Preconditions: at(robot, door), has(robot, key). Effects: door_status(open)."
        }
    ]

def main():
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    data_dir = os.path.join(base_dir, "data")
    os.makedirs(data_dir, exist_ok=True)
    
    out_path = os.path.join(data_dir, "training_data.jsonl")
    
    tales = fetch_gutenberg_fairy_tales()
    logic = get_logic_texts()
    combined = tales + logic
    
    with open(out_path, "w", encoding="utf-8") as f:
        for item in combined:
            f.write(json.dumps(item) + "\n")
            
    print(f"Successfully created dataset with {len(combined)} examples at data/training_data.jsonl")

if __name__ == '__main__':
    main()
