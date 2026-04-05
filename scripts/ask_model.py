import os
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import PeftModel

def main():
    print("--- Cognos System 1 (LLM) Inference ---")
    model_id = "gpt2" 
    
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    adapter_dir = os.path.join(base_dir, "models", "system1_lora")
    
    print("Loading tokenizer and base model...")
    tokenizer = AutoTokenizer.from_pretrained(adapter_dir)
    
    device = "cuda" if torch.cuda.is_available() else "cpu"
    base_model = AutoModelForCausalLM.from_pretrained(model_id).to(device)
    
    print("Loading LoRA weights...")
    model = PeftModel.from_pretrained(base_model, adapter_dir).to(device)
    model.eval()
    
    questions = [
        "Solve the logic puzzle: All A are B. C is A. Therefore?",
        "Tell a fairy tale.",
        "What is an HTN planner?"
    ]
    
    print("\n=== Testing Model ===")
    for q in questions:
        print(f"\nQuestion: {q}")
        prompt = f"Instruction: {q}\nResponse:"
        inputs = tokenizer(prompt, return_tensors="pt").to(device)
        
        with torch.no_grad():
            outputs = model.generate(**inputs, max_new_tokens=40, pad_token_id=tokenizer.eos_token_id)
            
        response = tokenizer.decode(outputs[0], skip_special_tokens=True)
        resp_text = response[len(prompt):].strip()
        print(f"Cognos: {resp_text}")

if __name__ == '__main__':
    main()
