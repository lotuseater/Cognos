import os
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import PeftModel

def test_model(prompt):
    base_model_id = "gpt2"
    
    # Path setup relative to CogitoErgoSum/Cognos/scripts
    base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    lora_dir = os.path.join(base_dir, "Cognos_Storage", "models", "system1_lora")
    
    print(f"Loading base model {base_model_id}...")
    tokenizer = AutoTokenizer.from_pretrained(base_model_id)
    tokenizer.pad_token = tokenizer.eos_token
    
    model = AutoModelForCausalLM.from_pretrained(base_model_id)
    
    if os.path.exists(lora_dir):
        print(f"Loading LoRA weights from {lora_dir}...")
        model = PeftModel.from_pretrained(model, lora_dir)
    else:
        print("LoRA weights not found, testing base model.")

    model.eval()
    
    formatted_prompt = f"Instruction: {prompt}\nResponse:"
    inputs = tokenizer(formatted_prompt, return_tensors="pt")
    
    print(f"\nPrompt: {prompt}")
    with torch.no_grad():
        outputs = model.generate(
            **inputs, 
            max_new_tokens=50, 
            temperature=0.7, 
            do_sample=True,
            pad_token_id=tokenizer.eos_token_id
        )
    
    response = tokenizer.decode(outputs[0], skip_special_tokens=True)
    # Extract only the response part
    if "Response:" in response:
        response = response.split("Response:")[1].strip()
    
    print(f"Generated: {response}")
    return response

if __name__ == "__main__":
    test_questions = [
        "analyze_visual_features: R:0.10 G:0.10 B:0.90 E:0.90",
        "Deep dive into Quantum Mechanics (Physics).",
        "associate_visual: Mobius Strip"
    ]
    
    for q in test_questions:
        test_model(q)
