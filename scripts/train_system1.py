import os
import sys

def main():
    print("--- Cognos System 1 (LLM) Trainer ---")
    
    try:
        import torch
        from peft import LoraConfig, get_peft_model
        from trl import SFTTrainer
        from transformers import TrainingArguments, AutoModelForCausalLM, AutoTokenizer
        from datasets import load_dataset
    except ImportError as e:
        print(f"Dependencies missing! {e}")
        print("Please run: pip install -r requirements-train.txt")
        return

    print("Initializing Cognos System 1 Fine-Tuning...")
    
    # We use a small model so CPU training is fast
    model_id = "gpt2" 
    
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    data_path = os.path.join(base_dir, "data", "training_data.jsonl")
    output_dir = os.path.join(base_dir, "models", "system1_lora")
    os.makedirs(output_dir, exist_ok=True)
    
    print(f"Loading dataset from {data_path}...")
    if not os.path.exists(data_path):
        print("Dataset not found. Please run prepare_dataset.py first.")
        return
        
    dataset = load_dataset("json", data_files=data_path, split="train")

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Loading base LLM ({model_id}) on {device.upper()}...")
    
    tokenizer = AutoTokenizer.from_pretrained(model_id)
    tokenizer.pad_token = tokenizer.eos_token
    
    model = AutoModelForCausalLM.from_pretrained(model_id).to(device)
    
    print("Applying LoRA (Low-Rank Adaptation)...")
    lora_config = LoraConfig(
        r=4, 
        lora_alpha=8, 
        target_modules=["c_attn"], 
        lora_dropout=0.1, 
        bias="none", 
        task_type="CAUSAL_LM"
    )
    model = get_peft_model(model, lora_config)
    model.print_trainable_parameters()
    
    print("\n=== Training Configuration ===")
    print("Epochs: 1 (for demonstration)")
    print("Mode: PEFT / LoRA")
    print("Learning Rate: 2e-4")
    print("==============================\n")
    
    training_args = TrainingArguments(
        output_dir=output_dir,
        per_device_train_batch_size=2,
        num_train_epochs=1, 
        learning_rate=2e-4,
        logging_steps=5,
        save_steps=50,
        no_cuda=(device == "cpu"),
        use_cpu=(device == "cpu")
    )
    
    def formatting_prompts_func(example):
        output_texts = []
        for i in range(len(example['instruction'])):
            text = f"Instruction: {example['instruction'][i]}\nResponse: {example['output'][i]}<|endoftext|>"
            output_texts.append(text)
        return output_texts
        
    trainer = SFTTrainer(
        model=model,
        train_dataset=dataset,
        args=training_args,
        formatting_func=formatting_prompts_func,
    )
    
    print("Starting training loop...")
    trainer.train()
    
    print(f"Training complete! Saving LoRA weights to {output_dir}")
    trainer.model.save_pretrained(output_dir)

if __name__ == '__main__':
    main()
